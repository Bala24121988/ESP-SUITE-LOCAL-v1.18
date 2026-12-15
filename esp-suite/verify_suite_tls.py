"""Verify the suite's loopback HTTPS transport with disposable trust material."""

from contextlib import ExitStack, closing
from http.client import HTTPSConnection
from pathlib import Path
import re
import socket
import ssl
from subprocess import DEVNULL, run
from tempfile import TemporaryDirectory
from threading import RLock, Thread
import time
from urllib.parse import urlencode

import identity
import suite


def make_certificate(directory):
    cert = directory / 'loopback-cert.pem'
    key = directory / 'loopback-key.pem'
    run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
         '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost,IP:127.0.0.1',
         '-keyout', str(key), '-out', str(cert)], check=True, stdout=DEVNULL, stderr=DEVNULL)
    return cert, key


def request(server, context, path, *, fields=None, origin=None, cookie=None):
    headers = {}
    if fields is not None:
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    if origin:
        headers['Origin'] = origin
    if cookie:
        headers['Cookie'] = cookie
    with closing(HTTPSConnection('127.0.0.1', server.server_port, context=context, timeout=5)) as client:
        client.request('POST' if fields is not None else 'GET', path,
                       urlencode(fields) if fields is not None else None, headers)
        with client.getresponse() as response:
            return response.status, response.headers, response.read().decode()


def exercise(context, management, portal, codes):
    for server, code, cookie_prefix, sibling in (
        (management, codes[0], '__Host-esp_suite_admin=', portal),
        (portal, codes[2], '__Host-esp_suite_customer=', management),
    ):
        address = f'127.0.0.1:{server.server_port}'
        origin = 'https://' + address
        assert request(server, context, '/login')[0] == 200
        assert request(server, context, '/login', fields={'code': code}, origin='http://' + address)[0] == 403
        assert request(server, context, '/login', fields={'code': code},
                       origin=f'https://127.0.0.1:{sibling.server_port}')[0] == 403
        status, headers, _ = request(server, context, '/login', fields={'code': code}, origin=origin)
        assert status == 303
        session_cookie = headers['Set-Cookie']
        assert session_cookie.startswith(cookie_prefix)
        assert {'Secure', 'HttpOnly', 'SameSite=Strict', 'Path=/'} <= set(session_cookie.split('; '))
        assert 'Domain=' not in session_cookie
        cookie = session_cookie.split('; ', 1)[0]
        assert request(sibling, context, '/', cookie=cookie)[0] == 303
        status, _, content = request(server, context, '/', cookie=cookie)
        assert status == 200
        csrf = re.search('name="csrf" value="([^"]+)', content)[1]
        assert request(server, context, '/logout', fields={'csrf': csrf}, cookie=cookie, origin=origin)[0] == 303
        assert request(server, context, '/', cookie=cookie)[0] == 303

    try:
        request(management, ssl.create_default_context(), '/login')
    except ssl.SSLCertVerificationError:
        pass
    else:
        raise AssertionError('Unexpected trust for the disposable TLS certificate')
    with socket.create_connection(('127.0.0.1', management.server_port), timeout=5) as raw:
        try:
            with context.wrap_socket(raw, server_hostname='different.example.test'):
                pass
        except ssl.SSLCertVerificationError:
            pass
        else:
            raise AssertionError('Certificate accepted for unrelated host')
    with socket.create_connection(('127.0.0.1', management.server_port), timeout=5) as raw:
        with context.wrap_socket(raw, server_hostname='127.0.0.1') as secure:
            assert secure.version() in ('TLSv1.2', 'TLSv1.3')


def exercise_enrollment(context, servers, codes):
    for server, code, protected in zip(servers, (codes[0], codes[2]), ('/tenants', '/campaigns')):
        origin = f'https://127.0.0.1:{server.server_port}'
        status, headers, _ = request(server, context, '/login', fields={'code': code}, origin=origin)
        assert status == 303 and headers['Location'] == '/account'
        enrollment_cookie = headers['Set-Cookie'].split('; ', 1)[0]
        status, headers, _ = request(server, context, protected, cookie=enrollment_cookie)
        assert status == 303 and headers['Location'] == '/account'
        status, _, page = request(server, context, '/account', cookie=enrollment_cookie)
        assert status == 200 and 'Set up your authenticator to open the workspace.' in page
        csrf = re.search('name="csrf" value="([^"]+)', page)[1]
        assert request(server, context, protected, fields={'csrf': csrf}, origin=origin, cookie=enrollment_cookie)[0] == 403
        status, _, page = request(server, context, '/account', fields={'csrf': csrf, 'operation': 'mfa-start'},
                                  origin=origin, cookie=enrollment_cookie)
        assert status == 200
        secret = re.search('id="mfa-setup-key">([^<]+)', page)[1]
        otp = identity.otp(secret, int(time.time()) // 30)
        status, headers, page = request(server, context, '/account',
                                        fields={'csrf': csrf, 'operation': 'mfa-confirm', 'factor': otp},
                                        origin=origin, cookie=enrollment_cookie)
        assert status == 200 and 'Save your one-time recovery codes' in page
        cookie = headers['Set-Cookie'].split('; ', 1)[0]
        assert cookie != enrollment_cookie
        assert request(server, context, protected, cookie=enrollment_cookie)[0] == 303
        assert request(server, context, protected, cookie=cookie)[0] == 200
        recovery = re.search(r'<li><code>([a-f0-9]{20})</code>', page)[1]
        assert request(server, context, '/login', fields={'code': code}, origin=origin)[0] == 401
        time.sleep(1.05)
        status, headers, _ = request(server, context, '/login', fields={'code': code, 'factor': recovery}, origin=origin)
        assert status == 303 and headers['Location'] == '/'
        assert request(server, context, protected, cookie=headers['Set-Cookie'].split('; ', 1)[0])[0] == 200
        assert request(server, context, '/login', fields={'code': code, 'factor': recovery}, origin=origin)[0] == 401


def start_server(stack, path, handler, tls, lock, *, require_mfa=False):
    server = stack.enter_context(suite.SuiteServer(0, path, handler, lock, tls=tls, require_mfa=require_mfa))
    worker = Thread(target=server.serve_forever)
    worker.start()
    stack.callback(worker.join)
    stack.callback(server.shutdown)
    return server


def main():
    assert __debug__, 'Run with assertions enabled'
    assert [name for _, name in socket.if_nameindex()] == ['lo'], 'Use a disposable loopback-only Linux namespace'
    with TemporaryDirectory(prefix='esp-suite-tls-') as directory:
        root = Path(directory)
        cert, key = make_certificate(root)
        tls = suite.load_tls(cert, key)
        assert tls.minimum_version == ssl.TLSVersion.TLSv1_2
        context = ssl.create_default_context(cafile=str(cert))
        workspace = root / 'suite-data'
        with suite.workspace_lock(workspace):
            path, codes = suite.open_workspace(workspace, demo=True)
            lock = RLock()
            with ExitStack() as stack:
                management = start_server(stack, path, suite.SuiteAdminHandler, tls, lock)
                portal = start_server(stack, path, suite.SuiteCustomerHandler, tls, lock)
                exercise(context, management, portal, codes)
            with ExitStack() as stack:
                management = start_server(stack, path, suite.SuiteAdminHandler, tls, lock, require_mfa=True)
                portal = start_server(stack, path, suite.SuiteCustomerHandler, tls, lock, require_mfa=True)
                exercise_enrollment(context, (management, portal), codes)

    print('PASS: both TLS portals, certificate verification, same-origin forms, secure cookies, session invalidation, enforced MFA enrollment and recovery')


if __name__ == '__main__':
    main()
