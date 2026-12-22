"""Subscription catalog, subscriber entitlements and payment reconciliation."""

from calendar import monthrange
from contextlib import closing
from datetime import datetime, timezone
import re
import secrets
import time

import identity
import suite_plan_publish
from model import admin, new_id
from suite_razorpay import SUBSCRIPTION_ID, ProviderError, checkout_url


SCHEMA = (
    """CREATE TABLE client_plans (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
        monthly INTEGER NOT NULL CHECK (monthly>=0), annual INTEGER NOT NULL CHECK (annual>=0),
        recipients INTEGER NOT NULL CHECK (recipients>0), listed INTEGER NOT NULL CHECK (listed IN (0,1))
    )""",
    """CREATE TABLE client_subscriptions (
        id TEXT PRIMARY KEY, tenant TEXT NOT NULL REFERENCES v18_tenants(id),
        plan TEXT NOT NULL REFERENCES client_plans(id), name TEXT NOT NULL, cadence TEXT NOT NULL,
        amount INTEGER NOT NULL CHECK(amount>0), recipients INTEGER NOT NULL CHECK(recipients>0),
        mode TEXT NOT NULL CHECK(mode IN ('simulation','razorpay-test')),
        state TEXT NOT NULL CHECK(state IN ('starting','pending','active','past_due','paused','ended','failed')),
        provider_plan TEXT, provider_id TEXT UNIQUE, checkout_url TEXT,
        created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, period_end INTEGER,
        cancel_at_end INTEGER NOT NULL DEFAULT 0 CHECK(cancel_at_end IN (0,1))
    )""",
    """CREATE UNIQUE INDEX client_subscription_current ON client_subscriptions(tenant)
        WHERE state NOT IN ('ended','failed')""",
    """CREATE TABLE client_payments (
        id TEXT PRIMARY KEY, subscription TEXT NOT NULL REFERENCES client_subscriptions(id),
        amount INTEGER NOT NULL CHECK(amount>0), recorded_at INTEGER NOT NULL
    )""",
    """CREATE TABLE client_webhooks (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, recorded_at INTEGER NOT NULL)""",
)
DEFAULTS = (
    ('free', 'Free', 'Try the email editor and held campaigns.', 0, 0, 2500, 1),
    ('starter', 'Starter', 'For a small mailing list and a regular newsletter.', 1000, 999000, 10000, 1),
    ('growth', 'Growth', 'More room for segments, campaigns and automations.', 249900, 2499000, 50000, 1),
    ('business', 'Business', 'Higher recipient capacity for larger teams.', 499900, 4999000, 150000, 1),
)
CADENCES = {'monthly', 'annual'}


def migrate_catalog(db):
    # Preserve IDs, saved checkout mappings, custom prices and subscriber snapshots.
    for ident, old, new in (('starter','Starter','Standard'), ('growth','Growth','Professional'),
                            ('business','Business','Agency')):
        db.execute('UPDATE client_plans SET name=? WHERE id=? AND name=?',(new,ident,old))
    db.execute("UPDATE client_plans SET description='Email campaigns within your free allowance.' WHERE id='free' AND description=?",
               ('Try the email editor and held campaigns.',))
    db.execute("INSERT OR IGNORE INTO client_plans VALUES ('enterprise','Enterprise','Enterprise campaign sending.',10000,50000,1000,1)")


def migrate_v17(db):
    """Rebuild the billing table with a distinct live mode, preserving legacy ledger links."""
    db.execute(SCHEMA[1].replace('TABLE client_subscriptions', 'TABLE client_subscriptions_v17')
               .replace("'simulation','razorpay-test'", "'simulation','razorpay-test','razorpay-live'"))
    db.execute('INSERT INTO client_subscriptions_v17 SELECT * FROM client_subscriptions')
    db.execute('DROP TABLE client_subscriptions')
    db.execute('ALTER TABLE client_subscriptions_v17 RENAME TO client_subscriptions')
    db.execute(SCHEMA[2])
    db.execute("UPDATE client_plans SET monthly=1000 WHERE id='starter' AND monthly=99900")
    db.execute("""CREATE TABLE client_live_merchant (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), account TEXT NOT NULL)""")


def require_merchant(db, provider):
    pin = db.execute('SELECT account FROM client_live_merchant').fetchone()
    live = provider and provider.mode == 'razorpay-live'
    if (pin or live) and not (pin and live and pin[0] == provider.account_id):
        raise ValueError('This workspace requires its pinned live merchant.')


def check_live_workspace(db, provider):
    """Bind live mode once; future starts must supply the same live merchant."""
    if provider and provider.mode == 'razorpay-live' and not db.execute('SELECT 1 FROM client_live_merchant').fetchone():
        occupied = db.execute("""SELECT EXISTS(SELECT 1 FROM client_subscriptions)
            OR EXISTS(SELECT 1 FROM client_payments) OR EXISTS(SELECT 1 FROM client_webhooks)
            OR EXISTS(SELECT 1 FROM client_webhook_inbox)""").fetchone()[0]
        if occupied:
            raise ValueError('Live billing requires a workspace without prior billing transactions.')
        db.execute('INSERT INTO client_live_merchant VALUES (1,?)', (provider.account_id,))
    require_merchant(db, provider)

CHECKOUT_SECONDS = 1800
REFERENCE = re.compile(r'[a-f0-9]{32}')
PROVIDER_STATES = {'created': 'pending', 'authenticated': 'pending', 'active': 'active', 'pending': 'past_due',
                   'halted': 'past_due', 'paused': 'paused', 'cancelled': 'ended', 'completed': 'ended',
                   'expired': 'ended'}
TERMINAL = {'ended', 'failed'}
SUBSCRIPTION_EVENTS = {'subscription.authenticated', 'subscription.activated', 'subscription.charged',
                       'subscription.completed', 'subscription.updated', 'subscription.pending',
                       'subscription.halted', 'subscription.cancelled', 'subscription.paused', 'subscription.resumed'}


def catalog(path, *, public=True):
    with closing(admin.connect(path)) as db:
        return db.execute('SELECT * FROM client_plans WHERE (?=0 OR listed=1) ORDER BY monthly,id', (public,)).fetchall()


def save_plan(path, actor, form):
    ident, name, description = (form.get(key, '').strip() for key in ('id', 'name', 'description'))
    ident = ident or new_id('plan')
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{2,32}', ident) or not 1 <= len(name) <= 50 or not 1 <= len(description) <= 150:
        raise ValueError('Enter a plan ID, a short name and a description.')
    amounts = []
    for field in ('monthly', 'annual'):
        raw = form.get(field, '').strip()
        if not re.fullmatch(r'[0-9]{1,7}(?:\.[0-9]{1,2})?', raw):
            raise ValueError('Enter the monthly and annual prices in rupees.')
        whole, _, fraction = raw.partition('.')
        amounts.append(int(whole) * 100 + int(fraction.ljust(2, '0')))
    count = form.get('recipients', '')
    if not re.fullmatch(r'[0-9]{1,7}', count) or not 1 <= int(count) <= 1000000:
        raise ValueError('Set a recipient allowance between 1 and 1,000,000.')
    listed = form.get('listed') == 'yes'
    if ident == 'free':
        if amounts != [0, 0] or not listed:
            raise ValueError('Keep the free plan listed at ₹0.')
    elif min(amounts) < 100:
        raise ValueError('Paid prices must be at least ₹1.')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        prior = db.execute('SELECT recipients FROM client_plans WHERE id=?',(ident,)).fetchone()
        db.execute('''INSERT INTO client_plans VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
            name=excluded.name,description=excluded.description,monthly=excluded.monthly,
            annual=excluded.annual,recipients=excluded.recipients,listed=excluded.listed''',
            (ident, name, description, *amounts, int(count), listed))
        if ident == 'free' and prior and prior['recipients'] != int(count):
            old = prior['recipients']
            tenants = db.execute("""SELECT p.tenant FROM suite_pilot_requests p JOIN v18_tenants t ON t.id=p.tenant
                WHERE p.state='approved' AND p.source='signup' AND (t.rpm,t.hourly,t.daily,t.monthly)=(?,?,?,?)""",
                (min(old,60),min(old,1000),min(old,25000),old)).fetchall()
            now = int(time.time())
            for row in tenants:
                if not paid_plan(db, row['tenant'], now):
                    set_delivery_limits(db, row['tenant'], int(count))
        identity.audit(db, actor, ident, 'client-plan-saved')


def active_tenant(db, tenant):
    return db.execute('''SELECT p.source FROM suite_pilot_requests p JOIN v18_tenants t ON t.id=p.tenant
                         WHERE t.id=? AND t.active=1 AND p.state='approved' ''', (tenant,)).fetchone()


def checkout_allowed(db, tenant):
    return db.execute('''SELECT 1 FROM suite_pilot_requests p JOIN v18_tenants t ON t.id=p.tenant
                         WHERE t.id=? AND ((t.active=1 AND p.state='approved') OR
                         (t.active=0 AND p.source='signup' AND p.state IN ('registered','pending')))''',
                      (tenant,)).fetchone()


def paid_plan(db, tenant, now, *, require_provider=False):
    return db.execute('''SELECT s.plan,s.name,s.recipients,s.period_end,s.cancel_at_end,s.mode,s.cadence
                         FROM client_subscriptions s WHERE s.tenant=? AND s.state='active' AND s.period_end>?
                         AND (?=0 OR s.mode IN ('razorpay-test','razorpay-live'))
                         AND ((s.mode='razorpay-live')=EXISTS(SELECT 1 FROM client_live_merchant))
                         AND EXISTS (SELECT 1 FROM client_payments p
                             WHERE p.subscription=s.id AND p.amount=s.amount AND p.amount_refunded=0
                             AND (s.mode='simulation' OR (p.period_end=s.period_end AND p.provider_invoice IS NOT NULL))
                             AND NOT EXISTS (SELECT 1 FROM client_webhook_inbox w WHERE w.payment_id=p.id
                                             AND w.operation='refund' AND w.state<>'complete'
                                             AND (w.reference IS NULL OR w.reference=s.id)))
                         LIMIT 1''', (tenant, now, require_provider)).fetchone()


def effective(db, tenant, now):
    return paid_plan(db, tenant, now) or db.execute(
        """SELECT name,recipients,NULL AS period_end,0 AS cancel_at_end,'free' AS mode,NULL AS cadence
           FROM client_plans WHERE id='free'""").fetchone()


def enforce(db, tenant, now):
    registration = active_tenant(db, tenant)
    if db.execute('SELECT 1 FROM client_live_merchant').fetchone():
        if not registration:
            raise ValueError('An approved workspace is required.')
    if not registration:
        return
    plan = effective(db, tenant, now)
    allowance = plan['recipients']
    used = db.execute('SELECT COALESCE(SUM(recipients),0) FROM v18_usage WHERE tenant=? AND ts>?',
                      (tenant, now - 2592000)).fetchone()[0]
    if used >= allowance:
        raise ValueError('This workspace has reached its plan allowance for the last 30 days.')


def reservation_within_plan(db, tenant, ident, now):
    # Admission already counted this recipient. At handoff, include its reservation
    # and all earlier usage so exactly the first N remain eligible after a downgrade.
    row = db.execute('SELECT created_at FROM v18_submissions WHERE tenant=? AND id=?',(tenant,ident)).fetchone()
    if not row or row[0] <= now - 2592000:
        return False
    plan = effective(db, tenant, now)
    if plan['mode'] not in ('free','razorpay-live'):
        return False
    used = db.execute("""SELECT COALESCE(SUM(recipients),0) FROM v18_usage
                       WHERE tenant=? AND ts>? AND ts<?""",(tenant,now-2592000,row[0])).fetchone()[0]
    same_second = db.execute("""SELECT count(*) FROM v18_submissions
                            WHERE tenant=? AND created_at=? AND id<=?""",(tenant,row[0],ident)).fetchone()[0]
    return used + same_second <= plan['recipients']


def set_delivery_limits(db, tenant, recipients):
    db.execute('UPDATE v18_tenants SET rpm=?,hourly=?,daily=?,monthly=? WHERE id=?',
               (min(recipients, 60), min(recipients, 1000), min(recipients, 25000), recipients, tenant))


def expire_local(db, tenant, now):
    db.execute("""UPDATE client_subscriptions SET state='ended'
        WHERE tenant=? AND mode='simulation' AND (
             (state='pending' AND expires_at<=?) OR (state='active' AND period_end<=?)
        )""", (tenant, now, now))
    plan = effective(db, tenant, now)
    set_delivery_limits(db, tenant, plan['recipients'])


def current(db, tenant):
    return db.execute("""SELECT * FROM client_subscriptions WHERE tenant=? AND state NOT IN ('ended','failed')""",
                      (tenant,)).fetchone()


def workspace(path, tenant):
    now = int(time.time())
    with closing(admin.connect(path)) as db:
        pending = current(db, tenant)
        if pending and pending['mode'] == 'simulation' and (
            pending['state'] == 'pending' and pending['expires_at'] <= now
            or pending['state'] == 'active' and pending['period_end'] <= now
        ):
            with db:
                db.execute('BEGIN IMMEDIATE')
                expire_local(db, tenant, now)
            pending = current(db, tenant)
        payments = db.execute('''SELECT p.*,s.name,s.cadence,s.mode FROM client_payments p
            JOIN client_subscriptions s ON s.id=p.subscription WHERE s.tenant=? ORDER BY p.recorded_at DESC LIMIT 100''',
            (tenant,)).fetchall()
        used = db.execute('SELECT COALESCE(SUM(recipients),0) FROM v18_usage WHERE tenant=? AND ts>?',
                          (tenant, now - 2592000)).fetchone()[0]
        return effective(db, tenant, now), pending, payments, used


def receipt(path, tenant, payment_id):
    with closing(admin.connect(path)) as db:
        return db.execute('''SELECT p.*,s.name,s.cadence,s.mode,t.name AS organization FROM client_payments p
            JOIN client_subscriptions s ON s.id=p.subscription JOIN v18_tenants t ON t.id=s.tenant
            WHERE s.tenant=? AND p.id=?''', (tenant, payment_id)).fetchone()


def start(path, tenant, plan, cadence, provider):
    if cadence not in CADENCES or plan == 'free':
        raise ValueError('Choose a paid plan and billing interval.')
    mode = provider.mode if provider else 'simulation'
    provider_plan = None
    if provider:
        with closing(admin.connect(path)) as db:
            require_merchant(db, provider)
            row = db.execute('SELECT * FROM client_plans WHERE id=? AND listed=1', (plan,)).fetchone()
        if row is None:
            raise ValueError('That plan is unavailable.')
        binding = suite_plan_publish.mapping(path,provider).get(f'{plan}.{cadence}')
        if not binding:
            raise ValueError('Checkout is unavailable for this plan and billing interval.')
        provider_plan = provider.checked_plan(plan, cadence, row[cadence], ident=binding)
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        require_merchant(db, provider)
        if not checkout_allowed(db, tenant):
            raise ValueError('Checkout is unavailable for this workspace.')
        expire_local(db, tenant, now)
        existing = current(db, tenant)
        if existing:
            if existing['plan'] == plan and existing['cadence'] == cadence:
                return
            raise ValueError('Finish or cancel your current subscription before choosing a different plan.')
        row_locked = db.execute('SELECT * FROM client_plans WHERE id=? AND listed=1', (plan,)).fetchone()
        if row_locked is None or row_locked[cadence] <= 0 or (provider and row_locked[cadence] != row[cadence]):
            raise ValueError('The plan changed. Review the latest catalog and try again.')
        reference = secrets.token_hex(16)
        expiry = now + CHECKOUT_SECONDS
        db.execute('''INSERT INTO client_subscriptions
            (id,tenant,plan,name,cadence,amount,recipients,mode,state,provider_plan,created_at,expires_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
            (reference, tenant, plan, row_locked['name'], cadence, row_locked[cadence], row_locked['recipients'],
             mode, 'starting' if provider else 'pending', provider_plan, now, expiry))
        admin.audit(db, tenant, 'client_checkout_started', mode)
    if provider:
        try:
            result = provider.create(provider_plan, reference, cadence, expiry)
            update_remote(path, reference, result, mode=mode)
        except ProviderError as error:
            if error.rejected:
                with closing(admin.connect(path)) as db, db:
                    db.execute("UPDATE client_subscriptions SET state='failed' WHERE id=? AND state='starting'", (reference,))
                raise
            raise ValueError('Checkout creation is unconfirmed. Ask the operator to reconcile this reference before retrying.') from error


def period_end(now, cadence):
    date = datetime.fromtimestamp(now, timezone.utc)
    offset = 1 if cadence == 'monthly' else 12
    year, month = divmod(date.year * 12 + date.month - 1 + offset, 12)
    day = min(date.day, monthrange(year, month + 1)[1])
    return int(date.replace(year=year, month=month + 1, day=day).timestamp())


def simulate(path, tenant, reference):
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not checkout_allowed(db, tenant):
            raise ValueError('Checkout is unavailable for this workspace.')
        row = db.execute("SELECT * FROM client_subscriptions WHERE id=? AND tenant=? AND mode='simulation'",
                         (reference, tenant)).fetchone()
        if row is None:
            raise ValueError('Test checkout unavailable.')
        if row['state'] == 'active':
            return
        if row['state'] != 'pending' or row['expires_at'] <= now:
            raise ValueError('This pilot checkout is closed. Start a new test checkout.')
        db.execute("UPDATE client_subscriptions SET state='active',period_end=? WHERE id=?",
                   (period_end(now, row['cadence']), reference))
        db.execute('INSERT INTO client_payments (id,subscription,amount,recorded_at) VALUES (?,?,?,?)',
                   ('test-' + reference, reference, row['amount'], now))
        set_delivery_limits(db, tenant, row['recipients'])
        admin.audit(db, tenant, 'client_test_payment', 'confirmed')


def cancel(path, tenant, reference, provider, *, end_simulation=False):
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not checkout_allowed(db, tenant) and not db.execute('''SELECT 1 FROM suite_pilot_requests
                WHERE tenant=? AND source='signup' AND state='declined' ''', (tenant,)).fetchone():
            raise ValueError('Checkout is unavailable for this workspace.')
        row = current(db, tenant)
        if row is None or row['id'] != reference:
            raise ValueError('Subscription unavailable.')
        if end_simulation and row['mode'] != 'simulation':
            raise ValueError('Immediate reset is available only for local simulations.')
        if row['cancel_at_end'] and not end_simulation:
            return
        if row['mode'] == 'simulation':
            if not end_simulation and row['state'] == 'active' and row['period_end'] > now:
                db.execute('UPDATE client_subscriptions SET cancel_at_end=1 WHERE id=?', (reference,))
            else:
                db.execute("UPDATE client_subscriptions SET state='ended' WHERE id=?", (reference,))
                expire_local(db, tenant, now)
            admin.audit(db, tenant, 'client_subscription_cancel', 'simulation')
            return
        if not provider or row['mode'] != provider.mode or not row['provider_id']:
            raise ValueError('Ask the operator to reconcile your checkout.')
    at_end = row['state'] == 'active' and row['period_end'] > now
    remote = provider.cancel(row['provider_id'], at_end=at_end)
    update_remote(path, reference, remote, cancel_at_end=at_end, mode=provider.mode)


def update_remote(path, reference, payload, *, cancel_at_end=False, event=None, payment=None, mode='razorpay-test'):
    ident = payload.get('id', '')
    status = payload.get('status')
    state = PROVIDER_STATES.get(status) if isinstance(status, str) else None
    notes = payload.get('notes')
    end = payload.get('current_end')
    if (not isinstance(ident, str) or not SUBSCRIPTION_ID.fullmatch(ident) or not state
            or payload.get('quantity') != 1 or not isinstance(notes, dict) or notes.get('esp_reference') != reference
            or (state == 'active' and (type(end) is not int or end <= 0))):
        raise ValueError('Razorpay subscription details could not be verified.')
    url = checkout_url(payload.get('short_url'))
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT * FROM client_subscriptions WHERE id=? AND mode=?", (reference, mode)).fetchone()
        if row is None or (row['provider_id'] and row['provider_id'] != ident) or payload.get('plan_id') != row['provider_plan']:
            raise ValueError('Razorpay subscription does not match the local checkout.')
        if state == 'pending' and not (url or row['checkout_url']):
            raise ValueError('The checkout link needs operator reconciliation.')
        if event and not record_event(db, *event, now):
            return
        if payment:
            payment_id, amount = payment['id'], payment['amount']
            if amount != row['amount']:
                raise ValueError('The Razorpay charge does not match the agreed price.')
            db.execute('''INSERT INTO client_payments
                (id,subscription,amount,recorded_at,period_end,provider_invoice,amount_refunded)
                VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET period_end=excluded.period_end,
                provider_invoice=excluded.provider_invoice,amount_refunded=MAX(client_payments.amount_refunded,excluded.amount_refunded)
                WHERE client_payments.subscription=excluded.subscription AND client_payments.amount=excluded.amount
                  AND (client_payments.provider_invoice IS NULL OR
                       (client_payments.provider_invoice=excluded.provider_invoice AND client_payments.period_end=excluded.period_end))''',
                (payment_id, reference, amount, now, payment['period_end'], payment['invoice'], payment['amount_refunded']))
            prior = db.execute('SELECT subscription,amount,period_end,provider_invoice FROM client_payments WHERE id=?',
                               (payment_id,)).fetchone()
            if tuple(prior) != (reference, amount, payment['period_end'], payment['invoice']):
                raise ValueError('This payment has a conflicting subscription reference or period.')
        # A terminal record never gains entitlements from an older callback.
        if row['state'] in TERMINAL:
            return
        if state == 'pending' and row['state'] not in {'starting','pending'}:
            return
        period = end if type(end) is int else row['period_end']
        # Ignore older snapshots from concurrent browser and webhook reads.
        if state != 'ended' and row['period_end'] and period and period < row['period_end']:
            return
        db.execute('''UPDATE client_subscriptions SET provider_id=?,checkout_url=COALESCE(?,checkout_url),
                      state=?,period_end=?,cancel_at_end=? WHERE id=?''',
                   (ident, url or None, state, period, int(cancel_at_end or row['cancel_at_end']), reference))
        expire_local(db, row['tenant'], now)
        admin.audit(db, row['tenant'], 'client_subscription_sync', state)
        if mode == 'razorpay-live' and state == 'active':
            from suite_pilot import enable_eligible_signup
            enable_eligible_signup(db, row['tenant'], now)


def record_event(db, event_id, fingerprint, now):
    prior = db.execute('SELECT fingerprint FROM client_webhooks WHERE id=?', (event_id,)).fetchone()
    if prior:
        if prior['fingerprint'] != fingerprint:
            raise ValueError('This webhook ID has different content.')
        return False
    db.execute('INSERT INTO client_webhooks VALUES (?,?,?)', (event_id, fingerprint, now))
    return True


def apply_refund(path, reference, payment, event, now, *, mode='razorpay-test'):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        record = db.execute('''SELECT p.amount,p.amount_refunded,p.provider_invoice,s.tenant
            FROM client_payments p JOIN client_subscriptions s ON s.id=p.subscription
            WHERE p.id=? AND p.subscription=? AND s.mode=?''', (payment['id'], reference, mode)).fetchone()
        if (record is None or payment.get('currency') != 'INR' or payment.get('amount') != record['amount']
                or record['provider_invoice'] != payment.get('invoice_id')):
            raise ValueError('The refund does not match the recorded payment.')
        refunded = payment.get('amount_refunded')
        if type(refunded) is not int or refunded < 0 or refunded > record['amount']:
            raise ValueError('Invalid Razorpay refund amount.')
        if not refunded:
            raise ProviderError('The refund is not yet reflected in Razorpay.')
        if record_event(db, *event, now):
            db.execute('UPDATE client_payments SET amount_refunded=MAX(amount_refunded,?) WHERE id=?',
                       (refunded, payment['id']))
            expire_local(db, record['tenant'], now)
            admin.audit(db, record['tenant'], 'client_refund_sync', mode)


def sync(path, tenant, reference, provider):
    with closing(admin.connect(path)) as db:
        row = current(db, tenant)
    if not provider or not row or row['mode'] != provider.mode or row['id'] != reference or not row['provider_id']:
        raise ValueError('No linked Razorpay subscription is available to refresh.')
    update_remote(path, reference, provider.read(row['provider_id']), mode=provider.mode)


def recover(path, reference, ident, provider):
    if not provider or not REFERENCE.fullmatch(reference):
        raise ValueError('Enter a valid local checkout reference and configure Razorpay checkout.')
    update_remote(path, reference, provider.read(ident), mode=provider.mode)


def admin_overview(path, *, awaiting_link=False):
    with closing(admin.connect(path)) as db:
        query = '''SELECT s.*,t.name AS organization FROM client_subscriptions s
                   JOIN v18_tenants t ON t.id=s.tenant'''
        order = ' ORDER BY s.created_at DESC,s.id DESC'
        if awaiting_link:
            return db.execute(query + " WHERE s.mode IN ('razorpay-test','razorpay-live') AND s.provider_id IS NULL" + order).fetchall()
        return db.execute(query + order + ' LIMIT 100').fetchall()
