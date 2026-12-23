"""Exercise the local browser workflows over real HTTP and synthetic SQLite."""

from contextlib import closing
from http.client import HTTPConnection
import re
import socket
import socketserver
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode

if '--without-unix-server' in sys.argv and hasattr(socketserver, 'UnixStreamServer'):
    del socketserver.UnixStreamServer

import app
import identity
import model
import time


def exercise(server):
    host = f'127.0.0.1:{server.server_port}'
    origin = 'http://' + host
    cookie = ''

    def request(path, *, fields=None, signed_in=True, from_origin=origin, extra=None):
        headers = {'Host': host} | (extra or {})
        if signed_in and cookie:
            headers['Cookie'] = cookie
        body = None
        if fields is not None:
            headers.update({'Content-Type': 'application/x-www-form-urlencoded', 'Origin': from_origin})
            body = urlencode(fields)
        with closing(HTTPConnection('127.0.0.1', server.server_port, timeout=5)) as conn:
            conn.request('POST' if fields is not None else 'GET', path, body, headers)
            with conn.getresponse() as response:
                return response.status, response.headers, response.read().decode()

    assert request('/')[0] == 303
    code, headers, _ = request('/login')
    assert code == 200 and headers['Referrer-Policy'] == 'same-origin'
    assert request('/login', fields={'code': 'synthetic admin code'}, from_origin='http://other.test')[0] == 403
    assert request('/login', fields={'code': 'synthetic admin code'}, from_origin='null')[0] == 403
    code, headers, _ = request('/login', fields={'code': 'synthetic admin code'})
    assert code == 303 and 'HttpOnly' in headers['Set-Cookie'] and 'SameSite=Strict' in headers['Set-Cookie']
    cookie = headers['Set-Cookie'].split(';', 1)[0]
    code, headers, content = request('/')
    assert code == 200 and all(label in content for label in ('Overview', 'Held', 'Delivered', 'Northstar Labs'))
    assert "frame-ancestors 'none'" in headers['Content-Security-Policy']
    assert headers['Cache-Control'] == 'no-store'
    # Static assets are public and cacheable; pages stay no-store.
    stylesheet = re.search(r'href="(/static/admin\.css\?v=([0-9a-f]{16}))"', content)
    code, headers, _ = request(stylesheet[1])
    assert code == 200 and headers['Cache-Control'] == 'public, max-age=31536000, immutable'
    assert headers['ETag'] == f'"{stylesheet[2]}"'
    code, headers, _ = request('/static/admin.css')
    assert code == 200 and headers['Cache-Control'] == 'no-cache' and headers['ETag'] == f'"{stylesheet[2]}"'
    code, _, body = request('/static/admin.css', extra={'If-None-Match': f'"{stylesheet[2]}"'})
    assert code == 304 and body == ''
    assert request('/static/admin.css', extra={'If-None-Match': '"stale"'})[0] == 200
    assert request('/favicon.ico', signed_in=False)[0] == 204
    csrf = re.search(r'name="csrf" value="([a-zA-Z0-9_-]+)"', content)[1]

    fields = {'tenant': 'smoke-tenant', 'name': '<b>Smoke Tenant</b>', 'rpm': 15,
              'hourly': 100, 'daily': 500, 'monthly': 2000, 'csrf': csrf}
    assert request('/tenants', fields=fields, signed_in=False)[0] == 403
    assert request('/tenants', fields=fields | {'csrf': 'invalid'})[0] == 403
    assert request('/tenants', fields=fields, from_origin='http://other.test')[0] == 403
    code, headers, _ = request('/tenants', fields=fields)
    assert code == 303 and headers['Location'] == '/tenants/smoke-tenant'
    code, _, content = request('/tenants/smoke-tenant')
    assert code == 200 and '&lt;b&gt;Smoke Tenant&lt;/b&gt;' in content and '<b>Smoke Tenant</b>' not in content
    assert request('/tenants/smoke-tenant', fields={'csrf': csrf, 'operation': 'activate'})[0] == 400
    assert 'smoke-tenant' in request('/tenants?q=smoke')[2] and 'northstar' not in request('/tenants?q=smoke')[2]

    tenant = '/tenants/smoke-tenant'
    def action(operation, **arguments):
        return request(tenant, fields={'csrf': csrf, 'operation': operation, **arguments})

    domain = 'smoke.example.test'
    assert action('domain-challenge', domain='mssketch.com')[0] == 400
    code, _, challenge = action('domain-challenge', domain=domain)
    assert code == 200 and '_esp-verification.' + domain in challenge
    proof = re.search(r'<code>(esp-verification=[a-zA-Z0-9_-]{43})</code>', challenge)[1]
    assert action('domain-verify', domain=domain, proof='esp-verification=' + 'a'*43)[0] == 400
    assert action('domain-verify', domain=domain, proof=proof)[0] == 303
    assert action('domain-verify', domain=domain, proof=proof)[0] == 400
    assert action('activate')[0] == 400
    assert action('approve')[0] == 303
    assert action('activate')[0] == 303
    assert action('domain-disable', domain=domain)[0] == 400
    assert action('update-limits', rpm=10, hourly=1, daily=80, monthly=600)[0] == 400
    assert action('update-limits', rpm=10, hourly=60, daily=80, monthly=600)[0] == 303

    code, _, created = action('credential-issue', channel='smtp')
    secret = re.search(r'<code>(esp_[a-zA-Z0-9_-]{64})</code>', created)[1]
    assert code == 200 and secret not in request(tenant)[2]
    with closing(model.admin.connect(server.database)) as db:
        new_key = db.execute("SELECT id FROM v18_credentials WHERE tenant='smoke-tenant'").fetchone()[0]
    assert request('/tenants/northstar', fields={'csrf': csrf, 'operation': 'credential-activate', 'credential': new_key})[0] == 400
    assert action('credential-activate', credential=new_key)[0] == 303
    code, _, rotated = action('credential-rotate', credential=new_key)
    assert code == 200 and 'Key shown once' in rotated and secret not in rotated
    assert action('credential-activate', credential=new_key)[0] == 400
    with closing(model.admin.connect(server.database)) as db:
        active, revoked = db.execute('SELECT active,revoked_at FROM v18_credentials WHERE id=?', (new_key,)).fetchone()
        replacement = db.execute("SELECT id FROM v18_credentials WHERE tenant='smoke-tenant' AND revoked_at IS NULL").fetchone()[0]
        assert active == 0 and revoked is not None
    assert action('credential-revoke', credential=replacement)[0] == 303
    assert action('suspend')[0] == 303
    assert action('domain-disable', domain=domain)[0] == 303
    assert action('domain-delete', domain=domain)[0] == 303
    assert domain not in request(tenant)[2]

    admin_cookie = cookie
    _, headers, _ = request('/login', fields={'code': 'synthetic auditor code'}, signed_in=False)
    cookie = headers['Set-Cookie'].split(';', 1)[0]
    _, _, audience = request(tenant)
    assert 'Auditor' in audience and 'Create key' not in audience and 'Create TXT challenge' not in audience
    auditor_csrf = re.search(r'name="csrf" value="([a-zA-Z0-9_-]+)"', audience)[1]
    assert request(tenant, fields={'csrf': auditor_csrf, 'operation': 'credential-issue', 'channel': 'api'})[0] == 403
    assert request('/tenants', fields=fields | {'csrf': auditor_csrf})[0] == 403
    assert request('/audit')[0] == 200
    assert request('/logout', fields={'csrf': auditor_csrf})[0] == 303
    cookie = admin_cookie
    assert request('/audit')[0] == 200

    assert 'Unknown' in request('/queue?state=unknown')[2]
    unknown_job = f'{6:032x}'
    held_job = f'{4:032x}'
    assert request('/queue', fields={'csrf': csrf, 'submission': unknown_job})[0] == 400
    assert request('/queue', fields={'csrf': csrf, 'submission': held_job})[0] == 303
    assert request('/queue', fields={'csrf': csrf, 'submission': held_job})[0] == 400
    assert request('/abuse', fields={'csrf': csrf, 'tenant': 'northstar', 'recipient': 'bala@mssketch.com'})[0] == 400
    for _ in range(2):
        assert request('/abuse', fields={'csrf': csrf, 'tenant': 'northstar', 'recipient': 'recipient@smoke.example.test'})[0] == 303
    assert request('/abuse')[2].count('recipient@smoke.example.test') == 1
    assert 'Held job cancelled' in request('/audit')[2] and 'Recipient suppressed' in request('/audit')[2]

    def bill(operation, **fields):
        return request('/billing', fields={'csrf': csrf, 'operation': operation, **fields})

    assert bill('plan-create', plan='browser-plan', name='Browser Plan', monthly_price='12.50', annual_price='125.00')[0] == 303
    assert bill('plan-assign', tenant='northstar', plan='browser-plan', cadence='monthly')[0] == 303
    for _ in range(2):
        assert bill('invoice-issue', tenant='northstar')[0] == 303
    with closing(model.admin.connect(server.database)) as db:
        invoice, cents = db.execute('SELECT id,cents FROM demo_invoices').fetchone()
        assert cents == 1250 and db.execute('SELECT COUNT(*) FROM demo_invoices').fetchone()[0] == 1
    assert bill('plan-assign', tenant='northstar', plan='browser-plan', cadence='annual')[0] == 303
    assert bill('invoice-issue', tenant='northstar')[0] == 400
    for _ in range(2):
        assert bill('payment-simulate', invoice=invoice)[0] == 303
    with closing(model.admin.connect(server.database)) as db:
        assert db.execute('SELECT COUNT(*), SUM(cents) FROM demo_payments').fetchone()[:] == (1, 1250)
    assert bill('subscription-cancel', tenant='northstar')[0] == 303
    assert bill('invoice-issue', tenant='northstar')[0] == 400
    assert 'Test payment recorded' in request('/audit')[2]

    with closing(model.admin.connect(server.database)) as db:
        key = model.admin.issue_key(db, 'northstar', 'api')['credential_id']
        with db:
            db.execute('UPDATE v18_credentials SET active=1 WHERE id=?', (key,))
    assert request('/tenants/northstar', fields={'csrf': csrf, 'operation': 'suspend'})[0] == 303
    with closing(model.admin.connect(server.database)) as db:
        assert db.execute('SELECT active FROM v18_credentials WHERE id=?', (key,)).fetchone()[0] == 0
    assert request('/tenants/northstar', fields={'csrf': csrf, 'operation': 'activate'})[0] == 303
    assert 'Tenant suspended' in request('/audit')[2] and 'Tenant activated' in request('/audit')[2]
    admin_cookie = cookie

    def sign_in(code, factor=''):
        return request('/login', fields={'code': code, 'factor': factor}, signed_in=False)

    def access(operation, account, **fields):
        return request('/access', fields={'csrf': csrf, 'operation': operation, 'account': account, **fields})

    assert access('staff-suspend', 'workspace-admin')[0] == 400
    status, _, page = access('staff-create', 'review-staff', role='auditor', name='Review Staff')
    code = re.search('id="issued-access-code">([^<]+)', page)[1]
    assert status == 200 and code not in request('/access')[2]
    with closing(model.admin.connect(server.database)) as db:
        assert db.execute("SELECT code_hash FROM staff WHERE id='review-staff'").fetchone()[0] == identity.digest(code)
    status, headers, _ = sign_in(code)
    assert status == 303
    staff_cookie = headers['Set-Cookie'].split(';', 1)[0]
    cookie = staff_cookie
    assert request('/access')[0] == 403
    assert request('/access', fields={'csrf': re.search('name="csrf" value="([^"]+)', request('/account')[2])[1],
                                      'operation': 'staff-suspend', 'account': 'workspace-admin'})[0] == 403
    cookie = admin_cookie
    assert access('staff-role', 'review-staff', role='admin')[0] == 303
    cookie = staff_cookie
    assert request('/')[0] == 303
    cookie = admin_cookie
    assert access('staff-role', 'review-staff', role='auditor')[0] == 303
    assert access('staff-suspend', 'review-staff')[0] == 303
    assert sign_in(code)[0] == 401
    time.sleep(1.05)
    assert access('staff-restore', 'review-staff')[0] == 303
    status, headers, _ = sign_in(code)
    assert status == 303
    cookie = headers['Set-Cookie'].split(';', 1)[0]
    staff_csrf = re.search('name="csrf" value="([^"]+)', request('/account')[2])[1]
    status, _, page = request('/account', fields={'csrf': staff_csrf, 'operation': 'mfa-start'})
    secret = re.search('id="mfa-setup-key">([^<]+)', page)[1]
    assert status == 200 and secret not in request('/account')[2]
    assert identity.otp('GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ', 59 // 30) == '287082'
    factor = identity.otp(secret, int(time.time()) // 30)
    status, headers, page = request('/account', fields={'csrf': staff_csrf, 'operation': 'mfa-confirm', 'factor': factor})
    codes = re.findall(r'<li><code>([a-f0-9]{20})</code>', page)
    assert status == 200 and len(set(codes)) == 8
    assert request('/')[0] == 303
    cookie = headers['Set-Cookie'].split(';', 1)[0]
    assert codes[0] not in request('/account')[2]
    assert sign_in(code, factor)[0] == 401
    time.sleep(1.05)
    assert sign_in(code, codes[0])[0] == 303
    assert sign_in(code, codes[0])[0] == 401
    time.sleep(1.05)
    cookie = admin_cookie
    status, _, page = access('staff-reset', 'review-staff')
    replacement = re.search('id="issued-access-code">([^<]+)', page)[1]
    assert status == 200 and replacement != code
    assert 'Authenticator enrolled' in request('/audit')[2] and 'Recovery code used' in request('/audit')[2]
    assert sign_in(code, codes[1])[0] == 401
    time.sleep(1.05)
    assert sign_in(replacement)[0] == 303
    assert request('/logout', fields={'csrf': csrf})[0] == 303
    assert request('/')[0] == 303


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run with assertions enabled')
    assert [name for _, name in socket.if_nameindex()] == ['lo'], 'Use a disposable loopback-only Linux namespace'
    with TemporaryDirectory(prefix='esp-super-admin-verify-') as workspace:
        with app.Preview(0, model.initialize(workspace), 'synthetic admin code', 'synthetic auditor code') as preview:
            thread = Thread(target=preview.serve_forever, daemon=True)
            thread.start()
            try:
                exercise(preview)
            finally:
                preview.shutdown()
                thread.join()
    print('PASS: isolated roles, review, limits, demo DNS, credentials, queue, suppression, billing, staff revocation, MFA, recovery and audit')
