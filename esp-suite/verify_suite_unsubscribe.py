"""Verify held campaign headers and tenant-scoped one-click opt-out over HTTPS."""

from contextlib import ExitStack, closing
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from http.client import HTTPSConnection
from pathlib import Path
import re
import socket
import ssl
from tempfile import TemporaryDirectory
from threading import RLock
from urllib.parse import urlsplit

import model
import suite
import suite_scheduler
from verify_suite_tls import make_certificate, request, start_server


TENANT = 'northstar'
ADDRESS = 'reader@unsubscribe.example.test'
SECOND = 'scheduled@unsubscribe.example.test'
SENDER = 'campaign@northstar.example.test'


def navigate(server, context, code):
    origin = server.unsubscribe_origin
    status, headers, _ = request(server, context, '/login', fields={'code': code}, origin=origin)
    assert status == 303
    return headers['Set-Cookie'].split('; ', 1)[0]


def operate(server, context, cookie, path, **fields):
    status, _, page = request(server, context, path, cookie=cookie)
    assert status == 200
    csrf = re.search('name="csrf" value="([^"]+)', page)[1]
    return request(server, context, path, fields=fields | {'csrf': csrf},
                   origin=server.unsubscribe_origin, cookie=cookie)[0]


def callback(server, context, path, *, body=None, content_type='application/x-www-form-urlencoded', extra=None):
    headers = {'Content-Type': content_type} if body is not None else {}
    headers.update(extra or {})
    with closing(HTTPSConnection('127.0.0.1', server.server_port, timeout=5, context=context)) as connection:
        connection.request('POST' if body is not None else 'GET', path, body, headers)
        with connection.getresponse() as response:
            payload = response.read()
            return response.status, response.headers, payload


def message(db, campaign):
    row = db.execute('''SELECT m.message,s.content_hash FROM customer_campaign_recipients c
                        JOIN suite_message_data m ON m.submission=c.submission
                        JOIN v18_submissions s ON s.id=m.submission
                        WHERE c.tenant=? AND c.campaign=?''', (TENANT, campaign)).fetchone()
    assert row and sha256(row['message']).hexdigest() == row['content_hash']
    return BytesParser(policy=policy.default).parsebytes(row['message'])


def request_path(mime, origin):
    assert mime['List-Unsubscribe-Post'] == 'List-Unsubscribe=One-Click'
    uri = urlsplit(str(mime['List-Unsubscribe']).strip('<>'))
    assert f'{uri.scheme}://{uri.netloc}' == origin
    assert re.fullmatch(r'/unsubscribe/[A-Za-z0-9_-]{43}', uri.path)
    return uri.path


def exercise(path, server, context, code):
    welcome = 'welcome@unsubscribe.example.test'
    for tenant in (TENANT, 'papertrail'):
        for recipient in (ADDRESS, SECOND, welcome):
            model.commercial_admin.run(path, 'consent-grant', {'tenant': tenant, 'recipient': recipient, 'source': 'Synthetic consent'})
    key = model.manage_credential(path, TENANT, 'credential-issue', channel='api')
    model.manage_credential(path, TENANT, 'credential-activate', credential=key['credential_id'])
    cookie = navigate(server, context, code)
    assert operate(server, context, cookie, '/templates', operation='save', id='email-template',
                   name='Newsletter', subject='Synthetic opt-out check', body='Held newsletter.') == 303

    for ident, address in (('manual-release', ADDRESS), ('scheduled-release', SECOND)):
        assert operate(server, context, cookie, '/campaigns', operation='draft', id=ident, name=ident,
                       sender=SENDER, recipient=address, template='email-template') == 303
    for _ in range(2):
        assert operate(server, context, cookie, '/campaigns', operation='hold', id='manual-release', key=key['secret']) == 303
    due = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
    assert operate(server, context, cookie, '/campaigns', operation='schedule', id='scheduled-release',
                   scheduled_at=due, key=key['secret']) == 303

    # Transactional notifications use the same template pipeline without campaign headers.
    assert operate(server, context, cookie, '/automation', operation='hold', event='receipt-test',
                   template='email-template', sender=SENDER, recipient=SECOND, key=key['secret']) == 303
    assert operate(server, context, cookie, '/automation', operation='create', id='welcome-flow', name='Welcome',
                   trigger='welcome', template='email-template', sender=SENDER) == 303
    for _ in range(2):
        assert operate(server, context, cookie, '/automation', operation='hold', event='welcome-test',
                       workflow='welcome-flow', recipient=welcome, key=key['secret']) == 303

    with closing(model.admin.connect(path)) as db:
        first_path = request_path(message(db, 'manual-release'), server.unsubscribe_origin)
        assert db.execute('SELECT COUNT(*) FROM v18_optout').fetchone()[0] == 2
        event = db.execute('''SELECT m.message FROM customer_events e JOIN suite_message_data m ON m.submission=e.submission
                              WHERE e.tenant=? AND e.id='receipt-test' ''', (TENANT,)).fetchone()
        assert BytesParser(policy=policy.default).parsebytes(event['message'])['List-Unsubscribe'] is None
        automation = db.execute("""SELECT m.message FROM customer_events e
            JOIN suite_message_data m ON m.submission=e.submission
            WHERE e.tenant=? AND e.id='welcome-test'""", (TENANT,)).fetchone()
        automation_path = request_path(BytesParser(policy=policy.default).parsebytes(automation['message']),
                                       server.unsubscribe_origin)
        scheduled = db.execute("SELECT scheduled_at FROM customer_campaigns WHERE tenant=? AND id='scheduled-release'",
                               (TENANT,)).fetchone()[0]
    assert suite_scheduler.process_due(path, scheduled, unsubscribe_origin=server.unsubscribe_origin) == 1
    assert suite_scheduler.process_due(path, scheduled + 1, unsubscribe_origin=server.unsubscribe_origin) == 0
    with closing(model.admin.connect(path)) as db:
        second_path = request_path(message(db, 'scheduled-release'), server.unsubscribe_origin)
        assert db.execute('SELECT COUNT(*) FROM v18_optout').fetchone()[0] == 3

    form = b'List-Unsubscribe=One-Click'
    with closing(model.admin.connect(path)) as db, db:
        for tenant in (TENANT, 'papertrail'):
            for ident in ('news', 'offers'):
                db.execute('INSERT INTO customer_lists VALUES (?,?,?)', (tenant, ident, ident))
                db.execute('INSERT INTO customer_list_members VALUES (?,?,?)', (tenant, ident, ADDRESS))
        db.execute('INSERT INTO customer_list_members VALUES (?,?,?)', (TENANT, 'news', SECOND))
        assert first_path + '/confirm' in message(db, 'manual-release').get_body(('plain',)).get_content()
    assert operate(server, context, cookie, '/campaigns', operation='draft', id='mixed', name='Mixed',
                   sender=SENDER, list='news', template='email-template') == 303
    assert operate(server, context, cookie, '/campaigns', operation='schedule', id='mixed',
                   scheduled_at=due, key=key['secret']) == 303
    status, _, page = callback(server, context, first_path + '/confirm')
    assert status == 200 and b'>Unsubscribe</button>' in page
    status, headers, _ = callback(server, context, first_path)
    assert status == 405 and headers['Allow'] == 'POST'
    assert callback(server, context, first_path, body=b'List-Unsubscribe=Wrong')[0] == 400
    assert callback(server, context, '/unsubscribe/' + 'a' * 43, body=form)[0] == 400
    assert callback(server, context, '/unsubscribe/short', body=form)[0] == 404
    assert callback(server, context, first_path, body=form, extra={'Cookie': cookie})[0] == 400
    with closing(model.admin.connect(path)) as db:
        assert db.execute('SELECT used_at FROM v18_optout WHERE recipient=? AND tenant=?', (ADDRESS, TENANT)).fetchone()[0] is None

    status, headers, body = callback(server, context, first_path, body=form)
    assert status == 204 and headers['Referrer-Policy'] == 'no-referrer' and body == b''
    assert callback(server, context, first_path, body=form)[0] == 204
    assert suite_scheduler.process_due(path, scheduled, unsubscribe_origin=server.unsubscribe_origin) == 1
    with closing(model.admin.connect(path)) as db:
        assert db.execute('SELECT tenant FROM customer_list_members WHERE recipient=?', (ADDRESS,)).fetchall()[0][0] == 'papertrail'
        assert not db.execute('SELECT 1 FROM customer_list_members WHERE tenant=? AND recipient=?', (TENANT, ADDRESS)).fetchone()
        assert message(db, 'mixed')['To'] == SECOND
        assert not db.execute("""SELECT 1 FROM customer_campaign_recipients WHERE tenant=? AND campaign='mixed'
                                 AND recipient=? AND submission IS NOT NULL""", (TENANT, ADDRESS)).fetchone()
    status, _, page = callback(server, context, second_path + '/confirm', body=form, extra={'Cookie': cookie})
    assert status == 200 and b'removed from this sender' in page
    multipart = (b'--fixture\r\nContent-Disposition: form-data; name="List-Unsubscribe"\r\n\r\nOne-Click\r\n'
                 b'--fixture--\r\n')
    assert callback(server, context, second_path, body=multipart,
                    content_type='multipart/form-data; boundary=fixture')[0] == 204
    assert callback(server, context, automation_path)[0] == 405
    assert callback(server, context, automation_path, body=form)[0] == 204
    assert callback(server, context, automation_path, body=form)[0] == 204
    with closing(model.admin.connect(path)) as db:
        for address in (ADDRESS, SECOND, welcome):
            records = db.execute('SELECT tenant,status FROM v18_consent WHERE recipient=? ORDER BY tenant',
                                 (address,)).fetchall()
            assert [tuple(row) for row in records] == [(TENANT, 'withdrawn'), ('papertrail', 'granted')]
        assert db.execute("SELECT COUNT(*) FROM v18_audit WHERE tenant=? AND action='unsubscribe'", (TENANT,)).fetchone()[0] == 3

    assert operate(server, context, cookie, '/campaigns', operation='draft', id='blocked-after-optout',
                   name='Blocked', sender=SENDER, recipient=ADDRESS, template='email-template') == 303
    assert operate(server, context, cookie, '/campaigns', operation='hold', id='blocked-after-optout', key=key['secret']) == 400
    with closing(model.admin.connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM v18_submissions s JOIN suite_message_data m ON m.submission=s.id").fetchone()[0] == 5
        assert db.execute("SELECT COUNT(*) FROM v18_dispatch WHERE attempts>0").fetchone()[0] == 0


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory(prefix='esp-suite-optout-') as directory:
        workspace = Path(directory)
        cert, key = make_certificate(workspace)
        tls = suite.load_tls(cert, key)
        context = ssl.create_default_context(cafile=str(cert))
        with suite.workspace_lock(workspace), ExitStack() as stack:
            path, codes = suite.open_workspace(workspace, demo=True)
            server = start_server(stack, path, suite.SuiteCustomerHandler, tls, RLock())
            exercise(path, server, context, codes[2])
    print('PASS: suite campaign one-click headers, HTTPS POST, GET safety, token replay, consent, and tenant isolation')


if __name__ == '__main__':
    main()
