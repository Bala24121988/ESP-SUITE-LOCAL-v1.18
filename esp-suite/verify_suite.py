"""Verify the integrated ESP suite against one new local database."""

from contextlib import ExitStack, closing
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import re
import socket
import socketserver
import sys
from tempfile import TemporaryDirectory
from threading import RLock, Thread
import time

if '--without-unix-server' in sys.argv and hasattr(socketserver, 'UnixStreamServer'):
    del socketserver.UnixStreamServer

from model import admin
import suite
from verify_customer import Browser


def api(port, code, fields):
    with closing(HTTPConnection('127.0.0.1', port, timeout=5)) as connection:
        connection.request('POST', suite.MESSAGE_PATH, json.dumps(fields),
                           {'Content-Type': 'application/json', 'Authorization': f'Bearer {code}'})
        with connection.getresponse() as response:
            return response.status, json.loads(response.read())


def api_status(port, code, ident):
    with closing(HTTPConnection('127.0.0.1', port, timeout=5)) as connection:
        connection.request('GET', f'{suite.MESSAGE_PATH}/{ident}', headers={'Authorization': f'Bearer {code}'})
        with connection.getresponse() as response:
            return response.status, json.loads(response.read())


def exercise(platform, workspace, codes, path):
    operator = Browser(platform)
    operator.login(codes[0])
    wrong_port = Browser(workspace)
    assert wrong_port.request('/request-workspace')[0] == 404
    assert wrong_port.request('/login', {'code': codes[0]})[0] == 401
    auditor = Browser(platform)
    auditor.login(codes[1])
    tenant = '/tenants/river-labs'
    assert operator.post('/tenants', 'unused', tenant='river-labs', name='River Labs',
                         rpm=20, hourly=50, daily=500, monthly=10000)[0] == 303
    assert operator.post(tenant, 'customer-owner-provision', name='River owner', account='river-owner')[0] == 400
    status, reply = operator.post(tenant, 'domain-challenge', domain='river-labs.example.test')
    assert status == 200
    proof = re.search(r'esp-verification=[A-Za-z0-9_-]+', reply)[0]
    assert operator.post(tenant, 'domain-verify', domain='river-labs.example.test', proof=proof)[0] == 303
    assert operator.post(tenant, 'approve')[0] == 303
    assert operator.post(tenant, 'activate')[0] == 303
    assert auditor.post(tenant, 'customer-owner-provision', name='River owner', account='river-owner')[0] == 403
    status, reply = operator.post(tenant, 'customer-owner-provision', name='River owner', account='river-owner')
    assert status == 200
    owner_code = re.search(r'id="workspace-owner-code">([^<]+)', reply)[1]
    assert owner_code not in operator.request(tenant)[1]
    assert operator.post(tenant, 'customer-owner-provision', name='Other owner', account='river-other')[0] == 400
    assert 'river-owner' not in operator.request('/access')[1]
    assert operator.post('/access', 'staff-role', account='river-owner', role='admin')[0] == 400
    assert Browser(platform).request('/login', {'code': owner_code})[0] == 401

    time.sleep(1.05)
    owner = Browser(workspace)
    owner.login(owner_code)
    assert 'River Labs' in owner.request('/')[1]
    assert 'river-labs.example.test' in owner.request('/sending')[1]
    assert owner.request('/tenants')[0] == 404
    recipient = 'reader@river.example.test'
    assert owner.post('/contacts', 'save', recipient=recipient, source='Local test consent', status='granted')[0] == 303
    status, reply = owner.post('/sending', 'credential-issue', channel='api')
    assert status == 200
    key = re.search(r'Key shown once</strong><code>([^<]+)', reply)[1]
    credential = re.search(r'name="credential" value="([^"]+)', reply)[1]
    assert owner.post('/sending', 'credential-activate', credential=credential)[0] == 303
    assert credential in operator.request(tenant)[1]

    payload = {'request_id': 'order-1', 'sender': 'order@river-labs.example.test', 'recipient': recipient,
               'subject': 'River test order', 'body': 'Synthetic held submission'}
    assert api(workspace, 'invalid-placeholder-secret', payload)[0] == 401
    assert api(workspace, key, payload | {'recipient': 'other@example.com'})[0] == 400
    created, receipt = api(workspace, key, payload)
    assert created == 202 and receipt['state'] == 'held'
    ident = receipt['id']
    assert api(workspace, key, payload) == (200, receipt)
    assert api(workspace, key, payload | {'body': 'Changed content'})[0] == 409
    assert ident in operator.request('/queue?state=held')[1]
    assert ident in owner.request('/messages')[1]
    assert api_status(workspace, key, ident) == (200, receipt)
    assert api_status(workspace, key, 'f' * 32)[0] == 404
    assert operator.post('/queue', 'cancel', submission=ident)[0] == 303
    assert api(workspace, key, payload) == (200, {'id': ident, 'state': 'cancelled'})
    assert 'Cancelled' in owner.request('/messages')[1]
    assert api_status(workspace, key, ident) == (200, {'id': ident, 'state': 'cancelled'})

    template = 'river-invoice'
    assert owner.post('/templates', 'save', id=template, name='Invoice template', subject='Demo statement',
                      body='Synthetic held statement')[0] == 303
    assert owner.post('/campaigns', 'draft', id='river-campaign', name='River Campaign', sender=payload['sender'],
                      recipient=recipient, template=template)[0] == 303
    assert owner.post('/campaigns', 'hold', id='river-campaign', key=key)[0] == 303
    assert owner.post('/campaigns', 'hold', id='river-campaign', key=key)[0] == 303
    event = {'event': 'river-event', 'template': template, 'sender': payload['sender'], 'recipient': recipient, 'key': key}
    assert owner.post('/automation', 'hold', **event)[0] == 303
    assert owner.post('/automation', 'hold', **event)[0] == 303
    assert 'Queued' in owner.request('/campaigns')[1]
    automation = owner.request('/automation')[1]
    assert 'Transactional' in automation and recipient in automation
    assert 'River Labs' in operator.request('/queue?state=held')[1]

    extra = 'zzz@river.example.test'
    csv = f'email,status,source\n{recipient},granted,Local consent\n{extra},granted,Local consent'
    assert owner.post('/contacts', 'import', list='atomic-list', name='Atomic list', csv=csv)[0] == 303
    assert owner.post('/campaigns', 'draft', id='atomic-campaign', name='Atomic campaign', sender=payload['sender'],
                      recipient='', list='atomic-list', template=template)[0] == 303
    assert owner.post('/contacts', 'save', recipient=extra, source='Local withdrawal', status='withdrawn')[0] == 303
    assert owner.post('/campaigns', 'hold', id='atomic-campaign', key=key)[0] == 400
    with closing(admin.connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM customer_events WHERE tenant='river-labs' AND id='river-event'").fetchone()[0] == 1
        assert db.execute("SELECT state FROM customer_campaigns WHERE id='atomic-campaign'").fetchone()[0] == 'draft'
        assert db.execute('SELECT COUNT(*) FROM suite_message_data').fetchone()[0] == 3
        assert db.execute("SELECT COUNT(*) FROM v18_usage WHERE tenant='river-labs'").fetchone()[0] == 3

    assert operator.post('/tenants', 'unused', tenant='private-labs', name='Private Labs',
                         rpm=20, hourly=50, daily=500, monthly=10000)[0] == 303
    status, reply = operator.post('/tenants/private-labs', 'domain-challenge', domain='private.example.test')
    assert status == 200
    proof = re.search(r'esp-verification=[A-Za-z0-9_-]+', reply)[0]
    assert operator.post('/tenants/private-labs', 'domain-verify', domain='private.example.test', proof=proof)[0] == 303
    for operation in ('approve', 'activate'):
        assert operator.post('/tenants/private-labs', operation)[0] == 303
    status, reply = operator.post('/tenants/private-labs', 'customer-owner-provision',
                                  name='Private owner', account='private-owner')
    assert status == 200
    private = Browser(workspace)
    private.login(re.search(r'id="workspace-owner-code">([^<]+)', reply)[1])
    assert ident not in private.request('/messages')[1]
    status, reply = private.post('/sending', 'credential-issue', channel='api')
    assert status == 200
    private_key = re.search(r'Key shown once</strong><code>([^<]+)', reply)[1]
    private_credential = re.search(r'name="credential" value="([^"]+)', reply)[1]
    assert private.post('/sending', 'credential-activate', credential=private_credential)[0] == 303
    assert api_status(workspace, private_key, ident)[0] == 404

    assert operator.post('/billing', 'plan-assign', tenant='river-labs', plan='growth', cadence='monthly')[0] == 303
    assert operator.post('/billing', 'invoice-issue', tenant='river-labs')[0] == 303
    bill_page = owner.request('/billing')[1]
    assert '<td>Growth</td>' in bill_page
    invoice = re.search(r'name="invoice" value="([^"]+)', bill_page)[1]
    assert private.post('/billing', 'sandbox-start', invoice=invoice)[0] == 400
    for _ in range(2):
        assert owner.post('/billing', 'sandbox-start', invoice=invoice)[0] == 303
    checkout = re.search(r'name="checkout" value="([^"]+)', owner.request('/billing')[1])[1]
    assert private.post('/billing', 'sandbox-confirm', checkout=checkout)[0] == 400
    with closing(admin.connect(path)) as db, db:
        assert db.execute('SELECT COUNT(*) FROM suite_checkouts WHERE invoice=?', (invoice,)).fetchone()[0] == 1
        db.execute('UPDATE suite_checkouts SET expires_at=0 WHERE id=?', (checkout,))
    assert owner.post('/billing', 'sandbox-confirm', checkout=checkout)[0] == 400
    assert owner.post('/billing', 'sandbox-start', invoice=invoice)[0] == 303
    later = re.search(r'name="checkout" value="([^"]+)', owner.request('/billing')[1])[1]
    assert later != checkout
    status, reply = owner.post('/team', 'create', account='river-viewer', name='River viewer')
    assert status == 200
    viewer = Browser(workspace)
    viewer.login(re.search(r'id="member-code">([^<]+)', reply)[1])
    assert 'Confirm test payment' not in viewer.request('/billing')[1]
    assert viewer.post('/billing', 'sandbox-confirm', checkout=later)[0] == 403

    assert 'Atomic campaign' in owner.request('/campaigns')[1]
    assert 'Atomic campaign' not in private.request('/campaigns')[1]
    assert private.post('/campaigns', 'cancel', id='atomic-campaign')[0] == 400
    assert viewer.post('/campaigns', 'cancel', id='atomic-campaign')[0] == 403
    assert viewer.post('/contacts', 'save', recipient=recipient, source='Viewer change',
                       status='withdrawn')[0] == 403
    with closing(admin.connect(path)) as db:
        assert db.execute("""SELECT state FROM customer_campaigns
                             WHERE tenant='river-labs' AND id='atomic-campaign'""").fetchone()[0] == 'draft'
        assert db.execute("""SELECT status FROM v18_consent
                             WHERE tenant='river-labs' AND recipient=?""", (recipient,)).fetchone()[0] == 'granted'

    status, reply = owner.post('/sending', 'credential-issue', channel='smtp')
    assert status == 200
    smtp_key = re.search(r'Key shown once</strong><code>([^<]+)', reply)[1]
    with closing(admin.connect(path)) as db:
        smtp_credential = db.execute("""SELECT id FROM v18_credentials
                                        WHERE tenant='river-labs' AND channel='smtp' AND keyhash=?""",
                                     (sha256(smtp_key.encode()).hexdigest(),)).fetchone()[0]
    assert owner.post('/sending', 'credential-activate', credential=smtp_credential)[0] == 303
    private_sending = private.request('/sending')[1]
    assert private_credential in private_sending
    credential_query = '''SELECT id,tenant,channel,active,revoked_at FROM v18_credentials
                          WHERE tenant IN ('river-labs', 'private-labs') ORDER BY id'''
    with closing(admin.connect(path)) as db:
        before = db.execute(credential_query).fetchall()
    assert (credential, 'river-labs', 'api', 1, None) in [tuple(row) for row in before]
    assert (smtp_credential, 'river-labs', 'smtp', 1, None) in [tuple(row) for row in before]
    for foreign_credential in (credential, smtp_credential):
        assert foreign_credential not in private_sending
        for operation in ('credential-activate', 'credential-revoke', 'credential-rotate'):
            assert private.post('/sending', operation, credential=foreign_credential)[0] == 400
            assert viewer.post('/sending', operation, credential=foreign_credential)[0] == 403
    for channel in ('api', 'smtp'):
        assert viewer.post('/sending', 'credential-issue', channel=channel)[0] == 403
    with closing(admin.connect(path)) as db:
        assert db.execute(credential_query).fetchall() == before
    assert api_status(workspace, key, ident) == (200, {'id': ident, 'state': 'cancelled'})

    for _ in range(2):
        assert owner.post('/billing', 'sandbox-confirm', checkout=later)[0] == 303
    assert 'Paid' in owner.request('/billing')[1]
    assert 'Paid' in operator.request('/billing')[1]
    with closing(admin.connect(path)) as db:
        assert db.execute('SELECT COUNT(*),SUM(cents) FROM demo_payments WHERE invoice=?', (invoice,)).fetchone()[:] == (1, 4900)
    assert operator.post('/abuse', 'suppress', tenant='river-labs', recipient=recipient)[0] == 303
    assert api(workspace, key, payload | {'request_id': 'order-2'})[0] == 400
    with closing(admin.connect(path)) as db:
        assert db.execute('SELECT COUNT(*) FROM suite_message_data').fetchone()[0] == 3
        assert db.execute("SELECT COUNT(*) FROM v18_usage WHERE tenant='river-labs'").fetchone()[0] == 3
        assert db.execute("SELECT SUM(attempts) FROM v18_dispatch").fetchone()[0] == 0
    assert operator.post(tenant, 'suspend')[0] == 303
    assert owner.post('/contacts', 'save', recipient='another@river.example.test', source='Local test', status='granted')[0] == 403
    assert api(workspace, key, payload | {'request_id': 'order-3'})[0] == 401
    assert operator.post(tenant, 'activate')[0] == 303
    status, reply = operator.post(tenant, 'customer-owner-reset', account='river-owner')
    assert status == 200
    assert owner.request('/')[0] == 303
    owner.login(re.search(r'id="workspace-owner-code">([^<]+)', reply)[1])
    assert ident in owner.request('/messages')[1]


def main():
    assert __debug__, 'Run with assertions enabled'
    assert [name for _, name in socket.if_nameindex()] == ['lo'], 'Use a disposable loopback-only Linux namespace'
    with TemporaryDirectory(prefix='esp-suite-check-') as temporary:
        directory = Path(temporary) / 'state'
        with suite.workspace_lock(directory), ExitStack() as stack:
            try:
                with suite.workspace_lock(directory):
                    raise AssertionError('A second instance acquired the workspace lock.')
            except ValueError:
                pass
            database, codes = suite.open_workspace(directory)
            lock = RLock()
            management = stack.enter_context(suite.SuiteServer(0, database, suite.SuiteAdminHandler, lock))
            portal = stack.enter_context(suite.SuiteServer(0, database, suite.SuiteCustomerHandler, lock))
            for server in (management, portal):
                worker = Thread(target=server.serve_forever, daemon=True)
                worker.start()
                stack.callback(worker.join)
                stack.callback(server.shutdown)
            exercise(management.server_port, portal.server_port, codes, database)
        with suite.workspace_lock(directory):
            path, generated = suite.open_workspace(directory)
            assert (path, generated) == (database, None)
            with closing(admin.connect(path)) as db:
                assert db.execute("SELECT COUNT(*) FROM v18_tenants WHERE id='river-labs'").fetchone()[0] == 1
            archive = Path(temporary) / 'snapshot.sqlite'
            suite.copy_workspace(path, archive)
        restored = Path(temporary) / 'restored'
        with suite.workspace_lock(restored):
            destination = restored / suite.DATABASE
            suite.copy_workspace(archive, destination)
            try:
                suite.copy_workspace(archive, destination)
                raise AssertionError('Restore replaced an existing workspace.')
            except ValueError:
                pass
            assert suite.open_workspace(restored) == (destination, None)
            with closing(admin.connect(destination)) as db:
                assert db.execute('SELECT COUNT(*) FROM suite_message_data').fetchone()[0] == 3
                assert db.execute('SELECT SUM(attempts) FROM v18_dispatch').fetchone()[0] == 0
    print('PASS: shared tenant, scoped portal sign-in, API, campaign and automation holds, suppression, sandbox checkout, suspension, persistence and snapshot restore')


if __name__ == '__main__':
    main()
