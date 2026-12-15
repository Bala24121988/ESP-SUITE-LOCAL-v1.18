"""Compare schema 14 and 15 usage access with synthetic held admissions."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from math import ceil
from pathlib import Path
import platform
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter, time
from unittest.mock import patch

import model
from model import admin
import suite
from verify_local_baseline import running_portal
from verify_suite import api


QUERY = 'SELECT COALESCE(SUM(recipients),0) FROM v18_usage WHERE tenant=? AND ts>?'
INDEX = 'v18_usage_tenant_ts_recipients'
MESSAGES = 80


def summary(seconds):
    ordered = sorted(seconds)
    return '/'.join(f'{value * 1000:.3f}' for value in
                    (median(ordered), ordered[ceil(len(ordered) * .95) - 1], ordered[ceil(len(ordered) * .99) - 1]))


def create_fixture(root, count, skewed, now):
    path, _ = suite.open_workspace(root, demo=True)
    tenants = ['northstar'] + [f'usage-{i:03d}' for i in range(100)]
    with closing(admin.connect(path)) as db, db:
        db.execute(f'DROP INDEX {INDEX}')
        db.execute('PRAGMA user_version=14')
        db.executemany("INSERT INTO v18_tenants VALUES (?, ?, 1, 500, 2000, 10000, 2000000, ?)",
                       ((tenant, tenant, now) for tenant in tenants[1:]))
        db.execute('UPDATE v18_tenants SET rpm=1000,hourly=2000,daily=2000000,monthly=2000000 WHERE id=?',
                   (tenants[0],))
        db.execute('DELETE FROM v18_usage')
        db.executemany("INSERT INTO v18_usage VALUES (?,?,1,'api')",
                       ((tenants[0 if skewed and i % 5 else i % len(tenants)], now - 2 * (i + 3600))
                        for i in range(count)))
        db.execute("INSERT INTO v18_consent VALUES (?,'reader@fixture.example.test','granted','fixture',?)",
                   (tenants[0], now))
    issued = model.manage_credential(path, tenants[0], 'credential-issue', channel='api')
    model.manage_credential(path, tenants[0], 'credential-activate', credential=issued['credential_id'])
    return path, issued['secret']


def measure(path, key, now, index_bytes):
    query_samples = []
    with closing(admin.connect(path)) as db:
        plan = db.execute('EXPLAIN QUERY PLAN ' + QUERY, ('northstar', now - 3600)).fetchone()['detail']
        for _ in range(30):
            started = perf_counter()
            for window in (60, 3600, 86400, 2592000):
                db.execute(QUERY, ('northstar', now - window)).fetchone()
            query_samples.append(perf_counter() - started)
        initial_size = path.stat().st_size
        started = perf_counter()
        with db:
            db.executemany("INSERT INTO v18_usage VALUES ('northstar',?,1,'api')",
                           ((now - 4000000 - i,) for i in range(2000)))
        batch_insert = (perf_counter() - started) * 1000

    waits, holds = [], []

    class MeasuredConnection(sqlite3.Connection):
        transaction_started = None

        def execute(self, sql, parameters=()):
            if sql == 'BEGIN IMMEDIATE':
                started = perf_counter()
                cursor = super().execute(sql, parameters)
                self.transaction_started = perf_counter()
                waits.append(self.transaction_started - started)
                return cursor
            return super().execute(sql, parameters)

        def __exit__(self, *args):
            try:
                return super().__exit__(*args)
            finally:
                if self.transaction_started is not None:
                    holds.append(perf_counter() - self.transaction_started)
                    self.transaction_started = None

    def connect(database):
        db = sqlite3.connect(database, timeout=30, factory=MeasuredConnection)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        return db

    with patch.object(admin, 'connect', connect), running_portal(suite.SuiteCustomerHandler, path) as port:
        def submit(request_id):
            started = perf_counter()
            try:
                status, result = api(port, key, {'request_id': f'usage-{request_id}',
                    'sender': 'news@northstar.example.test', 'recipient': 'reader@fixture.example.test',
                    'subject': 'Held benchmark', 'body': 'Synthetic workload'})
                assert status != 202 or result['state'] == 'held'
            except (OSError, ValueError):
                status = 0
            return status, perf_counter() - started

        started = perf_counter()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(submit, range(MESSAGES)))
        elapsed = perf_counter() - started
    accepted = sum(status == 202 for status, _ in results)
    busy_or_failed = MESSAGES - accepted
    assert accepted == MESSAGES, results
    return (plan, initial_size, index_bytes, batch_insert, summary(query_samples),
            summary([elapsed for _, elapsed in results]), summary(holds), summary(waits),
            accepted / elapsed, busy_or_failed)


def main():
    print(platform.platform(), 'Python', platform.python_version(), 'SQLite', sqlite3.sqlite_version)
    print('distribution,ledger rows,schema,plan,database bytes,index bytes,2000-row insert ms,'
          '4-query p50/p95/p99 ms,HTTP p50/p95/p99 ms,lock-held p50/p95/p99 ms,'
          'lock-wait p50/p95/p99 ms,held admissions/s,busy or failed')
    for skewed in (False, True):
        for count in (1000, 10000, 100000, 1000000):
            with TemporaryDirectory(prefix='esp-usage-benchmark-') as directory:
                root = Path(directory)
                now = int(time())
                old, key = create_fixture(root, count, skewed, now)
                new_root = root / 'schema15'
                new_root.mkdir()
                suite.copy_workspace(old, new_root / suite.DATABASE)
                new, _ = suite.open_workspace(new_root)
                index_growth = new.stat().st_size - old.stat().st_size
                with closing(admin.connect(new)) as db:
                    if db.execute("SELECT sqlite_compileoption_used('ENABLE_DBSTAT_VTAB')").fetchone()[0]:
                        index_growth = db.execute('SELECT SUM(pgsize) FROM dbstat WHERE name=?', (INDEX,)).fetchone()[0]
                for version, path, index_bytes in ((14, old, 0), (15, new, index_growth)):
                    result = measure(path, key, now, index_bytes)
                    print('skewed' if skewed else 'even', count, version,
                          *(f'{value:.3f}' if isinstance(value, float) else value for value in result), sep=',', flush=True)


if __name__ == '__main__':
    main()
