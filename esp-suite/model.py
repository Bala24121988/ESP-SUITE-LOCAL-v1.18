"""Synthetic workspace and adapters for the existing ESP policy operations."""

from contextlib import closing
from hashlib import sha256
from pathlib import Path
import secrets
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent / 'core'))
import admin
import commercial_admin
import compliance
import dispatch
import dispatch_guard


def new_id(prefix):
    """Allocate an opaque identifier that fits the suite's existing slug formats."""
    return f'{prefix}-{secrets.token_hex(12)}'


def tenant_choices(path):
    with closing(admin.connect(path)) as db:
        return db.execute('SELECT id,name FROM v18_tenants ORDER BY name,id').fetchall()


SCHEMA = """
CREATE TABLE v18_tenants (id TEXT PRIMARY KEY, name TEXT NOT NULL, active INTEGER NOT NULL,
                         rpm INTEGER, hourly INTEGER, daily INTEGER, monthly INTEGER, created_at INTEGER);
CREATE TABLE v18_audit (tenant TEXT, action TEXT, result TEXT, ts INTEGER);
CREATE TABLE v18_domains (tenant TEXT REFERENCES v18_tenants, domain TEXT, verification_hash TEXT,
                          verified_at INTEGER, active INTEGER, PRIMARY KEY (tenant, domain), UNIQUE(domain));
CREATE TABLE v18_credentials (id TEXT PRIMARY KEY, tenant TEXT REFERENCES v18_tenants, channel TEXT,
                              keyhash TEXT, active INTEGER, created_at INTEGER, revoked_at INTEGER);
CREATE TABLE v18_usage (tenant TEXT REFERENCES v18_tenants, ts INTEGER, recipients INTEGER, channel TEXT);
CREATE TABLE v18_submissions (id TEXT PRIMARY KEY, tenant TEXT REFERENCES v18_tenants, state TEXT, created_at INTEGER);
CREATE TABLE v18_consent (tenant TEXT REFERENCES v18_tenants, recipient TEXT, status TEXT, source TEXT,
                         updated_at INTEGER, PRIMARY KEY (tenant, recipient));
CREATE TABLE suppressions (tenant TEXT REFERENCES v18_tenants, recipient TEXT, PRIMARY KEY (tenant, recipient));
CREATE TABLE tenant_approvals (tenant TEXT PRIMARY KEY REFERENCES v18_tenants, approved_at INTEGER NOT NULL);
"""

COMMERCIAL_CHALLENGES = """CREATE TABLE suite_commercial_domain_challenges (
    tenant TEXT NOT NULL REFERENCES v18_tenants(id) ON DELETE CASCADE,
    domain TEXT NOT NULL, proof_hash TEXT NOT NULL, expires_at INTEGER NOT NULL,
    PRIMARY KEY (tenant, domain)
)"""


def initialize(directory, *, filename='super-admin-demo.sqlite', seed=True):
    path = Path(directory) / filename
    with closing(admin.connect(path)) as db:
        db.executescript(SCHEMA)
        dispatch.initialize(db)
        compliance.initialize(db)
        if seed:
            seed_preview(db, path)
    commercial_admin.migrate(path)
    return path


def seed_preview(db, path):
    fixtures = (
        ('northstar', 'Northstar Labs', True, True, 1240),
        ('papertrail', 'Papertrail Studio', True, True, 682),
        ('copperline', 'Copperline Works', False, True, 156),
        ('fieldnotes', 'Field Notes Co.', False, False, 0),
    )
    for tenant, name, active, verified, total in fixtures:
        admin.create_tenant(db, tenant, name, 60, 1000, 5000, 100000)
        stamp = int(time.time())
        with db:
            db.execute('INSERT INTO v18_domains VALUES(?,?,?,?,?)',
                       (tenant, tenant + '.example.test', None, stamp if verified else None, int(verified)))
            if total:
                db.execute("INSERT INTO v18_usage VALUES(?,?,?,'api')", (tenant, stamp - 3601, total))
        if active:
            approve_tenant(path, tenant)
            commercial_admin.run(path, 'tenant-activate', {'tenant': tenant})
    with db:
        for index, state in enumerate(('accepted', 'accepted', 'accepted', 'held', 'held', 'unknown'), 1):
            delivery_state = {'accepted': 'delivered', 'held': 'reserved', 'unknown': 'unknown'}[state]
            tenant = 'northstar' if index < 4 else 'papertrail'
            submission = f'{index:032x}'
            db.execute('INSERT INTO v18_submissions VALUES(?,?,?,?)', (submission, tenant, delivery_state, stamp))
            db.execute('INSERT INTO v18_dispatch(submission,state,created_at,updated_at) VALUES(?,?,?,?)',
                       (submission, state, stamp, stamp))


# Held longer than this on the live service means a delivery worker is not releasing messages.
STALLED_SECONDS = 15 * 60


def overview(path, search=''):
    with closing(admin.connect(path)) as db:
        metrics = db.execute('''SELECT COUNT(*) AS tenants, COALESCE(SUM(active), 0) AS active,
                    (SELECT COUNT(*) FROM v18_submissions WHERE state='delivered') AS delivered,
                    (SELECT COUNT(*) FROM v18_dispatch WHERE state='held') AS held,
                    (SELECT COUNT(*) FROM v18_dispatch WHERE state='held' AND created_at<?) AS stalled,
                    (SELECT MIN(created_at) FROM v18_dispatch WHERE state='held') AS oldest_held
                    FROM v18_tenants''', (int(time.time()) - STALLED_SECONDS,)).fetchone()
        tenants = db.execute('''SELECT t.id,t.name,t.active,
             (SELECT domain FROM v18_domains WHERE tenant=t.id ORDER BY domain LIMIT 1) AS domain,
             EXISTS(SELECT 1 FROM v18_domains WHERE tenant=t.id AND verified_at IS NOT NULL AND active=1) AS verified,
             COALESCE((SELECT SUM(recipients) FROM v18_usage WHERE tenant=t.id AND ts>?),0) AS used, t.daily
             FROM v18_tenants t WHERE instr(lower(t.name),lower(?)) OR instr(t.id,lower(?))
             OR EXISTS(SELECT 1 FROM v18_domains WHERE tenant=t.id AND instr(lower(domain),lower(?)))
             ORDER BY t.name,t.id LIMIT 100''', (int(time.time()) - 86400, search, search, search)).fetchall()
        activity = db.execute('''SELECT a.tenant,a.action,a.result,a.ts,t.name FROM v18_audit a
                                 JOIN v18_tenants t ON t.id=a.tenant ORDER BY a.rowid DESC LIMIT 30''').fetchall()
        return metrics, tenants, activity, dispatch_guard.inspect_queue(db)


def tenant_details(path, tenant, *, commercial=False):
    with closing(admin.connect(path)) as db:
        row = db.execute('''SELECT t.*, EXISTS(SELECT 1 FROM tenant_approvals WHERE tenant=t.id) AS approved
                            FROM v18_tenants t WHERE id=?''', (tenant,)).fetchone()
        if row is None:
            raise ValueError('Tenant unavailable')
        if commercial:
            now = int(time.time())
            domains = db.execute('''SELECT domain, verified_at, active FROM v18_domains WHERE tenant=?
                AND NOT EXISTS (SELECT 1 FROM suite_commercial_domain_challenges AS c
                    WHERE c.tenant=v18_domains.tenant AND c.domain=v18_domains.domain AND c.expires_at>?)
                UNION ALL SELECT domain, NULL, 0 FROM suite_commercial_domain_challenges
                WHERE tenant=? AND expires_at>? ORDER BY domain''', (tenant, now, tenant, now)).fetchall()
        else:
            domains = db.execute('SELECT domain, verified_at, active FROM v18_domains WHERE tenant=? ORDER BY domain',
                                 (tenant,)).fetchall()
        credentials = db.execute('''SELECT id,channel,active,revoked_at FROM v18_credentials
                                    WHERE tenant=? AND keyhash IS NOT NULL ORDER BY created_at,id''', (tenant,)).fetchall()
        return row, domains, compliance.usage(db, tenant), credentials


def create_tenant(path, tenant, name, limits):
    with closing(admin.connect(path)) as db:
        admin.create_tenant(db, tenant, name, *limits)


def change_tenant(path, tenant, operation):
    if operation == 'approve':
        approve_tenant(path, tenant)
    elif operation == 'activate':
        with closing(admin.connect(path)) as db:
            if not db.execute('SELECT 1 FROM tenant_approvals WHERE tenant=?', (tenant,)).fetchone():
                raise ValueError('Approve the tenant before activating it.')
        commercial_admin.run(path, 'tenant-activate', {'tenant': tenant})
    elif operation == 'suspend':
        with closing(admin.connect(path)) as db:
            admin.suspend(db, tenant)
    else:
        raise ValueError('Unknown tenant operation')


def approve_tenant(path, tenant):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM v18_domains WHERE tenant=? AND active=1 AND verified_at IS NOT NULL',
                          (tenant,)).fetchone():
            raise ValueError('A verified sending domain is required for approval.')
        new = db.execute('INSERT OR IGNORE INTO tenant_approvals VALUES(?,?)', (tenant, int(time.time())))
        if new.rowcount:
            admin.audit(db, tenant, 'tenant_approve', 'success')


def update_limits(path, tenant, limits):
    rpm, hourly, daily, monthly = limits
    if not 0 < rpm <= hourly <= daily <= monthly <= 10000000:
        raise ValueError('Limits must increase from minute to month and stay within 10,000,000.')
    with closing(admin.connect(path)) as db, db:
        db.execute('UPDATE v18_tenants SET rpm=?,hourly=?,daily=?,monthly=? WHERE id=?', (*limits, tenant))
        admin.audit(db, tenant, 'tenant_limits', 'updated')


def manage_domain(path, tenant, operation, domain, proof='', *, commercial=False):
    name = commercial_admin.domain(domain)
    if not commercial and not name.endswith('.test'):
        raise ValueError('Use a synthetic domain ending in .test.')
    if operation == 'domain-delete':
        with commercial_admin.tx(path) as db:
            # Commercial challenges can exist before the domain is registered.
            pending = 0
            if commercial:
                pending = db.execute('DELETE FROM suite_commercial_domain_challenges WHERE tenant=? AND domain=?',
                                     (tenant, name)).rowcount
            removed = db.execute('DELETE FROM v18_domains WHERE tenant=? AND domain=? RETURNING active, verified_at',
                                 (tenant, name)).fetchone()
            if not pending and removed is None:
                raise ValueError('Domain unavailable.')
            if removed and removed['active'] and removed['verified_at'] is not None:
                if db.execute('''SELECT 1 FROM v18_tenants WHERE id=? AND active=1 AND NOT EXISTS
                                 (SELECT 1 FROM v18_domains WHERE tenant=? AND active=1 AND verified_at IS NOT NULL)''',
                              (tenant, tenant)).fetchone():
                    raise ValueError('Verify another domain or suspend the workspace before deleting its last verified domain.')
            admin.audit(db, tenant, operation, 'success')
        return {'deleted': True, 'domain': name}
    with closing(admin.connect(path)) as db:
        existing = db.execute('SELECT active, verified_at FROM v18_domains WHERE tenant=? AND domain=?',
                              (tenant, name)).fetchone()
        if operation == 'domain-challenge' and existing and existing['active'] and existing['verified_at']:
            raise ValueError('This domain is already verified.')
        if operation == 'domain-disable' and existing and existing['active']:
            last_active = db.execute('''SELECT active AND (SELECT COUNT(*) FROM v18_domains
                                            WHERE tenant=? AND active=1 AND verified_at IS NOT NULL)=1
                                            FROM v18_tenants WHERE id=?''', (tenant, tenant)).fetchone()[0]
            if last_active:
                raise ValueError('Suspend the tenant before disabling its last verified domain.')

    if commercial:
        if operation in ('domain-challenge', 'domain-verify'):
            return commercial_domain(path, tenant, operation, name, proof)
        return commercial_admin.run(path, operation, {'tenant': tenant, 'domain': name})

    expected_owner = '_esp-verification.' + name

    def demo_dns(owner):
        return [proof] if owner == expected_owner and proof else []

    return commercial_admin.run(path, operation, {'tenant': tenant, 'domain': name, 'proof': proof},
                                resolver=demo_dns)


def commercial_domain(path, tenant, operation, name, proof):
    owner = '_esp-verification.' + name
    if operation == 'domain-challenge':
        proof = 'esp-verification=' + secrets.token_urlsafe(32)
        with commercial_admin.tx(path) as db:
            now = int(time.time())
            expires = now + commercial_admin.DOMAIN_CHALLENGE_TTL
            if db.execute('SELECT 1 FROM v18_domains WHERE tenant=? AND domain=? AND active=1',
                          (tenant, name)).fetchone():
                raise ValueError('This domain is already verified.')
            db.execute('DELETE FROM suite_commercial_domain_challenges WHERE expires_at<=?', (now,))
            db.execute('''INSERT INTO suite_commercial_domain_challenges VALUES (?,?,?,?)
                ON CONFLICT(tenant,domain) DO UPDATE SET proof_hash=excluded.proof_hash, expires_at=excluded.expires_at''',
                       (tenant, name, commercial_admin.digest(proof), expires))
            admin.audit(db, tenant, operation, 'success')
        return {'name': owner, 'type': 'TXT', 'value': proof, 'active': False, 'expires_at': expires}

    fingerprint = commercial_admin.digest(proof)
    current = '''SELECT 1 FROM suite_commercial_domain_challenges
                 WHERE tenant=? AND domain=? AND proof_hash=? AND expires_at>?'''
    with closing(admin.connect(path)) as db:
        if not db.execute(current, (tenant, name, fingerprint, int(time.time()))).fetchone():
            raise ValueError('Challenge mismatch, expired or used.')
    try:
        values = commercial_admin.dns_txt(owner)
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError('DNS lookup is temporarily unavailable.') from error
    if proof not in values:
        raise ValueError('DNS TXT proof not found.')
    with commercial_admin.tx(path) as db:
        now = int(time.time())
        if not db.execute(current, (tenant, name, fingerprint, now)).fetchone():
            raise ValueError('Challenge mismatch, expired or used.')
        updated = db.execute('''INSERT INTO v18_domains VALUES (?,?,?,?,1)
            ON CONFLICT(domain) DO UPDATE SET verification_hash=excluded.verification_hash,
            verified_at=excluded.verified_at, active=1 WHERE v18_domains.tenant=excluded.tenant''',
                             (tenant, name, fingerprint, now))
        if updated.rowcount != 1:
            raise ValueError('This domain already belongs to another workspace.')
        db.execute('DELETE FROM suite_commercial_domain_challenges WHERE tenant=? AND domain=?', (tenant, name))
        admin.audit(db, tenant, operation, 'success')
        from suite_pilot import enable_eligible_signup
        enable_eligible_signup(db, tenant, now)
    return {'verified': True, 'domain': name}


def manage_credential(path, tenant, operation, *, channel='', credential=''):
    if operation == 'credential-issue':
        with closing(admin.connect(path)) as db:
            return admin.issue_key(db, tenant, channel)
    return commercial_admin.run(path, operation, {'tenant': tenant, 'credential': credential})


QUEUE_STATES = ('held', 'ready', 'processing', 'accepted', 'unknown', 'failed', 'cancelled')


def delivery_queue(path, state=''):
    with closing(admin.connect(path)) as db:
        return db.execute('''SELECT d.submission,d.state,d.attempts,d.updated_at,s.state AS delivery,t.name,t.id AS tenant
                             FROM v18_dispatch d JOIN v18_submissions s ON s.id=d.submission
                             JOIN v18_tenants t ON t.id=s.tenant WHERE (?='' OR d.state=?)
                             ORDER BY d.updated_at DESC,d.submission DESC LIMIT 100''', (state, state)).fetchall()


def cancel_held(path, submission):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        owner = db.execute('SELECT tenant FROM v18_submissions WHERE id=?', (submission,)).fetchone()
        if owner is None:
            raise ValueError('Submission unavailable')
        change = db.execute("""UPDATE v18_dispatch SET state='cancelled',updated_at=?,next_attempt=NULL
                               WHERE submission=? AND state='held' AND attempts=0""", (int(time.time()), submission))
        if change.rowcount != 1:
            raise ValueError('Only held, unattempted jobs can be cancelled.')
        db.execute("UPDATE v18_submissions SET state='cancelled' WHERE id=?", (submission,))
        admin.audit(db, owner['tenant'], 'queue_cancel', 'cancelled')


def abuse_overview(path):
    with closing(admin.connect(path)) as db:
        tenants = db.execute('SELECT id,name FROM v18_tenants ORDER BY name').fetchall()
        entries = db.execute('''SELECT s.recipient,t.name,t.id AS tenant,MAX(c.ts) AS ts
                                FROM suppressions s JOIN v18_tenants t ON t.id=s.tenant
                                LEFT JOIN v18_complaints c ON c.tenant=s.tenant AND c.recipient=s.recipient
                                GROUP BY s.tenant,s.recipient ORDER BY ts DESC,t.name,s.recipient LIMIT 100''').fetchall()
        return tenants, entries


def suppress_recipient(path, tenant, address, *, commercial=False):
    with closing(admin.connect(path)) as db:
        if not db.execute('SELECT 1 FROM v18_tenants WHERE id=?', (tenant,)).fetchone():
            raise ValueError('Unknown tenant')
        try:
            recipient = compliance.admission.mailbox(address)
        except compliance.admission.Rejected as error:
            raise ValueError(str(error)) from None
        if not commercial and not recipient.rsplit('@', 1)[1].endswith('.test'):
            raise ValueError('Use a synthetic recipient at a .test domain.')
        # One event per suppression period: a repeat while suppressed is a duplicate, but suppressing again after a
        # reviewed re-subscribe lifted it must record a new event. The first period keeps the original event ID.
        manual = db.execute("""SELECT COUNT(*) FROM v18_complaints WHERE tenant=? AND recipient=?
                                AND reason='manual_suppression'""", (tenant, recipient)).fetchone()[0]
        active = db.execute('SELECT 1 FROM suppressions WHERE tenant=? AND recipient=?', (tenant, recipient)).fetchone()
        generation = manual - 1 if active and manual else manual
        seed = f'demo-manual-suppression\n{tenant}\n{recipient}' + (f'\n{generation}' if generation else '')
        event_id = sha256(seed.encode()).hexdigest()
        compliance.complaint(db, tenant, event_id, recipient, 'manual_suppression')
