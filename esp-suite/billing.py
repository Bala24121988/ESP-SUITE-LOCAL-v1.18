"""Local subscriptions and an idempotent test payment ledger."""

from contextlib import closing
from datetime import date, datetime, timezone
import re
import secrets
import time

from model import admin


LEGACY_PLAN_NAMES = {'Demo Starter': 'Starter', 'Demo Growth': 'Growth', 'Demo Scale': 'Scale'}


def plan_display_name(name):
    """Show current names for presets stored in older workspaces and invoices."""
    return LEGACY_PLAN_NAMES.get(name, name)


SCHEMA = """
CREATE TABLE IF NOT EXISTS demo_plans (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, monthly_cents INTEGER NOT NULL CHECK(monthly_cents>0),
    annual_cents INTEGER NOT NULL CHECK(annual_cents>0)
);
CREATE TABLE IF NOT EXISTS demo_subscriptions (
    tenant TEXT PRIMARY KEY REFERENCES v18_tenants, plan TEXT NOT NULL REFERENCES demo_plans,
    cadence TEXT NOT NULL CHECK(cadence IN ('monthly','annual')), active INTEGER NOT NULL CHECK(active IN (0,1)),
    changed_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS demo_invoices (
    id TEXT PRIMARY KEY, tenant TEXT NOT NULL REFERENCES v18_tenants, plan_name TEXT NOT NULL,
    period TEXT NOT NULL, cadence TEXT NOT NULL CHECK(cadence IN ('monthly','annual')),
    service_start TEXT NOT NULL, service_end TEXT NOT NULL CHECK(service_end>service_start),
    cents INTEGER NOT NULL CHECK(cents>0), status TEXT NOT NULL CHECK(status IN ('open','paid')),
    issued_at INTEGER NOT NULL, UNIQUE(tenant,cadence,period)
);
CREATE TABLE IF NOT EXISTS demo_payments (
    invoice TEXT PRIMARY KEY REFERENCES demo_invoices, cents INTEGER NOT NULL CHECK(cents>0),
    recorded_at INTEGER NOT NULL
);
"""


def initialize(path):
    with closing(admin.connect(path)) as db, db:
        db.executescript(SCHEMA)
        db.executemany('INSERT OR IGNORE INTO demo_plans VALUES(?,?,?,?)', (
            ('starter', 'Starter', 1900, 19000),
            ('growth', 'Growth', 4900, 49000),
            ('scale', 'Scale', 9900, 99000),
        ))


def overview(path):
    with closing(admin.connect(path)) as db:
        plans = db.execute('SELECT * FROM demo_plans ORDER BY monthly_cents,id').fetchall()
        tenants = db.execute('SELECT id,name FROM v18_tenants ORDER BY name').fetchall()
        subscriptions = db.execute('''SELECT s.tenant,t.name,p.name AS plan,s.cadence,s.active
                                      FROM demo_subscriptions s JOIN v18_tenants t ON t.id=s.tenant
                                      JOIN demo_plans p ON p.id=s.plan ORDER BY t.name''').fetchall()
        invoices = db.execute('''SELECT i.*,t.name FROM demo_invoices i JOIN v18_tenants t ON t.id=i.tenant
                                 ORDER BY i.issued_at DESC,i.id DESC LIMIT 100''').fetchall()
        totals = db.execute('''SELECT COALESCE(SUM(CASE WHEN status='open' THEN cents END),0) AS due,
                                      COALESCE(SUM(CASE WHEN status='paid' THEN cents END),0) AS received
                               FROM demo_invoices''').fetchone()
        return plans, tenants, subscriptions, invoices, totals


def create_plan(path, plan, name, monthly, annual):
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{2,32}', plan) or not 1 <= len(name) <= 80:
        raise ValueError('Use a plan ID of 3–33 letters, digits, dashes or underscores, and a name.')
    if not 0 < monthly <= 100000000 or not 0 < annual <= 100000000:
        raise ValueError('Plan prices must be between $0.01 and $1,000,000.00.')
    with closing(admin.connect(path)) as db, db:
        db.execute('INSERT INTO demo_plans VALUES(?,?,?,?)', (plan, name, monthly, annual))


def assign_plan(path, tenant, plan, cadence):
    if cadence not in ('monthly', 'annual'):
        raise ValueError('Choose a billing interval.')
    with closing(admin.connect(path)) as db, db:
        if not db.execute('SELECT 1 FROM v18_tenants WHERE id=?', (tenant,)).fetchone():
            raise ValueError('Unknown tenant')
        if not db.execute('SELECT 1 FROM demo_plans WHERE id=?', (plan,)).fetchone():
            raise ValueError('Plan unavailable.')
        changed = db.execute('''INSERT INTO demo_subscriptions VALUES(?,?,?,1,?)
                              ON CONFLICT(tenant) DO UPDATE SET plan=excluded.plan,cadence=excluded.cadence,
                              active=1,changed_at=excluded.changed_at
                              WHERE demo_subscriptions.plan!=excluded.plan OR
                                    demo_subscriptions.cadence!=excluded.cadence OR demo_subscriptions.active=0''',
                             (tenant, plan, cadence, int(time.time())))
        if changed.rowcount:
            admin.audit(db, tenant, 'demo_subscription_assign', 'active')


def cancel_subscription(path, tenant):
    with closing(admin.connect(path)) as db, db:
        row = db.execute('UPDATE demo_subscriptions SET active=0,changed_at=? WHERE tenant=? AND active=1',
                         (int(time.time()), tenant))
        if row.rowcount:
            admin.audit(db, tenant, 'demo_subscription_cancel', 'cancelled')


def interval(cadence, now):
    if cadence == 'annual':
        return str(now.year), date(now.year, 1, 1).isoformat(), date(now.year+1, 1, 1).isoformat()
    next_year = now.year + int(now.month == 12)
    next_month = now.month % 12 + 1
    return (f'{now.year}-{now.month:02d}', date(now.year, now.month, 1).isoformat(),
            date(next_year, next_month, 1).isoformat())


def issue_invoice(path, tenant):
    """Invoice the active period once and reject overlapping cadence changes."""
    now = datetime.now(timezone.utc)
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        plan = db.execute('''SELECT s.cadence,p.name,p.monthly_cents,p.annual_cents FROM demo_subscriptions s
                             JOIN demo_plans p ON p.id=s.plan WHERE s.tenant=? AND s.active=1''', (tenant,)).fetchone()
        if plan is None:
            raise ValueError('Assign an active plan before issuing an invoice.')
        period, start, end = interval(plan['cadence'], now)
        existing = db.execute('''SELECT id,service_start,service_end FROM demo_invoices
                                  WHERE tenant=? AND service_start<? AND service_end>?''', (tenant, end, start)).fetchone()
        if existing:
            if (existing['service_start'], existing['service_end']) != (start, end):
                raise ValueError('An invoice already covers part of this billing period.')
            return existing['id']
        invoice_id = secrets.token_hex(8)
        cents = plan['monthly_cents'] if plan['cadence'] == 'monthly' else plan['annual_cents']
        db.execute("INSERT INTO demo_invoices VALUES(?,?,?,?,?,?,?,?,'open',?)",
                   (invoice_id, tenant, plan['name'], period, plan['cadence'], start, end, cents, int(now.timestamp())))
        admin.audit(db, tenant, 'demo_invoice_issue', 'open')
        return invoice_id


def record_demo_payment(db, invoice_id, invoice, stamp):
    if invoice['status'] == 'paid':
        return
    db.execute('INSERT INTO demo_payments VALUES(?,?,?)', (invoice_id, invoice['cents'], stamp))
    db.execute("UPDATE demo_invoices SET status='paid' WHERE id=?", (invoice_id,))
    admin.audit(db, invoice['tenant'], 'demo_payment_record', 'paid')


def simulate_payment(path, invoice_id):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        invoice = db.execute('SELECT tenant,cents,status FROM demo_invoices WHERE id=?', (invoice_id,)).fetchone()
        if invoice is None:
            raise ValueError('Invoice unavailable.')
        record_demo_payment(db, invoice_id, invoice, int(time.time()))
