"""Verify invite-only pilot registration and held onboarding against the packaged suite."""

from contextlib import ExitStack, closing
from http.client import HTTPConnection
from pathlib import Path
import re
import socket
from tempfile import TemporaryDirectory
from threading import RLock, Thread
from urllib.parse import urlencode

import model
import suite
from verify_customer import Browser


def get_code(page, element):
    return re.search(fr'id="{element}">([^<]+)', page)[1]


def exercise(path, management, portal, plain, proxy, codes):
    admin = Browser(management.server_port)
    admin.login(codes[0])
    auditor = Browser(management.server_port)
    auditor.login(codes[1])
    customer = Browser(portal.server_port)
    assert 'Register your organization' in customer.request('/login')[1]
    assert customer.request('/pilot')[0] == 303
    assert Browser(plain.server_port).request('/request-workspace')[0] == 404
    assert Browser(plain.server_port).request('/pilot')[0] == 303
    assert auditor.post('/pilot', 'invite', email='guest@example.com')[0] == 403

    def invite(email):
        code, page = admin.post('/pilot', 'invite', email=email)
        assert code == 201
        token = get_code(page, 'pilot-invite')
        assert token not in admin.request('/pilot')[1]
        return token

    def signup(browser, email, token, name='North Fields'):
        status, page = browser.request('/request-workspace', {
            'email': email, 'invite': token, 'name': name, 'owner': 'Morgan Reed', 'pilot_held': 'yes',
        })
        return status, get_code(page, 'pilot-owner-code') if status == 201 else page

    token = invite('owner@example.com')
    assert signup(customer, 'other@example.com', token)[0] == 400
    assert signup(customer, 'owner@example.com', 'x'*32)[0] == 400
    code, access = signup(customer, 'OWNER@example.com', token, 'North <Fields>')
    assert code == 201
    assert signup(customer, 'owner@example.com', token)[0] == 400
    customer.login(access)
    pending, pending_page = customer.request('/')
    assert pending == 200 and 'Awaiting platform approval' in pending_page and 'North &lt;Fields&gt;' in pending_page
    assert customer.request('/templates/edit')[0] == 403
    csrf = re.search(r'name="csrf" value="([^"]+)"', pending_page)[1]
    assert customer.request('/pilot-sample', {'csrf': csrf})[0] == 403

    with closing(model.admin.connect(path)) as db:
        row = db.execute('SELECT * FROM suite_pilot_requests').fetchone()
        tenant, ident = row['tenant'], row['id']
        assert row['invite_hash'] != token and row['state'] == 'pending'
        assert db.execute('SELECT active FROM v18_tenants WHERE id=?', (tenant,)).fetchone()[0] == 0
    assert auditor.post('/pilot', 'approve', request=ident)[0] == 403
    assert admin.post('/tenants/' + tenant, 'activate')[0] == 303
    assert 'Awaiting platform approval' in customer.request('/')[1]
    assert admin.post('/pilot', 'approve', request=ident)[0] == 303
    assert admin.post('/pilot', 'approve', request=ident)[0] == 303
    assert 'Start your pilot' in customer.request('/')[1]
    assert 'Sample welcome email' in customer.request('/templates')[1]
    assert customer.request('/pilot-sample', {'csrf': csrf})[0] == 303
    assert customer.request('/pilot-sample', {'csrf': csrf})[0] == 303
    assert 'View the sample in Messages' in customer.request('/')[1]
    code, page = customer.request('/messages')
    assert code == 200 and 'Held' in page and 'reader@' + tenant in page

    denied = Browser(portal.server_port)
    code, page = admin.post('/pilot', 'invite', email='prior@example.com', preapprove='yes', purpose='Held fixture review')
    assert code == 201
    approved_invite = get_code(page, 'pilot-invite')
    assert signup(customer, 'prior@example.com', approved_invite)[0] == 201
    assert signup(customer, 'prior@example.com', approved_invite)[0] == 400
    with closing(model.admin.connect(path)) as db:
        assert db.execute("""SELECT p.state,c.required FROM suite_pilot_requests p
            JOIN suite_campaign_policy c ON c.tenant=p.tenant WHERE p.email='prior@example.com'""").fetchone()[:] == ('approved', 1)
    denied_token = invite('denied@example.com')
    code, denied_access = signup(denied, 'denied@example.com', denied_token)
    assert code == 201
    denied.login(denied_access)
    with closing(model.admin.connect(path)) as db:
        denied_id = db.execute("SELECT id FROM suite_pilot_requests WHERE email='denied@example.com'").fetchone()[0]
        queued = db.execute('SELECT state,attempts FROM v18_dispatch').fetchall()
        assert [tuple(row) for row in queued] == [('held', 0)]
        assert db.execute('SELECT COUNT(*) FROM v18_credentials WHERE active=1').fetchone()[0] == 0
        assert db.execute('SELECT COUNT(*) FROM v18_usage').fetchone()[0] == 1
    assert admin.post('/pilot', 'decline', request=denied_id)[0] == 303
    assert 'Pilot request declined' in denied.request('/')[1]
    assert denied.request('/messages')[0] == 200 and 'reader@' + tenant not in denied.request('/messages')[1]

    revoked = invite('revoked@example.com')
    with closing(model.admin.connect(path)) as db:
        revoked_id = db.execute("SELECT id FROM suite_pilot_requests WHERE email='revoked@example.com'").fetchone()[0]
    assert admin.post('/pilot', 'revoke', request=revoked_id)[0] == 303
    assert signup(customer, 'revoked@example.com', revoked)[0] == 400
    expired = invite('expired@example.com')
    with closing(model.admin.connect(path)) as db, db:
        db.execute("UPDATE suite_pilot_requests SET expires_at=0 WHERE email='expired@example.com'")
    assert signup(customer, 'expired@example.com', expired)[0] == 400
    assert Browser(proxy.server_port).request('/request-workspace')[0] == 403
    with closing(HTTPConnection('127.0.0.1', proxy.server_port, timeout=5)) as connection:
        fields = urlencode({'code': access})
        headers = {'Host': 'pilot.example.test', 'Content-Type': 'application/x-www-form-urlencoded'}
        connection.request('POST', '/login', fields, headers | {'Origin': 'http://pilot.example.test'})
        with connection.getresponse() as response:
            assert response.status == 403
            response.read()
        connection.request('POST', '/login', fields, headers | {'Origin': 'https://pilot.example.test'})
        with connection.getresponse() as response:
            cookie = response.getheader('Set-Cookie')
            assert response.status == 303 and cookie.startswith('__Host-esp_suite_customer=')
            assert 'Secure' in cookie and 'SameSite=Strict' in cookie
            response.read()


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    for origin in ('http://pilot.example.test', 'https://pilot.example.test/', 'https://pilot.example.test?'):
        try:
            suite.pilot_hostname(origin)
        except ValueError:
            pass
        else:
            raise AssertionError('Pilot origin validation accepted a noncanonical URL.')
    with TemporaryDirectory(prefix='esp-pilot-') as root, ExitStack() as stack:
        workspace = Path(root)
        path, codes = suite.open_workspace(workspace)
        lock = RLock()
        management = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteAdminHandler, lock, pilot=True))
        portal = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteCustomerHandler, lock, pilot=True))
        management.pilot_customer_origin = portal.browser_origin
        plain = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteCustomerHandler, lock))
        proxy = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteCustomerHandler, lock, pilot=True,
                                                     pilot_origin='https://pilot.example.test'))
        for server in (management, portal, plain, proxy):
            worker = Thread(target=server.serve_forever)
            worker.start()
            stack.callback(worker.join)
            stack.callback(server.shutdown)
        exercise(path, management, portal, plain, proxy, codes)
    print('PASS: pilot invites, expiry, approval, tenant scope, secure proxy origin, sample-only held onboarding and idempotency')


if __name__ == '__main__':
    main()
