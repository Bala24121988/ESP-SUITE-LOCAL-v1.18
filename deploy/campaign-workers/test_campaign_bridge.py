"""Offline regression for the campaign bridge: one bad message must not block a tenant, and an unreachable
transport edge must stop the pass with a clear reason instead of a silent failure."""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import socket
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2] / 'esp-suite'),
                str(Path(__file__).resolve().parents[2] / 'esp-suite' / 'core')]
import campaign_bridge as bridge

IDS = ['0' * 31 + str(index) for index in range(1, 4)]


def ledger():
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    db.executescript('''CREATE TABLE v18_submissions (id TEXT, sender TEXT, recipient TEXT, tenant TEXT, content_hash TEXT, state TEXT);
                        CREATE TABLE customer_campaign_recipients (tenant TEXT, submission TEXT);''')
    for ident in IDS:
        db.execute("INSERT INTO v18_submissions VALUES (?,'news@example.com','reader@example.net','org-a','h','reserved')", (ident,))
        db.execute("INSERT INTO customer_campaign_recipients VALUES ('org-a',?)", (ident,))
    return db


class Unclosable:
    """closing() calls close(); keep the in-memory ledger alive across the pass."""
    def __init__(self, db):
        self.db = db

    def execute(self, *args):
        return self.db.execute(*args)

    def close(self):
        pass


class BridgePass(unittest.TestCase):
    def setUp(self):
        workspace = Unclosable(ledger())
        transport = Unclosable(sqlite3.connect(':memory:'))
        transport.execute('CREATE TABLE v18_submissions (id TEXT)')
        self.patches = [patch.object(bridge.broker, 'readonly',
                                     lambda path: transport if path.name == 'policy.sqlite' else workspace),
                        patch.object(bridge.broker.admin, 'authenticate', lambda *args: {'tenant': 'org-a'}),
                        patch.object(bridge.broker, 'sync_receipt', lambda *args: 'no confirmed receipt'),
                        patch.object(bridge.campaign_policy, 'eligible', lambda *args: True)]
        for item in self.patches:
            item.start()
        self.addCleanup(lambda: [item.stop() for item in self.patches])

    def test_bad_message_is_skipped_and_the_rest_are_admitted(self):
        admitted = []

        def admit(workspace, policy, tenant, ident, key):
            if ident == IDS[0]:
                raise ValueError('Stored message digest does not match.')
            admitted.append(ident)
        errors = StringIO()
        with redirect_stderr(errors), self.assertRaises(SystemExit) as stop:
            bridge.run('org-a', 'key', admit=admit)
        self.assertEqual(stop.exception.code, 1)
        self.assertEqual(admitted, IDS[1:])
        self.assertIn('skipped ' + IDS[0][:12] + ': Stored message digest does not match.', errors.getvalue())
        self.assertIn('2 admitted, 1 skipped', errors.getvalue())
        self.assertNotIn('key', errors.getvalue().replace('org-a', ''))

    def test_unreachable_edge_stops_the_pass_once(self):
        calls = []

        def admit(*args):
            calls.append(args[3])
            raise socket.timeout('timed out')
        with self.assertRaises(bridge.EdgeUnavailable) as stop:
            bridge.run('org-a', 'key', admit=admit)
        self.assertEqual(calls, IDS[:1])
        self.assertIn('timed out', str(stop.exception))

    def test_clean_pass_exits_normally(self):
        admitted = []
        with redirect_stderr(StringIO()):
            bridge.run('org-a', 'key', admit=lambda *args: admitted.append(args[3]))
        self.assertEqual(admitted, IDS)


if __name__ == '__main__':
    unittest.main()
