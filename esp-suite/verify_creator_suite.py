"""Check new editor sections, credit accounting and held phone channels."""

from contextlib import closing
import json
from pathlib import Path
import re
import socket
from tempfile import TemporaryDirectory
from threading import RLock, Thread
from unittest.mock import MagicMock, patch

import model
import suite
from verify_customer import Browser


def exercise(path, admin_port, portal, codes):
    owner = Browser(portal.server_port)
    owner.login(codes[2])
    platform = Browser(admin_port)
    platform.login(codes[0])
    assert platform.post('/tenants/northstar', 'ai-grant', credits='2')[0] == 303
    auditor = Browser(admin_port)
    auditor.login(codes[1])
    assert auditor.post('/tenants/northstar', 'ai-grant', credits='2')[0] == 403
    page = owner.request('/templates/edit')[1]
    csrf = re.search(r'name="csrf" value="([^"]+)', page)[1]
    assert '12</strong> available' in page

    def generate(ident, brief='Our subscriber workshop is on Friday', browser=owner):
        return browser.request('/templates/ai', {'csrf': csrf, 'request': ident, 'brief': brief, 'tone': 'Friendly'})

    assert generate('0' * 32, browser=Browser(portal.server_port))[0] == 403
    code, result = generate('1' * 32)
    assert code == 200 and json.loads(result)['credits'] == 11
    assert generate('1' * 32) == (code, result)
    assert generate('1' * 32, 'A different brief')[0] == 400
    with patch.object(portal, 'ai_provider', side_effect=OSError):
        assert generate('2' * 32)[0] == 400
    assert suite.suite_ai.credits(path, 'northstar') == 11
    assert generate('2' * 32)[0] == 400

    mock_http = MagicMock()
    reply = mock_http.getresponse.return_value.__enter__.return_value
    reply.status = 200
    reply.read.return_value = json.dumps({'status': 'completed', 'output': [{'type': 'message', 'content': [
        {'type': 'output_text', 'text': json.dumps({'subject': 'Update', 'heading': 'A headline', 'body': 'Hello readers.'})}
    ]}]}).encode()
    with patch.object(suite.suite_ai, 'HTTPSConnection', return_value=mock_http) as connect:
        draft = suite.suite_ai.openai_draft('fake', 'fixture-model', 'Brief', 'Friendly')
        assert draft['body'] == 'Hello readers.'
        connect.assert_called_once_with('api.openai.com', timeout=25)
        method, route, raw, headers = mock_http.request.call_args.args
        request = json.loads(raw)
        assert method == 'POST' and route == '/v1/responses' and headers['Authorization'] == 'Bearer fake'
        assert request['store'] is False and 'tools' not in request and request['text']['format']['strict']

    status, page = owner.request('/channels')
    assert status == 200 and 'SMS &amp; WhatsApp' in page
    phone = '+12025550111'
    compose = {'phone': phone, 'name': 'Workshop', 'id': 'workshop-1', 'body': 'Workshop update'}
    assert owner.post('/channels', 'save-draft', channel='sms', **compose)[0] == 303
    assert owner.post('/channels', 'queue-draft', channel='sms', phone=phone, id='workshop-1')[0] == 400
    assert owner.post('/channels', 'consent', channel='sms', phone=phone, status='granted', source='Opt-in')[0] == 303
    assert owner.post('/channels', 'queue-draft', channel='sms', phone=phone, id='workshop-1')[0] == 303
    assert owner.post('/channels', 'hold', channel='whatsapp', **compose)[0] == 400
    assert owner.post('/channels', 'consent', channel='whatsapp', phone=phone, status='granted', source='Opt-in')[0] == 303
    assert owner.post('/channels', 'hold', channel='whatsapp', **compose)[0] == 303
    assert owner.post('/channels', 'hold', channel='whatsapp', **compose)[0] == 303
    assert owner.post('/channels', 'consent', channel='sms', phone=phone, status='withdrawn', source='Opt-out')[0] == 303
    assert 'consent withdrawn' in owner.request('/channels')[1]
    assert owner.post('/channels', 'cancel', channel='whatsapp', phone=phone, id='workshop-1')[0] == 303
    other = Browser(portal.server_port)
    other.login(suite.provision_owner(path, 'workspace-admin', 'papertrail',
                                      {'account': 'papertrail-owner', 'name': 'Other Owner'}))
    assert 'workshop-1' not in other.request('/channels')[1]

    blocks = [{'type': 'header', 'title': 'Brand <name>', 'text': 'Introduction'},
              {'type': 'callout', 'title': 'Spotlight', 'text': 'Something new'},
              {'type': 'numbered', 'text': 'First\nSecond'},
              {'type': 'article', 'title': 'Feed story', 'text': 'Summary', 'url': 'https://news.example.com/story'},
              {'type': 'social', 'Instagram': 'https://www.instagram.com/example', 'Facebook': '',
               'LinkedIn': 'https://www.linkedin.com/company/example', 'YouTube': '', 'X': ''},
              {'type': 'footer', 'title': 'Our office', 'text': 'Our mailing address'}]
    template = {'id': 'ready-story', 'name': 'Ready story', 'subject': 'A story', 'base_revision': '0'}
    assert owner.post('/templates/edit', 'save', **template, blocks=json.dumps(blocks))[0] == 303
    markup = owner.request('/templates')[1]
    assert 'Brand &lt;name&gt;' in markup and '<ol><li>First</li><li>Second</li></ol>' in markup
    assert 'https://news.example.com/story' in markup and 'https://www.instagram.com/example' in markup
    blocks[-2]['Instagram'] = 'https://instagram.com.example.org/false'
    assert owner.post('/templates/edit', 'save', **(template | {'id': 'bad-social'}), blocks=json.dumps(blocks))[0] == 400

    with closing(model.admin.connect(path)) as db:
        assert db.execute('SELECT COUNT(*) FROM suite_channel_drafts').fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM suite_ai_requests WHERE state='complete'").fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM suite_message_data').fetchone()[0] == 0


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory(prefix='esp-creator-suite-') as folder:
        path, codes = suite.open_workspace(Path(folder), demo=True)
        lock = RLock()
        with suite.SuiteServer(0, path, suite.SuiteAdminHandler, lock) as admin:
            with suite.SuiteServer(0, path, suite.SuiteCustomerHandler, lock,
                                   ai_mode='demo', ai_provider=suite.suite_ai.mock_draft) as portal:
                threads = [Thread(target=server.serve_forever) for server in (admin, portal)]
                for thread in threads:
                    thread.start()
                try:
                    exercise(path, admin.server_port, portal, codes)
                finally:
                    for server in (admin, portal):
                        server.shutdown()
                    for thread in threads:
                        thread.join()
    print('PASS: credit grants, retry and refund, mocked OpenAI request, ready-made sections, social links, SMS and WhatsApp consent, hold and cancellation')


if __name__ == '__main__':
    main()
