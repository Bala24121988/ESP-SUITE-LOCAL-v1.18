"""Exercise pilot password sign-in, migration and MFA over trusted loopback TLS."""

from contextlib import closing, ExitStack
from pathlib import Path
import re
import socket
import ssl
from tempfile import TemporaryDirectory
from threading import RLock, Thread
import time

import identity
import model
import suite
from verify_suite_tls import make_certificate, request


def start(stack, database, handler, tls, mutations):
    server = stack.enter_context(suite.SuiteServer(0, database, handler, mutations,
        tls=tls, require_mfa=True, pilot=True, password_auth=True))
    worker = Thread(target=server.serve_forever)
    worker.start()
    stack.callback(worker.join)
    stack.callback(server.shutdown)
    return server


def csrf(page):
    return re.search('name="csrf" value="([^"]+)', page)[1]


def cookie(headers):
    return headers['Set-Cookie'].split('; ', 1)[0]


def enroll(server, context, email, password):
    origin = server.browser_origin
    status, headers, _ = password_step(server, context, email, password)
    assert (status, headers['Location']) == (303, '/account')
    session = cookie(headers)
    assert request(server, context, '/', cookie=session)[1]['Location'] == '/account'
    status, _, page = request(server, context, '/account', cookie=session)
    assert status == 200
    token = csrf(page)
    status, _, page = request(server, context, '/account', cookie=session, origin=origin,
        fields={'operation': 'mfa-start', 'csrf': token})
    assert status == 200
    secret = re.search('id="mfa-setup-key">([^<]+)', page)[1]
    factor = identity.otp(secret, int(time.time()) // 30)
    status, headers, page = request(server, context, '/account', cookie=session, origin=origin,
        fields={'operation': 'mfa-confirm', 'csrf': token, 'factor': factor})
    assert status == 200 and 'Save your one-time recovery codes' in page
    return cookie(headers), re.findall(r'<li><code>([a-f0-9]{20})</code>', page)


def password_step(server, context, email, password, remembered=None):
    origin = server.browser_origin
    status, headers, _ = request(server, context, '/login', fields={'email': email}, origin=origin)
    assert (status, headers['Location']) == (303, '/login/password')
    pending = cookie(headers)
    assert '_signin=' in pending and 'Secure' in headers['Set-Cookie']
    status, _, page = request(server, context, '/login/password', cookie=pending)
    assert status == 200 and 'name="password"' in page and 'name="factor"' not in page
    assert request(server, context, '/', cookie=pending)[1]['Location'] == '/login'
    return request(server, context, '/login/password', fields={'password': password, 'csrf': csrf(page)},
                   origin=origin, cookie=pending + ('; ' + remembered if remembered else ''))


def factor_step(server, context, pending, factor):
    status, _, page = request(server, context, '/login/authenticator', cookie=pending)
    assert status == 200 and 'name="factor"' in page and 'name="password"' not in page
    return request(server, context, '/login/authenticator', fields={'factor': factor, 'csrf': csrf(page)},
                   origin=server.browser_origin, cookie=pending)


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory() as directory, ExitStack() as stack:
        root = Path(directory)
        database, codes = suite.open_workspace(root)
        with closing(model.admin.connect(database)) as db, db:
            db.execute('DROP TABLE suite_commercial_domain_challenges')
            db.execute('DROP TABLE staff_passwords')
            db.execute('DROP TABLE IF EXISTS workspace_design_fonts')
            db.execute('DROP TABLE IF EXISTS workspace_brands')
            db.execute('DROP TABLE IF EXISTS workspace_survey_answers')
            db.execute('DROP TABLE IF EXISTS workspace_surveys')
            db.execute('DROP TABLE IF EXISTS client_plan_publications')
            db.execute('DROP TABLE IF EXISTS workspace_onboarding')
            db.execute('DROP TABLE IF EXISTS client_live_merchant')
            db.execute('PRAGMA user_version=12')
        assert suite.open_workspace(root) == (database, None)
        password = ' test password with spaces '
        replacement = 'new test password 2026'
        with closing(model.admin.connect(database)) as db, db:
            identity.set_password(db, 'workspace-admin', identity.password_config('ADMIN@example.com', password))
            assert tuple(db.execute('SELECT email,length(salt),length(verifier) FROM staff_passwords').fetchone()) == (
                'admin@example.com', 16, 32)
        cert, key = make_certificate(root)
        tls = suite.load_tls(cert, key)
        context = ssl.create_default_context(cafile=str(cert))
        mutations = RLock()
        admin = start(stack, database, suite.SuiteAdminHandler, tls, mutations)
        portal = start(stack, database, suite.SuiteCustomerHandler, tls, mutations)
        admin.pilot_customer_origin = portal.browser_origin
        status, _, login = request(admin, context, '/login')
        assert status == 200 and 'name="email"' in login
        assert all(f'name="{field}"' not in login for field in ('code', 'password', 'factor'))
        assert request(admin, context, '/login', fields={'code': codes[0]}, origin=admin.browser_origin)[0] == 401
        assert request(admin, context, '/login/authenticator')[1]['Location'] == '/login'
        admin_session, recovery = enroll(admin, context, 'ADMIN@example.com', password)
        status, headers, _ = password_step(admin, context, 'admin@example.com', password)
        assert (status, headers['Location']) == (303, '/login/authenticator')
        pending = cookie(headers)
        assert request(admin, context, '/', cookie=pending)[1]['Location'] == '/login'
        assert factor_step(admin, context, pending, 'invalid-code')[0] == 401
        time.sleep(1.05)
        status, headers, _ = factor_step(admin, context, pending, recovery[0])
        assert (status, headers['Location']) == (303, '/')
        admin_session = cookie(headers)
        assert request(admin, context, '/login/authenticator', cookie=pending)[1]['Location'] == '/login'

        status, _, page = request(admin, context, '/pilot', cookie=admin_session)
        assert status == 200
        status, _, page = request(admin, context, '/pilot', origin=admin.browser_origin, cookie=admin_session,
            fields={'csrf': csrf(page), 'operation': 'invite', 'email': 'owner@example.com'})
        assert status == 201
        invite = re.search(r'id="pilot-invite">([^<]+)', page)[1]
        registration = {'name': 'Example Pilot', 'owner': 'Example Owner', 'email': 'owner@example.com',
                        'invite': invite, 'pilot_held': 'yes', 'password': 'a separate customer password'}
        assert request(portal, context, '/request-workspace', fields=registration | {'confirm': 'mismatch'},
                       origin=portal.browser_origin)[0] == 400
        status, _, page = request(portal, context, '/request-workspace', origin=portal.browser_origin,
                                  fields=registration | {'confirm': registration['password']})
        assert status == 201 and 'pilot-owner-code' not in page and 'Sign in with your email' in page
        customer_session, customer_recovery = enroll(portal, context, 'owner@example.com', registration['password'])
        assert 'Awaiting platform approval' in request(portal, context, '/', cookie=customer_session)[2]
        with closing(model.admin.connect(database)) as db:
            assert tuple(db.execute('SELECT state, email FROM suite_pilot_requests').fetchone()) == (
                'pending', 'owner@example.com')
            assert db.execute('SELECT COUNT(*) FROM v18_dispatch').fetchone()[0] == 0

        portal.commercial = True
        creds = (portal, context, 'owner@example.com', registration['password'])
        pending = cookie(password_step(*creds)[1])
        page = request(portal, context, '/login/authenticator', cookie=pending)[2]
        assert 'name="remember_browser"' in page
        status, headers, _ = request(portal, context, '/login/authenticator', cookie=pending,
            origin=portal.browser_origin, fields={'csrf': csrf(page), 'factor': customer_recovery[0], 'remember_browser': 'yes'})
        assert status == 303
        grant, = [c for c in headers.get_all('Set-Cookie') if '_mfa=' in c]
        assert all(part in grant for part in ('Secure', 'HttpOnly', 'SameSite=Strict', 'Max-Age=2592000'))
        grant = grant.split(';')[0]
        assert request(portal, context, '/', cookie=grant)[1]['Location'] == '/login'
        assert password_step(*creds, remembered=grant)[1]['Location'] == '/'
        assert password_step(*creds)[1]['Location'] == '/login/authenticator'
        with closing(model.admin.connect(database)) as db, db:
            db.execute('UPDATE customer_mfa_browsers SET expires=0')
        assert password_step(*creds, remembered=grant)[1]['Location'] == '/login/authenticator'
        portal.commercial = False

        time.sleep(1.05)
        status, _, page = request(admin, context, '/account', cookie=admin_session)
        assert status == 200
        status, headers, _ = request(admin, context, '/account', origin=admin.browser_origin, cookie=admin_session,
            fields={'operation': 'password-change', 'csrf': csrf(page), 'current': password,
                    'password': replacement, 'confirm': replacement})
        assert (status, headers['Location']) == (303, '/login')
        assert request(admin, context, '/pilot', cookie=admin_session)[1]['Location'] == '/login'
        assert password_step(admin, context, 'admin@example.com', password)[0] == 401
        time.sleep(1.05)
        status, headers, _ = password_step(admin, context, 'admin@example.com', replacement)
        assert (status, headers['Location']) == (303, '/login/authenticator')
        assert factor_step(admin, context, cookie(headers), recovery[1])[0] == 303
    print('PASS: schema migration, password-only pilot sign-in, MFA, invite registration, and session revocation')


if __name__ == '__main__':
    main()
