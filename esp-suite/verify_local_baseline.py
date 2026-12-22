"""Check local startup, schema migration and snapshot recovery on Windows or Linux."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import csv
from http.client import HTTPConnection
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, RLock, Thread
from time import perf_counter, time

import model
from model import admin
import suite
import suite_pilot
from verify_customer import Browser
from verify_suite import api, api_status


def check_schema(path):
    with closing(admin.connect(path)) as db:
        assert suite.validate_database(db) == suite.SCHEMA_VERSION
        assert db.execute('PRAGMA foreign_keys').fetchone()[0] == 1
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []


def schema_upgrade(root, version):
    root.mkdir()
    path, _ = suite.open_workspace(root, demo=True)
    with closing(admin.connect(path)) as db, db:
        before = list(map(tuple, db.execute('SELECT id, active FROM v18_tenants ORDER BY id')))
        assert len(before) >= 2
        db.execute('DROP TABLE suite_commercial_domain_challenges')
        if version == 12:
            db.execute('DROP TABLE staff_passwords')
        db.execute('DROP TABLE IF EXISTS workspace_design_fonts')
        db.execute('DROP TABLE IF EXISTS workspace_brands')
        db.execute('DROP TABLE IF EXISTS workspace_survey_answers')
        db.execute('DROP TABLE IF EXISTS workspace_surveys')
        db.execute('DROP TABLE IF EXISTS client_plan_publications')
        db.execute('DROP TABLE IF EXISTS workspace_onboarding')
        db.execute('DROP TABLE IF EXISTS client_live_merchant')
        db.execute(f'PRAGMA user_version={version}')
    assert suite.open_workspace(root) == (path, None)
    check_schema(path)
    with closing(admin.connect(path)) as db:
        assert list(map(tuple, db.execute('SELECT id, active FROM v18_tenants ORDER BY id'))) == before
        assert db.execute('SELECT COUNT(*) FROM staff_passwords').fetchone()[0] == 0
        assert db.execute('SELECT COUNT(*) FROM suite_commercial_domain_challenges').fetchone()[0] == 0
    print(f'PASS DB-TC-001 schema {version} to {suite.SCHEMA_VERSION} fixture retained existing tenants')


@contextmanager
def running_portal(handler, path, **options):
    with suite.SuiteServer(0, path, handler, RLock(), **options) as server:
        assert server.server_address[0] == '127.0.0.1'
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            worker.join()


def portal_smoke(handler, path, code, pages):
    with running_portal(handler, path) as port:
        with closing(HTTPConnection('127.0.0.1', port, timeout=5)) as client:
            client.request('GET', '/login')
            with client.getresponse() as response:
                assert response.status == 200
                assert b'<form' in response.read()
        browser = Browser(port)
        browser.login(code)
        for page in pages:
            assert browser.request(page)[0] == 200, page
        if '/analytics' in pages:
            _, report = browser.request('/analytics?days=7')
            assert 'No messages recorded.' in report
            status, exported = browser.request('/analytics/export?days=7')
            rows = list(csv.DictReader(exported.splitlines()))
            assert status == 200 and len(rows) == 7
            assert all(row['admitted'] == '0' for row in rows)
            print('PASS UI-TC-002 empty delivery report and seven zero-count CSV dates')


def tenant_reports_and_delivery(path, owner_code):
    paper_code = suite.provision_owner(path, 'workspace-admin', 'papertrail',
                                     {'account': 'paper-owner', 'name': 'Papertrail owner'})
    recipient = 'reader@audience.example.test'
    issued = model.manage_credential(path, 'northstar', 'credential-issue', channel='api')
    model.manage_credential(path, 'northstar', 'credential-activate', credential=issued['credential_id'])
    fields = {'request_id': 'local-baseline', 'sender': 'news@northstar.example.test',
              'recipient': recipient, 'subject': 'Synthetic local baseline', 'body': 'Held message fixture.'}
    with running_portal(suite.SuiteCustomerHandler, path) as port:
        owner = Browser(port)
        owner.login(owner_code)
        other = Browser(port)
        other.login(paper_code)
        assert owner.post('/contacts', 'save', recipient=recipient, source='Local fixture', status='granted')[0] == 303
        assert recipient in owner.request('/contacts')[1]
        assert recipient not in other.request('/contacts')[1]
        status, accepted = api(port, issued['secret'], fields)
        assert status == 202 and accepted['state'] == 'held'
        assert api(port, issued['secret'], fields) == (200, accepted)
        assert api_status(port, issued['secret'], accepted['id']) == (200, accepted)
        model.suppress_recipient(path, 'northstar', recipient)
        assert api(port, issued['secret'], fields | {'request_id': 'after-suppression'})[0] == 400
        assert 'No messages recorded.' not in owner.request('/analytics')[1]
        assert 'No messages recorded.' in other.request('/analytics')[1]
        for browser, expected in ((owner, 1), (other, 0)):
            status, report = browser.request('/analytics/export?days=7')
            assert status == 200
            assert sum(int(row['admitted']) for row in csv.DictReader(report.splitlines())) == expected
    with closing(admin.connect(path)) as db:
        row = db.execute("""SELECT d.state, d.attempts FROM v18_dispatch d
                            JOIN suite_message_data m ON m.submission=d.submission""").fetchall()
        assert [tuple(message) for message in row] == [('held', 0)]
    print('PASS EMAIL-TC-001 admission held without transport, replay stayed idempotent, suppression enforced')
    print('PASS TENANT-TC-001 two synthetic owners received their own contact and report scope')


def billing_allowance(path):
    actor = 'workspace-admin'
    email = 'billing-owner@local.example.test'
    invite = suite_pilot.issue(path, actor, email)
    code = suite_pilot.register(path, {'email': email, 'invite': invite, 'name': 'Billing fixture',
                                      'owner': 'Billing owner', 'pilot_held': 'yes'})
    request, tenant = next((row['id'], row['tenant']) for row in suite_pilot.requests(path) if row['email'] == email)
    suite_pilot.review(path, actor, request, 'approve')
    issued = model.manage_credential(path, tenant, 'credential-issue', channel='api')
    model.manage_credential(path, tenant, 'credential-activate', credential=issued['credential_id'])
    domain = suite_pilot.sample_domain(tenant)
    message = {'sender': 'news@' + domain, 'recipient': 'reader@' + domain,
               'subject': 'Quota fixture', 'body': 'Held pilot message.'}
    with running_portal(suite.SuiteCustomerHandler, path, pilot=True) as port:
        owner = Browser(port)
        owner.login(code)
        assert owner.post('/billing', 'choose-plan', plan='starter', cadence='monthly')[0] == 303
        with closing(admin.connect(path)) as db:
            subscription, allowance = db.execute('SELECT id,recipients FROM client_subscriptions WHERE tenant=?',
                                                 (tenant,)).fetchone()
        for _ in range(2):
            assert owner.post('/billing', 'confirm-subscription', subscription=subscription)[0] == 303
        with closing(admin.connect(path)) as db, db:
            db.execute("INSERT INTO v18_usage VALUES (?,?,?,'api')", (tenant, int(time()) - 172800, allowance - 1))

        ready = Barrier(2, timeout=5)

        def submit(request_id):
            ready.wait()
            return api(port, issued['secret'], message | {'request_id': request_id})

        with ThreadPoolExecutor(max_workers=2) as clients:
            outcomes = list(clients.map(submit, ('last-slot-a', 'last-slot-b')))
        assert sorted(status for status, _ in outcomes) == [202, 400]
        assert any('plan allowance' in payload.get('error', '') for _, payload in outcomes)

    with closing(admin.connect(path)) as db:
        assert db.execute('SELECT COUNT(*) FROM client_payments WHERE subscription=?', (subscription,)).fetchone()[0] == 1
        assert db.execute('SELECT SUM(recipients) FROM v18_usage WHERE tenant=?', (tenant,)).fetchone()[0] == allowance
    print('PASS BILLING-TC-001 simulated payment replay and two requests competing for the last plan recipient')


def snapshot_cli(source, root, codes):
    launcher = Path(suite.__file__).resolve()
    snapshot = root / 'snapshot.sqlite'
    restored = root / 'restored'
    start = perf_counter()
    subprocess.run((sys.executable, '-B', str(launcher), '--data-dir', str(source.parent),
                    '--backup', str(snapshot)), check=True, timeout=15, capture_output=True)
    subprocess.run((sys.executable, '-B', str(launcher), '--data-dir', str(restored),
                    '--restore', str(snapshot)), check=True, timeout=15, capture_output=True)
    elapsed = perf_counter() - start
    path = restored / suite.DATABASE
    check_schema(path)
    with closing(admin.connect(source)) as original, closing(admin.connect(path)) as copy:
        assert list(original.iterdump()) == list(copy.iterdump())
        assert copy.execute('SELECT COUNT(*) FROM suite_message_data').fetchone()[0] == 0
    portal_smoke(suite.SuiteCustomerHandler, path, codes[2], ('/',))
    print(f'PASS RECOVERY-TC-001 snapshot and restore commands took {elapsed:.3f}s; restored sign-in passed')


def main():
    if not __debug__:
        raise SystemExit('Run with assertions enabled.')
    with TemporaryDirectory(prefix='esp-local-baseline-') as temporary:
        root = Path(temporary)
        for version in (12, 13):
            schema_upgrade(root / f'migration-{version}', version)
        source = root / 'source'
        source.mkdir()
        path, codes = suite.open_workspace(source, demo=True)
        check_schema(path)
        portal_smoke(suite.SuiteAdminHandler, path, codes[0], ('/', '/tenants', '/queue', '/reports', '/billing'))
        portal_smoke(suite.SuiteCustomerHandler, path, codes[2], ('/', '/contacts', '/campaigns', '/templates',
                                                                 '/analytics', '/sending', '/messages', '/billing'))
        print('PASS UI-TC-001 signed-in HTTP smoke for 13 portal pages')
        snapshot_cli(path, root, codes)
        tenant_reports_and_delivery(path, codes[2])
        billing_allowance(path)


if __name__ == '__main__':
    main()
