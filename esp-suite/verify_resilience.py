"""Verify admission backpressure and bounded scheduler progress without delivery."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import socket
import sqlite3
from tempfile import TemporaryDirectory
from time import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import customer
import model
import suite
import suite_messages
import suite_scheduler
from verify_local_baseline import running_portal
from verify_scheduling import issue
from verify_suite import api, api_status


class Resilience(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='esp-resilience-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path, _ = suite.open_workspace(self.root)
        model.create_tenant(self.path, 'northstar', 'Synthetic Northstar', (60, 1000, 5000, 100000))
        with closing(model.admin.connect(self.path)) as db, db:
            db.execute('INSERT INTO v18_domains VALUES (?,?,?,?,?)',
                       ('northstar', 'northstar.example.test', 'fixture', int(time()), 1))
        model.approve_tenant(self.path, 'northstar')
        model.change_tenant(self.path, 'northstar', 'activate')
        suite.provision_owner(self.path, 'workspace-admin', 'northstar',
                              {'account': 'northstar-owner', 'name': 'Synthetic owner'})
        self.key = issue(self.path, 'northstar')['secret']
        self.payload = {'request_id': 'pressure-0', 'sender': 'sender@northstar.example.test',
                        'recipient': 'reader@pressure.example.test', 'subject': 'Held pressure test',
                        'body': 'Synthetic data only.'}
        with closing(model.admin.connect(self.path)) as db, db:
            db.execute('INSERT INTO v18_consent VALUES (?,?,?,?,?)',
                       ('northstar', self.payload['recipient'], 'granted', 'Synthetic fixture', int(time())))

    def counts(self):
        with closing(model.admin.connect(self.path)) as db:
            return tuple(db.execute(sql).fetchone()[0] for sql in (
                'SELECT COUNT(*) FROM suite_message_data',
                'SELECT COUNT(*) FROM v18_submissions',
                'SELECT COUNT(*) FROM v18_usage',
                "SELECT COUNT(*) FROM v18_dispatch WHERE state='held' AND attempts=0"))

    def test_busy_database_returns_retryable_api_response_without_partial_write(self):
        connect = model.admin.connect

        def bounded_connect(path):
            db = connect(path)
            db.execute('PRAGMA busy_timeout=50')
            return db

        with running_portal(suite.SuiteCustomerHandler, self.path) as port:
            with closing(connect(self.path)) as writer:
                writer.execute('BEGIN IMMEDIATE')
                with patch.object(model.admin, 'connect', side_effect=bounded_connect):
                    status, result = api(port, self.key, self.payload)
                self.assertEqual(status, 503)
                self.assertIn('error', result)
                writer.rollback()
            self.assertEqual(self.counts(), (0, 0, 0, 0))
            status, receipt = api(port, self.key, self.payload)
            self.assertEqual(status, 202)
            self.assertEqual(api(port, self.key, self.payload), (200, receipt))
            self.assertEqual(self.counts(), (1, 1, 1, 1))
            with patch.object(suite_messages, 'message_status', side_effect=sqlite3.OperationalError('private-path')):
                status, result = api_status(port, self.key, receipt['id'])
            self.assertEqual(status, 503)
            self.assertNotIn('private-path', str(result))

    def test_concurrent_quota_rejection_and_replay_do_not_leak_reservations(self):
        model.update_limits(self.path, 'northstar', (7, 7, 7, 7))

        def reserve(index):
            fields = self.payload | {'request_id': f'pressure-{index}'}
            try:
                receipt, created = suite_messages.reserve(self.path, self.key, fields)
                return index, receipt, created
            except customer.admission.Rejected as error:
                self.assertIn('quota exceeded', str(error))
                return None

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(reserve, range(48)))
        admitted = [item for item in results if item is not None]
        self.assertEqual(len(admitted), 7)
        self.assertTrue(all(item[2] for item in admitted))
        self.assertEqual(self.counts(), (7, 7, 7, 7))
        with ThreadPoolExecutor(max_workers=8) as pool:
            replays = list(pool.map(reserve, [item[0] for item in admitted] * 3))
        self.assertTrue(all(item and not item[2] for item in replays))
        self.assertEqual(self.counts(), (7, 7, 7, 7))

    def test_scheduler_batch_bound_and_restart_progress(self):
        schedule = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
        with closing(model.admin.connect(self.path)) as db, db:
            customer.save_template(db, 'northstar', {'id': 'batch-template', 'name': 'Batch',
                'subject': 'Batch fixture', 'body': 'Held batch fixture'})
            revision = db.execute("SELECT revision FROM staff WHERE id='northstar-owner'").fetchone()[0]
            for index in range(35):
                customer.draft_campaign(db, 'northstar', {'id': f'batch-{index:03}', 'name': 'Batch',
                    'template': 'batch-template', 'sender': self.payload['sender'],
                    'recipient': self.payload['recipient']})
        session = SimpleNamespace(account='northstar-owner', revision=revision)
        for index in range(35):
            suite_scheduler.arm(self.path, 'northstar', session,
                {'id': f'batch-{index:03}', 'scheduled_at': schedule, 'key': self.key})
        now = int(time()) + 7200
        self.assertEqual(suite_scheduler.process_due(self.path, now), suite_scheduler.BATCH)
        self.assertEqual(self.counts(), (16, 16, 16, 16))
        # Reopening uses persisted state; no in-memory worker cursor is required.
        self.assertEqual(suite.open_workspace(self.root), (self.path, None))
        self.assertEqual(suite_scheduler.process_due(self.path, now), 16)
        self.assertEqual(suite_scheduler.process_due(self.path, now), 3)
        self.assertEqual(suite_scheduler.process_due(self.path, now), 0)
        self.assertEqual(self.counts(), (35, 35, 35, 35))


if __name__ == '__main__':
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    unittest.main(verbosity=2)
