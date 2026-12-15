"""Verify the local preview's browser and account protection contract."""

from contextlib import closing
from http.client import HTTPConnection
import socket
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode

import app
import customer
import model


def exercise(server, name, code):
    port = server.server_port
    host = f'127.0.0.1:{port}'
    origin = 'http://' + host

    def request(path, *, fields=None, headers=None):
        options = {'Host': host}
        if fields is not None:
            options['Content-Type'] = 'application/x-www-form-urlencoded'
        options.update(headers or {})
        with closing(HTTPConnection('127.0.0.1', port, timeout=5)) as connection:
            connection.request('GET' if fields is None else 'POST', path,
                               urlencode(fields) if fields is not None else None, options)
            with connection.getresponse() as response:
                return response.status, response.headers, response.read().decode()

    fields = {'code': code}
    assert request('/login', fields=fields)[0] == 403
    assert request('/login', fields=fields, headers={'Host': 'example.test', 'Origin': origin})[0] == 403
    assert request('/login', fields=fields, headers={'Origin': 'http://example.test'})[0] == 403
    status, headers, _ = request('/login', fields=fields, headers={'Origin': origin})
    assert status == 303
    value = headers['Set-Cookie']
    assert value.startswith(name + '=') and 'HttpOnly' in value and 'SameSite=Strict' in value
    cookie = value.split(';', 1)[0]
    assert request('/', headers={'Cookie': 'wrong_preview=' + cookie.split('=', 1)[1]})[0] == 303
    status, headers, page = request('/', headers={'Cookie': cookie})
    assert status == 200 and 'Cache-Control' in headers and headers['Cache-Control'] == 'no-store'
    assert headers['X-Content-Type-Options'] == 'nosniff'
    assert "frame-ancestors 'none'" in headers['Content-Security-Policy']
    assert "form-action 'self'" in headers['Content-Security-Policy']
    assert code not in page
    session = next(iter(server.sessions.values()))
    assert request('/logout', fields={'csrf': 'unrelated'}, headers={'Origin': origin, 'Cookie': cookie})[0] == 403
    assert request('/logout', fields={'csrf': session.csrf}, headers={'Origin': origin, 'Cookie': cookie})[0] == 303
    assert request('/', headers={'Cookie': cookie})[0] == 303

    status, headers, _ = request('/login', fields=fields, headers={'Origin': origin})
    assert status == 303
    old_cookie = headers['Set-Cookie'].split(';', 1)[0]
    status, headers, _ = request('/login', fields=fields, headers={'Origin': origin})
    assert status == 303 and old_cookie != headers['Set-Cookie'].split(';', 1)[0]
    assert request('/', headers={'Cookie': old_cookie})[0] == 303

    assert request('/login', fields={'code': 'invalid'}, headers={'Origin': origin})[0] == 401
    assert request('/login', fields=fields, headers={'Origin': origin})[0] == 429


def main():
    assert __debug__, 'Run with assertions enabled'
    assert [name for _, name in socket.if_nameindex()] == ['lo'], 'Use a disposable loopback-only Linux namespace'
    for start, name in (
        (lambda db: app.Preview(0, db, 'preview owner', 'preview auditor'), 'esp_preview'),
        (lambda db: customer.CustomerServer(0, db, ('preview owner', 'preview auditor', 'other owner')), 'esp_customer_preview'),
    ):
        with TemporaryDirectory(prefix='esp-preview-security-') as directory:
            with start(model.initialize(directory)) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    exercise(server, name, 'preview owner')
                finally:
                    server.shutdown()
                    thread.join()
    print('PASS: preview loopback, Host and Origin, CSRF, browser headers, session rotation and invalidation, credential secrecy, throttling')


if __name__ == '__main__':
    main()
