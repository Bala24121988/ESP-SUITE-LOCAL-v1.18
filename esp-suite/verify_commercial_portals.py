"""Exercise real commercial handlers with private TLS and a proxy-facing loopback backend."""

from contextlib import closing, ExitStack
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path
import socket
import os
import re
import ssl
from tempfile import TemporaryDirectory
from threading import RLock, Thread
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit

import identity
import model
import suite
import suite_pilot
import verify_pilot_password as passwords
from verify_suite_tls import make_certificate


def request(server, context, path, *, fields=None, origin=None, cookie=None, host=None):
    headers = {'Host': host or urlsplit(server.browser_origin).netloc}
    if origin:
        headers['Origin'] = origin
    if cookie:
        headers['Cookie'] = cookie
    if fields is not None:
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    connection = (HTTPSConnection('127.0.0.1', server.server_port, context=context, timeout=5)
                  if server.tls else HTTPConnection('127.0.0.1', server.server_port, timeout=5))
    with closing(connection):
        connection.request('POST' if fields is not None else 'GET', path,
                           urlencode(fields) if fields is not None else None, headers)
        with connection.getresponse() as response:
            return response.status, response.headers, response.read().decode()


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory(prefix='esp-commercial-http-') as folder, ExitStack() as stack:
        root = Path(folder)
        path, _ = suite.open_workspace(root)
        password = 'Synthetic commercial fixture password'
        with closing(model.admin.connect(path)) as db, db:
            identity.set_password(db, 'workspace-admin', identity.password_config('operator@example.test', password))
        cert, key = make_certificate(root)
        tls = suite.load_tls(cert, key)
        context = ssl.create_default_context(cafile=str(cert))
        lock = RLock()
        with patch.dict(os.environ, {'ESP_ADMIN_HOSTNAME': 'admin.example.test'}):
            admin = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteAdminHandler, lock,
                tls=tls, commercial=True, pilot=True, password_auth=True, require_mfa=True))
        portal = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteCustomerHandler, lock,
            pilot_origin='https://workspace.example.test', commercial=True, pilot=True,
            password_auth=True, require_mfa=True))
        admin.pilot_customer_origin = portal.browser_origin
        for server in (admin, portal):
            worker = Thread(target=server.serve_forever)
            worker.start()
            stack.callback(worker.join)
            stack.callback(server.shutdown)
        # The client represents an HTTPS-terminating proxy; it never contacts DNS or providers.
        with patch.object(passwords, 'request', request):
            assert admin.browser_origin == f'https://admin.example.test:{admin.server_port}'
            assert request(admin, context, '/login', host='another.example.test')[0] == 403
            admin_cookie, _ = passwords.enroll(admin, context, 'operator@example.test', password)
            invitation = suite_pilot.issue(path, 'workspace-admin', 'owner@example.test')
            fields = {'name': 'Commercial fixture', 'owner': 'Fixture owner', 'email': 'owner@example.test',
                      'password': password, 'confirm': password, 'invite': invitation}
            assert request(portal, context, '/request-workspace', fields=fields, origin=portal.browser_origin)[0] == 201
            owner_cookie, _ = passwords.enroll(portal, context, 'owner@example.test', password)
            registration = suite_pilot.requests(path)[0]
            status, _, page = request(admin, context, '/pilot', cookie=admin_cookie)
            assert status == 200
            assert request(admin, context, '/pilot', cookie=admin_cookie, origin=admin.browser_origin,
                           fields={'operation': 'approve', 'request': registration['id'], 'csrf': passwords.csrf(page)})[0] == 303
            customer_routes = ('/', '/contacts', '/templates', '/templates/edit', '/campaigns', '/automation',
                               '/sending', '/messages', '/analytics', '/analytics/export', '/billing',
                               '/brand', '/surveys', '/surveys/new', '/team', '/account', '/developers')
            admin_routes = ('/', '/tenants', '/tenants/' + registration['tenant'], '/queue',
                            '/billing', '/pilot', '/client-plans', '/access', '/audit', '/account', '/abuse', '/reports')
            for server, cookie, routes in ((admin, admin_cookie, admin_routes), (portal, owner_cookie, customer_routes)):
                for route in routes:
                    status, headers, body = request(server, context, route, cookie=cookie)
                    assert status == 200, (route, status)
                    visible = re.sub(r'<[^>]*>', ' ', body).replace('example.test', 'example.com')
                    assert not re.search(r'\b(pilot|demo|simulated|simulation|sandbox|synthetic|fictional|rehearse)\b'
                                         r'|delivery held|local lab|test events|held submission API|\.test\b',
                                         visible, re.I), route
                    assert 'href="/channels"' not in body and 'href="/forms"' not in body
                    if server is admin and route == '/billing':
                        assert 'Plan catalog' in body and 'payment-simulate' not in body
                    if route == '/campaigns':
                        assert "script-src 'self'" in headers['Content-Security-Policy']
                        assert 'src="/static/campaign-time.js"' in body
                        assert request(server, context, '/static/campaign-time.js', cookie=cookie)[0] == 200
                    assert headers['Cache-Control'] == 'no-store'
                    assert headers['X-Content-Type-Options'] == 'nosniff'
                    assert "frame-ancestors 'none'" in headers['Content-Security-Policy']
                    if server is portal:
                        assert headers['Strict-Transport-Security'] == 'max-age=31536000'
            for route in ('/forms', '/channels', '/forms/export'):
                assert request(portal, context, route, cookie=owner_cookie)[0] == 404
            assert request(admin, context, '/billing', cookie=admin_cookie, origin=admin.browser_origin,
                           fields={'operation': 'payment-simulate'})[0] == 404
            assert request(portal, context, '/contacts', host='attacker.example.test', cookie=owner_cookie)[0] == 403
            assert request(portal, context, '/contacts', cookie=owner_cookie, origin='https://attacker.example.test',
                           fields={'operation': 'save'})[0] == 403
            assert request(portal, context, '/', cookie=admin_cookie)[1]['Location'] == '/login'
            assert request(admin, context, '/', cookie=owner_cookie)[1]['Location'] == '/login'
            assert request(portal, context, '/signup')[1]['Location'] == '/login'
            assert request(portal, context, '/pilot-sample', fields={}, origin=portal.browser_origin)[0] == 404
            with closing(model.admin.connect(path)) as db:
                for table in ('v18_domains', 'v18_consent', 'v18_submissions'):
                    assert db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] == 0
            def post(server, cookie, route, **fields):
                page = request(server, context, route, cookie=cookie)[2]
                return request(server, context, route, cookie=cookie, origin=server.browser_origin,
                               fields={**fields, 'csrf': passwords.csrf(page)})[0]

            assert request(portal, context, '/contacts/template.csv', cookie=owner_cookie)[2] == 'email,first_name,last_name\r\n'
            assert post(portal, owner_cookie, '/contacts', operation='add', recipient='first@example.com', consent='yes') == 303
            assert post(portal, owner_cookie, '/contacts', operation='import', consent='yes',
                        csv='email,first_name,last_name\nsecond@example.org,Alex,Smith') == 303
            assert post(portal, owner_cookie, '/contacts', operation='add', recipient='invalid', consent='yes') == 400
            assert post(portal, owner_cookie, '/contacts', operation='add', recipient='third@example.com') == 400
            assert post(admin, admin_cookie, '/abuse', tenant=registration['tenant'], recipient='first@example.com') == 303
            with closing(model.admin.connect(path)) as db:
                assert db.execute('SELECT count(*) FROM v18_consent WHERE tenant=?', (registration['tenant'],)).fetchone()[0] == 2
                assert db.execute('SELECT 1 FROM suppressions WHERE tenant=? AND recipient=?',
                                  (registration['tenant'], 'first@example.com')).fetchone()
                assert not db.execute('SELECT 1 FROM v18_submissions').fetchone()
        print(f'PASS: {len(customer_routes)+len(admin_routes)} commercial authenticated routes, real private admin TLS, proxy Host/Origin, '
              'password/MFA enrollment, approval, secure headers, portal separation and zero sample or sent messages')


if __name__ == '__main__':
    main()
