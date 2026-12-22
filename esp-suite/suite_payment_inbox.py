"""Durable signed Razorpay subscription event intake and reconciliation."""

from contextlib import closing
from hashlib import sha256
import json
import sqlite3
import time

from model import admin
from suite_plans import REFERENCE, SUBSCRIPTION_EVENTS, apply_refund, require_merchant, update_remote
from suite_razorpay import ACCOUNT_ID, EVENT_ID, PAYMENT_ID, SUBSCRIPTION_ID, ProviderError


V12_SCHEMA = (
    """CREATE TABLE client_webhook_inbox (
        id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, reference TEXT NOT NULL REFERENCES client_subscriptions(id),
        provider_id TEXT NOT NULL, payment_id TEXT, period_end INTEGER, account_id TEXT, received_at INTEGER NOT NULL,
        operation TEXT NOT NULL CHECK(operation IN ('subscription','charge','refund')),
        state TEXT NOT NULL CHECK(state IN ('pending','complete','failed')), attempts INTEGER NOT NULL DEFAULT 0,
        next_attempt INTEGER NOT NULL, last_error TEXT NOT NULL DEFAULT ''
    )""",
    """CREATE INDEX client_webhook_due ON client_webhook_inbox(next_attempt) WHERE state='pending'""",
)
MAX_ATTEMPTS = 8


def migrate(db):
    db.execute('ALTER TABLE client_webhook_inbox RENAME TO client_webhook_inbox_v14')
    db.execute("""CREATE TABLE client_webhook_inbox (
        id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, reference TEXT REFERENCES client_subscriptions(id),
        provider_id TEXT, payment_id TEXT, period_end INTEGER, account_id TEXT, received_at INTEGER NOT NULL,
        operation TEXT NOT NULL CHECK(operation IN ('subscription','charge','refund')),
        state TEXT NOT NULL CHECK(state IN ('pending','complete','failed')), attempts INTEGER NOT NULL DEFAULT 0,
        next_attempt INTEGER NOT NULL, last_error TEXT NOT NULL DEFAULT '',
        CHECK ((reference IS NULL) = (provider_id IS NULL)),
        CHECK (operation = 'refund' OR reference IS NOT NULL),
        CHECK (operation = 'subscription' OR payment_id IS NOT NULL)
    )""")
    columns = ('id,fingerprint,reference,provider_id,payment_id,period_end,account_id,received_at,'
               'operation,state,attempts,next_attempt,last_error')
    db.execute(f'INSERT INTO client_webhook_inbox ({columns}) SELECT {columns} FROM client_webhook_inbox_v14')
    db.execute('DROP TABLE client_webhook_inbox_v14')
    db.execute(V12_SCHEMA[1])
    db.execute("""CREATE INDEX client_webhook_refunds ON client_webhook_inbox(payment_id)
                  WHERE operation='refund' AND state<>'complete'""")


def decode(raw, provider):
    try:
        event = json.loads(raw)
        account_id = event.get('account_id')
        if provider.account_id and account_id != provider.account_id:
            raise PermissionError('Razorpay merchant account does not match.')
        if account_id is not None and (not isinstance(account_id, str) or not ACCOUNT_ID.fullmatch(account_id)):
            raise ValueError('Invalid Razorpay merchant account ID.')
        kind = event['event']
        if kind == 'refund.processed':
            payment_id = event['payload']['refund']['entity']['payment_id']
            if not PAYMENT_ID.fullmatch(payment_id):
                raise ValueError('Invalid refund payment reference.')
            return None, None, payment_id, None, account_id, 'refund'
        if kind not in SUBSCRIPTION_EVENTS:
            return None
        data = event['payload']
        subscription = data['subscription']['entity']
        notes = subscription.get('notes')
        reference = notes.get('esp_reference') if isinstance(notes, dict) else None
        if not isinstance(reference, str) or not REFERENCE.fullmatch(reference):
            return None
        provider_id = subscription['id']
        if not SUBSCRIPTION_ID.fullmatch(provider_id):
            raise ValueError('Invalid subscription reference in webhook.')
        if kind == 'subscription.charged':
            payment_id, period_end = data['payment']['entity']['id'], subscription['current_end']
            if not PAYMENT_ID.fullmatch(payment_id) or type(period_end) is not int or not 0 < period_end < 2**40:
                raise ValueError('Invalid payment reference or billing period in webhook.')
            return reference, provider_id, payment_id, period_end, account_id, 'charge'
        return reference, provider_id, None, None, account_id, 'subscription'
    except (KeyError, AttributeError, TypeError, RecursionError) as error:
        raise ValueError('Invalid subscription webhook payload.') from error


def receive(path, provider, raw, event_id, signature):
    if not provider.signed(raw, signature):
        raise PermissionError('Invalid Razorpay webhook signature.')
    if not EVENT_ID.fullmatch(event_id):
        raise ValueError('Invalid webhook event ID.')
    fields = decode(raw, provider)
    if fields is None:
        return
    fingerprint = sha256(raw).hexdigest()
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        # The provider expects acknowledgement within five seconds. Let it retry contention.
        db.execute('PRAGMA busy_timeout=1500')
        db.execute('BEGIN IMMEDIATE')
        require_merchant(db, provider)
        for table in ('client_webhook_inbox', 'client_webhooks'):
            existing = db.execute(f'SELECT fingerprint FROM {table} WHERE id=?', (event_id,)).fetchone()
            if existing:
                if existing['fingerprint'] != fingerprint:
                    raise ValueError('This webhook ID has different content.')
                return
        if fields[-1] == 'refund':
            linked = db.execute('''SELECT s.id,s.provider_id FROM client_subscriptions s
                JOIN client_payments p ON p.subscription=s.id
                WHERE p.id=? AND s.mode=? AND p.provider_invoice IS NOT NULL''', (fields[2], provider.mode)).fetchone()
            if linked:
                fields = linked['id'], linked['provider_id'], *fields[2:]
        else:
            known = db.execute("SELECT provider_id FROM client_subscriptions WHERE id=? AND mode=?",
                               (fields[0], provider.mode)).fetchone()
            if not known:
                return
            if known['provider_id'] and known['provider_id'] != fields[1]:
                raise ValueError('The event does not belong to the linked subscription.')
        db.execute("""INSERT INTO client_webhook_inbox
            (id,fingerprint,reference,provider_id,payment_id,period_end,account_id,operation,received_at,state,next_attempt)
            VALUES (?,?,?,?,?,?,?,?,?,'pending',?)""", (event_id, fingerprint, *fields, now, now))


def verify_payment(provider, row):
    payment_id = row['payment_id']
    payment = provider.payment(payment_id)
    if payment.get('id') != payment_id or payment.get('currency') != 'INR' or type(payment.get('amount')) is not int:
        raise ValueError('Razorpay payment identity, currency or amount could not be verified.')
    refunded = payment.get('amount_refunded', 0)
    if (type(refunded) is not int or not 0 <= refunded <= payment['amount']
            or (payment.get('status') == 'refunded' and not refunded)):
        raise ValueError('Invalid Razorpay refund amount.')
    if payment.get('status') not in ('captured', 'refunded'):
        raise ProviderError('The matching payment is not captured yet.')
    invoice = provider.subscription_invoice(row['provider_id'], payment_id)
    if (invoice.get('id') != payment.get('invoice_id') or invoice.get('currency') != 'INR'
            or invoice.get('amount_paid') != payment['amount']):
        raise ValueError('The payment does not match its paid subscription invoice.')
    if invoice.get('status') != 'paid':
        raise ProviderError('The matching invoice has not been paid yet.')
    invoice_end = invoice.get('billing_end')
    if provider.mode == 'razorpay-live' and type(invoice_end) is not int:
        raise ValueError('The live invoice requires a verified billing period.')
    if invoice_end is not None and invoice_end != row['period_end']:
        raise ValueError('The invoice does not match the signed billing period.')
    return {'id': payment_id, 'amount': payment['amount'], 'invoice': invoice['id'], 'period_end': row['period_end'],
            'amount_refunded': refunded}


def reconcile(path, provider, row, now):
    if provider.account_id and provider.account_id != row['account_id']:
        raise ValueError('The queued event is for a different Razorpay merchant account.')
    event = (row['id'], row['fingerprint'])
    if row['operation'] == 'refund':
        payment = provider.payment(row['payment_id'])
        if payment.get('id') != row['payment_id']:
            raise ValueError('Razorpay returned a different payment.')
        apply_refund(path, row['linked_reference'], payment, event, now, mode=provider.mode)
        return
    snapshot = provider.read(row['provider_id'])
    if snapshot.get('id') != row['provider_id']:
        raise ValueError('Razorpay returned a different subscription.')
    payment = verify_payment(provider, row) if row['operation'] == 'charge' else None
    update_remote(path, row['reference'], snapshot, event=event, payment=payment, mode=provider.mode)


def process_one(path, provider, now):
    with closing(admin.connect(path)) as db:
        require_merchant(db, provider)
        row = db.execute("""SELECT w.*,s.id AS linked_reference,s.provider_id AS linked_provider
                           FROM client_webhook_inbox w
                           LEFT JOIN client_payments p ON w.operation='refund' AND p.id=w.payment_id
                              AND p.provider_invoice IS NOT NULL
                           LEFT JOIN client_subscriptions s ON s.id=p.subscription AND s.mode=?
                              AND (w.reference IS NULL OR w.reference=s.id)
                              AND (w.provider_id IS NULL OR w.provider_id=s.provider_id)
                           WHERE w.state='pending' AND w.next_attempt<=?
                             AND (w.operation<>'refund' OR s.provider_id IS NOT NULL)
                           ORDER BY w.next_attempt,w.received_at,w.id LIMIT 1""", (provider.mode, now)).fetchone()
        if not row:
            return False
        already_applied = db.execute('SELECT 1 FROM client_webhooks WHERE id=? AND fingerprint=?',
                                     (row['id'], row['fingerprint'])).fetchone()
    state, error = 'complete', ''
    attempts = row['attempts'] + 1
    if not already_applied:
        try:
            reconcile(path, provider, row, now)
        except ProviderError as failure:
            state = 'pending' if not failure.rejected and attempts < MAX_ATTEMPTS else 'failed'
            error = str(failure)
        except (ValueError, sqlite3.IntegrityError) as failure:
            state = 'failed'
            error = str(failure) if isinstance(failure, ValueError) else 'Conflicting payment record.'
    with closing(admin.connect(path)) as db, db:
        db.execute("""UPDATE client_webhook_inbox SET state=?,attempts=?,next_attempt=?,last_error=?,
                      reference=COALESCE(reference,?),provider_id=COALESCE(provider_id,?)
                      WHERE id=? AND state='pending' AND attempts=?""",
                   (state, attempts, now + min(600, 5 * 2**attempts), error,
                    row['linked_reference'], row['linked_provider'], row['id'], row['attempts']))
    return True


def serve(path, provider, stopped):
    warned = False
    while not stopped.is_set():
        try:
            worked = process_one(path, provider, int(time.time()))
            warned = False
        except sqlite3.Error:
            if not warned:
                print('Razorpay event processing could not access the workspace. It will retry.', flush=True)
                warned = True
            worked = False
        stopped.wait(.1 if worked else 2)


def recent(path):
    with closing(admin.connect(path)) as db:
        return db.execute("""SELECT id,reference,state,attempts,last_error,received_at FROM client_webhook_inbox
            ORDER BY CASE state WHEN 'failed' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END, received_at DESC LIMIT 50""").fetchall()


def retry(path, event_id):
    with closing(admin.connect(path)) as db, db:
        result = db.execute("""UPDATE client_webhook_inbox SET state='pending',attempts=0,next_attempt=?,last_error=''
                                WHERE id=? AND state='failed'""", (int(time.time()), event_id))
        if result.rowcount != 1:
            raise ValueError('Select a failed webhook to retry.')
