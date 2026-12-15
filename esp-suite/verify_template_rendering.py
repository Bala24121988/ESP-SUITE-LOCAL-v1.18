"""Verify recipient-specific plain text, HTML and pinned template revisions."""

from contextlib import closing
from email import policy
from email.parser import BytesParser
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import RLock, Thread
import time

import model
import suite
import suite_messages
from verify_customer import Browser


TENANT = 'northstar'
ADDRESS = 'reader@render.example.test'
SENDER = 'news@northstar.example.test'


def exercise(path, portal, codes):
    owner = Browser(portal.server_port)
    owner.login(codes[2])
    for tenant in (TENANT, 'papertrail'):
        model.commercial_admin.run(path, 'consent-grant', {'tenant': tenant, 'recipient': ADDRESS, 'source': 'Fixture'})
    other = Browser(portal.server_port)
    other.login(suite.provision_owner(path, 'workspace-admin', 'papertrail',
                                      {'account': 'papertrail-owner', 'name': 'Other owner'}))
    assert other.post('/contacts', 'profile-save', recipient=ADDRESS, first_name='Other tenant name')[0] == 303
    assert owner.post('/contacts', 'profile-save', recipient=ADDRESS, first_name='June & <Co>')[0] == 303
    common = {'id': 'welcome-template', 'name': 'Welcome template', 'subject': 'Welcome {{first_name}}',
              'body': 'For {{email}}\nMessage content.', 'heading': 'Hello {{first_name}}',
              'button': 'View update', 'action_url': 'https://offer.example.test/details?a=1&b=2',
              'format': 'html', 'personalize': 'yes'}
    assert owner.post('/templates', 'save', **(common | {'action_url': 'javascript:invalid'}))[0] == 400
    assert owner.post('/templates', 'save', **(common | {'action_url': 'https://example.com/'}))[0] == 400
    assert owner.post('/templates', 'save', **(common | {'subject': '{{unsupported}}'}))[0] == 400
    assert owner.post('/templates', 'save', **common)[0] == 303
    assert 'Welcome Alex' in owner.request('/templates')[1]
    assert 'Other tenant name' not in owner.request('/templates')[1]
    assert 'Welcome template' not in other.request('/templates')[1]
    assert owner.post('/campaigns', 'draft', id='render-campaign', name='Render campaign', sender=SENDER,
                      recipient=ADDRESS, template=common['id'])[0] == 303
    assert owner.post('/templates', 'save', **(common | {'subject': 'Changed subject'}))[0] == 303
    token = model.manage_credential(path, TENANT, 'credential-issue', channel='api')
    model.manage_credential(path, TENANT, 'credential-activate', credential=token['credential_id'])
    assert owner.post('/campaigns', 'hold', id='render-campaign', key=token['secret'])[0] == 303
    with closing(model.admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT submission,message FROM suite_message_data').fetchone()
        msg = BytesParser(policy=policy.default).parsebytes(row['message'])
        assert msg['Subject'] == 'Welcome June & <Co>'
        assert msg.get_content_type() == 'multipart/alternative'
        plain, html = [part.get_content() for part in msg.iter_parts()]
        assert ADDRESS in plain and 'June & <Co>' in plain and 'https://offer.example.test/details?a=1&b=2' in plain
        assert 'June &amp; &lt;Co&gt;' in html and 'June & <Co>' not in html
        assert 'https://offer.example.test/details?a=1&amp;b=2' in html and 'Other tenant name' not in html
        credential = model.admin.authenticate(db, token['secret'], 'api')
        identical = suite_messages.queue_template(db, credential, f'campaign:render-campaign:{ADDRESS}',
                                                  SENDER, ADDRESS, common['id'], 1, int(time.time()))
        assert identical == row['submission']
        assert db.execute('SELECT COUNT(*) FROM suite_message_data').fetchone()[0] == 1

    unnamed = 'no-profile@render.example.test'
    assert owner.post('/contacts', 'save', recipient=unnamed, source='Fixture', status='granted')[0] == 303
    assert owner.post('/templates', 'save', **(common | {'id': 'plain-template', 'format': 'plain'}))[0] == 303
    assert owner.post('/automation', 'hold', event='plain-event', recipient=unnamed, sender=SENDER,
                      template='plain-template', key=token['secret'])[0] == 303
    with closing(model.admin.connect(path)) as db:
        raw = db.execute('SELECT message FROM suite_message_data WHERE recipient=?', (unnamed,)).fetchone()[0]
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        assert msg['Subject'] == 'Welcome there'
        assert msg.get_content_type() == 'text/plain'
        assert unnamed in msg.get_content()


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory(prefix='esp-template-check-') as directory:
        folder = Path(directory)
        with suite.workspace_lock(folder):
            path, codes = suite.open_workspace(folder, demo=True)
            with suite.SuiteServer(0, path, suite.SuiteCustomerHandler, RLock()) as server:
                worker = Thread(target=server.serve_forever)
                worker.start()
                try:
                    exercise(path, server, codes)
                finally:
                    server.shutdown()
                    worker.join()
    print('PASS: scoped personalization, safe HTML, text fallback, pinned revisions, and stable MIME retry')


if __name__ == '__main__':
    main()
