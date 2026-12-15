"""Verify demo workspace approval and scoped delivery reports."""

from contextlib import ExitStack, closing
import csv
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
import re
import socket
from tempfile import TemporaryDirectory
from threading import RLock, Thread

import model
import suite
import suite_delivery_lab
from verify_customer import Browser
from verify_suite import api


SIGNUP = '/request-workspace'
TENANT = 'requested-labs'
DOMAIN = 'requested.example.test'
RECIPIENT = 'report-reader@requested.example.test'


def export_totals(browser, address):
    status, body = browser.request(address)
    assert status == 200
    rows = list(csv.DictReader(StringIO(body)))
    return rows, {column: sum(int(row[column]) for row in rows) for column in rows[0] if column != 'date_utc'}


def exercise(path, management, portal, codes):
    operator = Browser(management.server_port)
    operator.login(codes[0])
    auditor = Browser(management.server_port)
    auditor.login(codes[1])
    owner = Browser(portal.server_port)
    another = Browser(portal.server_port)
    another.login(codes[2])
    assert 'Request a workspace' in owner.request('/login')[1]
    assert owner.request('/analytics/export')[0] == 303
    assert operator.request(SIGNUP)[0] == 404
    payload = {'tenant': TENANT, 'name': 'Requested Labs', 'account': 'requested-owner', 'owner': 'Requested Owner'}
    assert owner.request(SIGNUP, payload | {'tenant': 'orphan-check', 'account': 'northstar-owner'})[0] == 400
    with closing(model.admin.connect(path)) as db:
        assert not db.execute("SELECT 1 FROM v18_tenants WHERE id='orphan-check'").fetchone()
    status, page = owner.request(SIGNUP, payload)
    assert status == 201
    code = re.search(r'id="requested-owner-code">([^<]+)', page)[1]
    assert owner.request(SIGNUP, payload)[0] == 400
    assert code not in owner.request(SIGNUP)[1]
    owner.login(code)
    assert 'Awaiting platform approval' in owner.request('/')[1]
    assert owner.post('/contacts', 'save', recipient=RECIPIENT, source='Synthetic', status='granted')[0] == 403
    target = '/tenants/' + TENANT
    assert operator.post(target, 'activate')[0] == 400
    status, page = operator.post(target, 'domain-challenge', domain=DOMAIN)
    assert status == 200
    proof = re.search(r'esp-verification=[A-Za-z0-9_-]+', page)[0]
    assert operator.post(target, 'domain-verify', domain=DOMAIN, proof=proof)[0] == 303
    assert auditor.post(target, 'approve')[0] == 403
    assert operator.post(target, 'approve')[0] == 303
    assert operator.post(target, 'activate')[0] == 303
    assert owner.post('/contacts', 'save', recipient=RECIPIENT, source='Synthetic', status='granted')[0] == 303
    credentials = model.manage_credential(path, TENANT, 'credential-issue', channel='api')
    model.manage_credential(path, TENANT, 'credential-activate', credential=credentials['credential_id'])
    fields = {'sender': 'notice@' + DOMAIN, 'recipient': RECIPIENT, 'subject': 'Report fixture',
              'body': 'A synthetic report message.'}
    messages = []
    for key in ('report-delivered', 'report-cancelled', 'old-report'):
        status, result = api(portal.server_port, credentials['secret'], fields | {'request_id': key})
        assert status == 202
        messages.append(result['id'])
    assert operator.post('/queue', 'rehearse-delivery', submission=messages[0])[0] == 200
    assert operator.post('/queue', 'cancel', submission=messages[1])[0] == 303
    with closing(model.admin.connect(path)) as db, db:
        t = int((datetime.now(timezone.utc) - timedelta(days=10)).timestamp())
        db.execute('UPDATE v18_submissions SET created_at=? WHERE id=?', (t, messages[2]))
    assert 'Delivery report' in owner.request('/analytics')[1]
    assert owner.request('/analytics?days=90')[0] == 400
    assert owner.request('/reports/export')[0] == 404
    rows, short = export_totals(owner, '/analytics/export?days=7')
    assert len(rows) == 7 and (short['admitted'], short['delivered'], short['cancelled'], short['held']) == (2, 1, 1, 0)
    rows, long = export_totals(owner, '/analytics/export?days=30&tenant=northstar')
    assert len(rows) == 30 and (long['admitted'], long['held']) == (3, 1)
    assert export_totals(another, '/analytics/export?days=30&tenant=' + TENANT)[1]['admitted'] == 0
    assert export_totals(auditor, f'/reports/export?days=30&tenant={TENANT}')[1] == long


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory(prefix='esp-onboarding-reports-') as temporary:
        workspace = Path(temporary)
        with suite.workspace_lock(workspace), ExitStack() as stack:
            path, codes = suite.open_workspace(workspace, demo=True)
            lab = suite_delivery_lab.open_lab(workspace)
            lock = RLock()
            management = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteAdminHandler, lock, delivery_lab=lab))
            portal = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteCustomerHandler, lock, demo_signup=True))
            for server in (management, portal):
                worker = Thread(target=server.serve_forever)
                worker.start()
                stack.callback(worker.join)
                stack.callback(server.shutdown)
            exercise(path, management, portal, codes)
    print('PASS: demo workspace request, approval and atomic duplicates, scoped UTC reports and CSV exports')


if __name__ == '__main__':
    main()
