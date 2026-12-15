"""Tenant-scoped sandbox checkout over the existing demo ledger."""

from contextlib import closing
import secrets
import time

import billing
from model import admin


SCHEMA = """
CREATE TABLE suite_checkouts (
    id TEXT PRIMARY KEY, invoice TEXT NOT NULL UNIQUE REFERENCES demo_invoices(id),
    cents INTEGER NOT NULL CHECK(cents>0), expires_at INTEGER NOT NULL, confirmed_at INTEGER
)
"""
EXPIRES_AFTER = 900


def checkouts(path, tenant):
    now = int(time.time())
    with closing(admin.connect(path)) as db:
        return {row['invoice']: row['id'] for row in db.execute('''
            SELECT c.invoice,c.id FROM suite_checkouts c JOIN demo_invoices i ON i.id=c.invoice
            WHERE i.tenant=? AND i.status='open' AND c.confirmed_at IS NULL AND c.expires_at>?
        ''', (tenant, now))}


def begin(db, tenant, invoice_id, now):
    invoice = db.execute('SELECT cents,status FROM demo_invoices WHERE id=? AND tenant=?',
                         (invoice_id, tenant)).fetchone()
    if invoice is None:
        raise ValueError('Invoice unavailable.')
    if invoice['status'] != 'open':
        raise ValueError('This invoice is already paid.')
    prior = db.execute('SELECT expires_at FROM suite_checkouts WHERE invoice=?', (invoice_id,)).fetchone()
    if prior and prior['expires_at'] > now:
        return
    db.execute('''INSERT INTO suite_checkouts VALUES (?,?,?,?,NULL)
                  ON CONFLICT(invoice) DO UPDATE SET id=excluded.id,cents=excluded.cents,
                    expires_at=excluded.expires_at,confirmed_at=NULL''',
               (secrets.token_hex(16), invoice_id, invoice['cents'], now + EXPIRES_AFTER))
    admin.audit(db, tenant, 'suite_checkout_started', 'sandbox')


def confirm(db, tenant, checkout_id, now):
    row = db.execute('''SELECT c.invoice,c.expires_at,c.confirmed_at,c.cents AS amount,
                              i.tenant,i.cents,i.status
                        FROM suite_checkouts c JOIN demo_invoices i ON i.id=c.invoice
                        WHERE c.id=? AND i.tenant=?''', (checkout_id, tenant)).fetchone()
    if row is None:
        raise ValueError('Checkout unavailable.')
    if row['confirmed_at'] is not None:
        return
    if row['expires_at'] <= now:
        raise ValueError('The checkout expired. Start a new sandbox checkout.')
    if row['amount'] != row['cents']:
        raise ValueError('The invoice amount no longer matches the checkout.')
    if row['status'] == 'open':
        billing.record_demo_payment(db, row['invoice'], row, now)
        admin.audit(db, tenant, 'suite_checkout_confirmed', 'sandbox')
    db.execute('UPDATE suite_checkouts SET confirmed_at=? WHERE id=?', (now, checkout_id))


def apply(path, tenant, form):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        stamp = int(time.time())
        operation = form.get('operation')
        if operation == 'sandbox-start':
            begin(db, tenant, form.get('invoice', ''), stamp)
        elif operation == 'sandbox-confirm':
            confirm(db, tenant, form.get('checkout', ''), stamp)
        else:
            raise ValueError('Unknown sandbox checkout operation.')
