"""Serve a disposable commercial browser lab with TLS and loopback-only proxy routing.

Only this fixture resolves workspace.example.test, via its allowlisted CONNECT proxy.
It supplies synthetic DNS proof from the current challenge; no resolver/provider is called.
Credentials and keys are ephemeral. Standard input EOF stops and removes the fixture.
"""

from contextlib import closing, ExitStack
from email import policy
from email.parser import BytesParser
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import select
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import RLock, Thread
from unittest.mock import patch

import identity
import model
import suite


ORIGIN = 'https://workspace.example.test'
EMAIL = 'operator@fixture.example.test'
OWNER = 'owner@commercial.example.test'
DOMAIN = 'mail.example.com'


def certificate(root):
    cert, key = root / 'lab-cert.pem', root / 'lab-key.pem'
    args = ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
            '-subj', '/CN=workspace.example.test', '-addext',
            'subjectAltName=DNS:workspace.example.test,IP:127.0.0.1']
    executable = shutil.which('openssl')
    if executable:
        command = [executable, *args, '-keyout', str(key), '-out', str(cert)]
    elif sys.platform == 'win32' and shutil.which('wsl'):
        def linux(path):
            return '/mnt/' + path.drive[0].lower() + path.as_posix()[2:]
        command = ['wsl', '-d', 'Ubuntu-24.04', '--exec', 'openssl', *args,
                   '-keyout', linux(key), '-out', linux(cert)]
    else:
        raise ValueError('OpenSSL or the documented Ubuntu WSL fixture tooling is required.')
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=30)
    return cert, key


class QuietHandler(BaseHTTPRequestHandler):
    def handle(self):
        try:
            super().handle()
        except ConnectionError:
            # Closing a browser context may reset a pooled connection before a request.
            pass

    def log_message(self, *_args):
        pass


class BrowserSuite(suite.SuiteServer):
    """Retain unexpected application errors; count normal browser TLS cancellations."""

    peer_disconnects = 0

    def handle_error(self, request, client_address):
        if isinstance(sys.exception(), ConnectionError):
            self.peer_disconnects += 1
            return
        super().handle_error(request, client_address)


class HTTPSProxy(QuietHandler):
    """A test reverse proxy; it forwards only the fixed customer host to loopback."""

    protocol_version = 'HTTP/1.0'

    def forward(self):
        if self.headers.get_all('Host') != ['workspace.example.test'] or not self.path.startswith('/'):
            self.send_error(403)
            return
        lengths = self.headers.get_all('Content-Length') or []
        if self.headers.get('Transfer-Encoding') or len(lengths) > 1:
            self.send_error(400)
            return
        size = int(lengths[0]) if lengths and lengths[0].isdigit() else 0
        if size > 65536:
            self.send_error(413)
            return
        body = self.rfile.read(size) if size else None
        headers = {name: value for name, value in self.headers.items()
                   if name.lower() not in ('connection', 'proxy-connection', 'transfer-encoding')}
        with closing(HTTPConnection('127.0.0.1', self.server.backend_port, timeout=10)) as client:
            client.request(self.command, self.path, body, headers)
            with client.getresponse() as response:
                payload = response.read()
                self.send_response(response.status)
                for name, value in response.getheaders():
                    if name.lower() not in ('connection', 'transfer-encoding', 'server', 'date'):
                        self.send_header(name, value)
                self.end_headers()
                try:
                    self.wfile.write(payload)
                except ConnectionError:
                    # Navigation may cancel an already completed backend response.
                    self.close_connection = True

    do_GET = forward
    do_POST = forward


class Tunnel(QuietHandler):
    """Browser proxy mapping fixed test origins directly to this lab's loopback ports."""

    def do_CONNECT(self):
        target = self.server.targets.get(self.path)
        if target is None:
            self.send_error(403)
            return
        with closing(socket.create_connection(('127.0.0.1', target), timeout=5)) as upstream:
            self.send_response(200, 'Connection established')
            self.end_headers()
            peers = (self.connection, upstream)
            while True:
                ready, _, _ = select.select(peers, [], [], 30)
                if not ready:
                    return
                for source in ready:
                    try:
                        data = source.recv(65536)
                        if not data:
                            return
                        (upstream if source is self.connection else self.connection).sendall(data)
                    except ConnectionError:
                        # Browser contexts routinely abort pooled tunnels during navigation/close.
                        return


def start(stack, server):
    stack.enter_context(server)
    server.daemon_threads = True
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    stack.callback(worker.join)
    stack.callback(server.shutdown)
    return server


def main():
    with TemporaryDirectory(prefix='esp-commercial-browser-') as temporary, ExitStack() as stack:
        root = Path(temporary)
        path, _ = suite.open_workspace(root)
        password = secrets.token_urlsafe(24)
        with closing(model.admin.connect(path)) as db, db:
            identity.set_password(db, 'workspace-admin', identity.password_config(EMAIL, password))
        cert, key = certificate(root)
        tls = suite.load_tls(cert, key)
        lock = RLock()
        admin = start(stack, BrowserSuite(0, path, suite.SuiteAdminHandler, lock,
            tls=tls, pilot=True, commercial=True, password_auth=True, require_mfa=True))
        customer = start(stack, BrowserSuite(0, path, suite.SuiteCustomerHandler, lock,
            pilot_origin=ORIGIN, pilot=True, commercial=True, password_auth=True, require_mfa=True))
        admin.pilot_customer_origin = ORIGIN
        reverse = ThreadingHTTPServer(('127.0.0.1', 0), HTTPSProxy)
        reverse.backend_port = customer.server_port
        reverse.socket = tls.wrap_socket(reverse.socket, server_side=True)
        start(stack, reverse)
        tunnel = ThreadingHTTPServer(('127.0.0.1', 0), Tunnel)
        tunnel.targets = {'workspace.example.test:443': reverse.server_port,
                          f'127.0.0.1:{admin.server_port}': admin.server_port}
        start(stack, tunnel)

        proofs = {}
        commercial_domain = model.commercial_domain

        def domain_fixture(path, tenant, operation, name, proof):
            result = commercial_domain(path, tenant, operation, name, proof)
            if operation == 'domain-challenge':
                proofs['_esp-verification.' + name] = result['value']
            return result

        def dns(name):
            if name != '_esp-verification.' + DOMAIN:
                raise AssertionError('The browser fixture attempted an unexpected DNS lookup')
            return [proofs[name]] if name in proofs else []

        with patch.object(model.commercial_admin, 'dns_txt', side_effect=dns), \
                patch.object(model, 'commercial_domain', side_effect=domain_fixture):
            print(json.dumps({'ready': True, 'admin_origin': admin.browser_origin,
                'customer_origin': ORIGIN, 'browser_proxy': f'http://127.0.0.1:{tunnel.server_port}',
                'admin_email': EMAIL, 'admin_password': password, 'owner_email': OWNER, 'domain': DOMAIN}), flush=True)
            sys.stdin.read()
        with closing(model.admin.connect(path)) as db:
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert not db.execute('PRAGMA foreign_key_check').fetchall()
            assert db.execute('SELECT COALESCE(SUM(attempts),0) FROM v18_dispatch').fetchone()[0] == 0
            messages = db.execute('SELECT message FROM suite_message_data').fetchall()
            for row in messages:
                message = BytesParser(policy=policy.default).parsebytes(row[0])
                assert str(message['List-Unsubscribe']).startswith('<' + ORIGIN + '/unsubscribe/')
                assert str(message['List-Unsubscribe-Post']) == 'List-Unsubscribe=One-Click'
            print(json.dumps({'closed': True, 'integrity': 'ok', 'dispatch_attempts': 0,
                'expected_peer_disconnects': admin.peer_disconnects + customer.peer_disconnects,
                'one_click_mime_checked': len(messages),
                'held': db.execute("SELECT COUNT(*) FROM v18_dispatch WHERE state='held'").fetchone()[0]}), flush=True)


if __name__ == '__main__':
    main()
