"""Offline regression for the transport mirror: a reviewed re-subscribe lifts the transport suppression,
but never one that was suppressed again or followed by a newer complaint."""
from hashlib import sha256
from pathlib import Path
import sqlite3
import sys
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parent)]
import campaign_transport as transport

SCHEMA = """
CREATE TABLE v18_tenants (id TEXT PRIMARY KEY, name TEXT, active INTEGER, rpm INTEGER, hourly INTEGER,
                          daily INTEGER, monthly INTEGER, created_at INTEGER);
CREATE TABLE v18_credentials (id TEXT PRIMARY KEY, tenant TEXT, channel TEXT, keyhash TEXT, active INTEGER,
                              created_at INTEGER, revoked_at INTEGER);
CREATE TABLE v18_domains (tenant TEXT, domain TEXT, verification_hash TEXT, verified_at INTEGER, active INTEGER,
                          PRIMARY KEY (tenant, domain));
CREATE TABLE v18_consent (tenant TEXT, recipient TEXT, status TEXT, source TEXT, updated_at INTEGER,
                          PRIMARY KEY (tenant, recipient));
CREATE TABLE suppressions (tenant TEXT, recipient TEXT, PRIMARY KEY (tenant, recipient));
CREATE TABLE v18_audit (tenant TEXT, action TEXT, result TEXT, ts INTEGER);
CREATE TABLE v18_complaints (tenant TEXT, event_id TEXT, recipient TEXT, reason TEXT, ts INTEGER);
"""
KEY = sha256(b'fixture-key').hexdigest()


def ledger():
    db = sqlite3.connect(':memory:', isolation_level=None)
    db.executescript(SCHEMA)
    db.execute("INSERT INTO v18_tenants VALUES ('org-a','A',1,10,10,10,10,0)")
    db.execute("INSERT INTO v18_credentials VALUES ('c1','org-a','api',?,1,0,NULL)", (KEY,))
    for recipient in ('back@example.net', 'again@example.net', 'complained@example.net'):
        db.execute("INSERT INTO suppressions VALUES ('org-a',?)", (recipient,))
        db.execute("INSERT INTO v18_consent VALUES ('org-a',?,'withdrawn','unsubscribe',100)", (recipient,))
    # The transport saw a spam complaint after the review was approved at 200.
    db.execute("INSERT INTO v18_complaints VALUES ('org-a','e1','complained@example.net','verified_complaint',300)")
    return db


def snapshot(lifted, blocked=()):
    consent = [[r, 'granted', 'Re-subscribed: website form', 200] for r, _ in lifted]
    return dict(name='A', limits=[10, 10, 10, 10], domains=[], consent=consent, blocked=list(blocked), lifted=lifted)


class TransportLift(unittest.TestCase):
    def test_reviewed_lift_restores_sending(self):
        db = ledger()
        transport.apply(db, 'org-a', KEY, snapshot([['back@example.net', 200]]))
        self.assertIsNone(db.execute("SELECT 1 FROM suppressions WHERE recipient='back@example.net'").fetchone())
        self.assertEqual(db.execute("SELECT status FROM v18_consent WHERE recipient='back@example.net'").fetchone()[0], 'granted')
        self.assertEqual(db.execute("SELECT count(*) FROM v18_audit WHERE action='workspace-resubscribe-lift'").fetchone()[0], 1)

    def test_newer_complaint_or_new_suppression_keeps_block(self):
        db = ledger()
        data = snapshot([['complained@example.net', 200], ['again@example.net', 200]], blocked=['again@example.net'])
        transport.apply(db, 'org-a', KEY, data)
        for recipient in ('complained@example.net', 'again@example.net'):
            self.assertIsNotNone(db.execute('SELECT 1 FROM suppressions WHERE recipient=?', (recipient,)).fetchone())
            self.assertEqual(db.execute('SELECT status FROM v18_consent WHERE recipient=?', (recipient,)).fetchone()[0], 'withdrawn')

    def test_older_snapshots_without_lifts_still_apply(self):
        db = ledger()
        data = snapshot([])
        del data['lifted']
        transport.apply(db, 'org-a', KEY, data)
        self.assertEqual(db.execute('SELECT count(*) FROM suppressions').fetchone()[0], 3)


if __name__ == '__main__':
    unittest.main()
