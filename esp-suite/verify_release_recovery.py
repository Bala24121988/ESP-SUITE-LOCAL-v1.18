"""Rehearse isolated upgrade and rollback using exact previous and candidate ZIPs."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZipFile


WORKER = r'''
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch
import model
import suite
import suite_pilot
from verify_customer import Browser
from verify_local_baseline import running_portal

phase, root = sys.argv[1], Path(sys.argv[2])
workspace = root / ('rollback' if phase == 'rollback' else 'workspace')
def logical(path):
    with closing(model.admin.connect(path)) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        return sha256('\n'.join(db.iterdump()).encode()).hexdigest()
if phase == 'prepare':
    workspace.mkdir()
    path, codes = suite.open_workspace(workspace, demo=True)
    assert suite.SCHEMA_VERSION == 19, 'Use the previous schema 19 release'
    suite_pilot.issue(path, 'workspace-admin', 'recovery@fixture.example.test')
    with closing(model.admin.connect(path)) as db, db:
        db.execute("""INSERT INTO client_subscriptions
            (id,tenant,plan,name,cadence,amount,recipients,mode,state,created_at,expires_at)
            VALUES ('old-sub','northstar','starter','Starter','monthly',99900,10000,'razorpay-test','ended',1,2)""")
        db.execute("""INSERT INTO client_payments
            (id,subscription,amount,recorded_at,period_end,provider_invoice)
            VALUES ('old-payment','old-sub',99900,1,2,'old-invoice')""")
    suite.copy_workspace(path, root / 'before.sqlite')
    (root / 'fixture.json').write_text(json.dumps({'codes': codes, 'logical': logical(path)}))
elif phase == 'upgrade':
    path = workspace / suite.DATABASE
    prior = json.loads((root / 'fixture.json').read_text())
    # Fail after schema DDL has executed; reopening must see the untouched v19 state.
    migrate = suite.upgrade_db
    def interrupted(db, version):
        migrate(db, version)
        raise sqlite3.OperationalError('injected migration interruption')
    try:
        with patch.object(suite, 'upgrade_db', side_effect=interrupted):
            suite.open_workspace(workspace)
    except sqlite3.OperationalError:
        pass
    else:
        raise AssertionError('Migration interruption was not injected')
    assert logical(path) == prior['logical'], 'Failed migration left partial schema/data'
    assert suite.open_workspace(workspace) == (path, None)
    with closing(model.admin.connect(path)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 20
        assert db.execute("""SELECT s.mode,p.provider_invoice,p.amount FROM client_subscriptions s
            JOIN client_payments p ON p.subscription=s.id WHERE p.id='old-payment'""").fetchone()[:] == ('razorpay-test','old-invoice',99900)
        assert db.execute("SELECT monthly FROM client_plans WHERE id='starter'").fetchone()[0] == 1000
        assert db.execute("SELECT source FROM suite_pilot_requests WHERE email='recovery@fixture.example.test'").fetchone()[0] == 'invite'
    logical(path)
    with running_portal(suite.SuiteCustomerHandler, path) as port:
        owner = Browser(port)
        owner.login(prior['codes'][2])
        assert owner.post('/contacts', 'save', recipient='after@upgrade.example.test',
                          source='Post-upgrade fixture', status='granted')[0] == 303
    # Preserve candidate-only writes for reconciliation rather than overwriting them.
    suite.copy_workspace(path, root / 'after.sqlite')
elif phase == 'rollback':
    prior = json.loads((root / 'fixture.json').read_text())
    workspace.mkdir()
    suite.copy_workspace(root / 'before.sqlite', workspace / suite.DATABASE)
    path, codes = suite.open_workspace(workspace)
    assert codes is None and suite.SCHEMA_VERSION == 19
    assert logical(path) == prior['logical']
    with closing(model.admin.connect(path)) as db:
        assert db.execute("SELECT 1 FROM v18_consent WHERE recipient='after@upgrade.example.test'").fetchone() is None
        assert db.execute('PRAGMA user_version').fetchone()[0] == 19
    with running_portal(suite.SuiteCustomerHandler, path) as port:
        owner = Browser(port)
        owner.login(prior['codes'][2])
        assert owner.request('/contacts')[0] == 200
    with running_portal(suite.SuiteAdminHandler, path) as port:
        admin = Browser(port)
        admin.login(prior['codes'][0])
        assert admin.request('/tenants')[0] == 200
    # The previous app must reject the preserved newer schema rather than downgrade it.
    with closing(model.admin.connect(root / 'after.sqlite')) as db:
        try:
            suite.validate_database(db)
        except ValueError:
            pass
        else:
            raise AssertionError('Previous application accepted the newer database')
else:
    raise AssertionError(phase)
print('PASS: ' + phase)
'''


def extract(archive, target, manifest):
    with ZipFile(archive) as source:
        names = source.namelist()
        assert len(names) == len(set(names)), 'Duplicate archive paths'
        for name in names:
            path = PurePosixPath(name)
            assert not path.is_absolute() and '..' not in path.parts and '\\' not in name and ':' not in name
            assert source.getinfo(name).external_attr >> 16 & 0o170000 != 0o120000, 'Archive symlink'
        reviewed = {manifest}
        for line in source.read(manifest).decode().splitlines():
            expected, relative = line.split(maxsplit=1)
            assert sha256(source.read(relative)).hexdigest() == expected, relative
            reviewed.add(relative)
        if manifest == 'PACKAGE_SHA256SUMS':
            assert set(names) == reviewed, 'Candidate contains unreviewed files'
        source.extractall(target)


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('previous', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--package-log', type=Path,
                        help='also run the extracted candidate release verifier and retain its output')
    args = parser.parse_args()
    report = {'started_utc': datetime.now(timezone.utc).isoformat(), 'phases': {},
              'previous_sha256': sha256(args.previous.read_bytes()).hexdigest(),
              'candidate_sha256': sha256(args.candidate.read_bytes()).hexdigest(),
              'scope': 'synthetic local schema 19 to 20 upgrade and exact source/snapshot rollback; no production RTO/RPO'}
    with TemporaryDirectory(prefix='esp-release-recovery-') as folder:
        root = Path(folder)
        previous, candidate = root / 'previous', root / 'candidate'
        extract(args.previous, previous, 'SOURCE_SHA256SUMS')
        extract(args.candidate, candidate, 'PACKAGE_SHA256SUMS')
        for phase, source in (('prepare', previous), ('upgrade', candidate), ('rollback', previous)):
            start = perf_counter()
            result = subprocess.run([sys.executable, '-B', '-c', WORKER, phase, str(root)],
                                    cwd=source, text=True, capture_output=True, timeout=30, check=True)
            report['phases'][phase] = {'exit_code': result.returncode,
                'elapsed_seconds': round(perf_counter() - start, 3), 'result': result.stdout.strip()}
        report['preserved_candidate_snapshot'] = (root / 'after.sqlite').is_file()
        if args.package_log:
            args.package_log.parent.mkdir(parents=True, exist_ok=True)
            start = perf_counter()
            with args.package_log.open('x', encoding='utf-8') as output:
                result = subprocess.run([sys.executable, '-B', 'verify_release.py'], cwd=candidate,
                                        stdout=output, stderr=subprocess.STDOUT, timeout=300, check=False)
            report['packaged_release'] = {'exit_code': result.returncode,
                'elapsed_seconds': round(perf_counter() - start, 3), 'log': str(args.package_log)}
            assert result.returncode == 0, 'Packaged verification failed; inspect package log'
    report['status'] = 'passed'
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open('x', encoding='utf-8') as output:
        json.dump(report, output, indent=2)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
