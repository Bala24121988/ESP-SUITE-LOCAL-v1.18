"""Invitation and organization approval for the held pilot suite."""

from contextlib import closing
from datetime import timedelta
from hashlib import sha256
import json
import re
import secrets
import time

import customer
import identity
from model import admin, commercial_admin
import suite_messages
import suite_plans


# Schema 10 table. Kept so new workspaces replay the same upgrade path as existing ones.
SCHEMA_V10 = """CREATE TABLE suite_pilot_requests (
    id TEXT PRIMARY KEY, email TEXT NOT NULL, invite_hash TEXT UNIQUE NOT NULL,
    created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, issued_by TEXT NOT NULL REFERENCES staff(id),
    state TEXT NOT NULL CHECK(state IN ('invited','pending','approved','declined','revoked')),
    tenant TEXT UNIQUE REFERENCES v18_tenants(id), owner TEXT UNIQUE REFERENCES staff(id),
    reviewed_at INTEGER, reviewed_by TEXT REFERENCES staff(id),
    CHECK((state IN ('invited','revoked') AND tenant IS NULL AND owner IS NULL)
       OR (state IN ('pending','approved','declined') AND tenant IS NOT NULL AND owner IS NOT NULL))
)"""
# Schema 16 adds open sign-up. A signed-up organization explores its inactive workspace in the
# 'registered' state, then submits an approval request that moves it to 'pending' for review.
SCHEMA_V16 = """CREATE TABLE suite_pilot_requests_v16 (
    id TEXT PRIMARY KEY, email TEXT NOT NULL, invite_hash TEXT UNIQUE,
    created_at INTEGER NOT NULL, expires_at INTEGER, issued_by TEXT REFERENCES staff(id),
    state TEXT NOT NULL CHECK(state IN ('invited','registered','pending','approved','declined','revoked')),
    tenant TEXT UNIQUE REFERENCES v18_tenants(id), owner TEXT UNIQUE REFERENCES staff(id),
    reviewed_at INTEGER, reviewed_by TEXT REFERENCES staff(id),
    source TEXT NOT NULL DEFAULT 'invite' CHECK(source IN ('invite','signup')),
    requested_at INTEGER, website TEXT, purpose TEXT, volume TEXT, preferred_plan TEXT,
    CHECK((state IN ('invited','revoked') AND tenant IS NULL AND owner IS NULL)
       OR (state IN ('registered','pending','approved','declined') AND tenant IS NOT NULL AND owner IS NOT NULL)),
    CHECK((source='invite' AND invite_hash IS NOT NULL AND expires_at IS NOT NULL AND issued_by IS NOT NULL
           AND state<>'registered')
       OR (source='signup' AND invite_hash IS NULL AND issued_by IS NULL
           AND state IN ('registered','pending','approved','declined'))),
    CHECK(source='invite' OR state IN ('registered','declined') OR requested_at IS NOT NULL)
)"""
V10_COLUMNS = 'id,email,invite_hash,created_at,expires_at,issued_by,state,tenant,owner,reviewed_at,reviewed_by'
VOLUMES = {'under-10k': 'Under 10,000 emails a month', '10k-50k': '10,000 to 50,000 emails a month',
           '50k-150k': '50,000 to 150,000 emails a month', 'over-150k': 'More than 150,000 emails a month'}
WEBSITE = re.compile(r'https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[^\s<>"]*)?')
INVITE_LIFETIME = int(timedelta(days=7).total_seconds())
INVITE = re.compile(r'[A-Za-z0-9_-]{32}')
REFERENCE = re.compile(r'[0-9a-f]{20}')


def migrate_v16(db):
    """Rebuild the registration table with sign-up columns. Existing invitations keep source 'invite'."""
    db.execute(SCHEMA_V16)
    db.execute(f'INSERT INTO suite_pilot_requests_v16 ({V10_COLUMNS}) SELECT {V10_COLUMNS} FROM suite_pilot_requests')
    db.execute('DROP TABLE suite_pilot_requests')
    db.execute('ALTER TABLE suite_pilot_requests_v16 RENAME TO suite_pilot_requests')


def work_email(value):
    value = value.strip()
    if len(value) > 254:
        raise ValueError('Enter a valid work email address.')
    try:
        return commercial_admin.recipient(value)
    except (ValueError, customer.admission.Rejected) as error:
        raise ValueError('Enter a valid work email address.') from error


def display_name(value, label, limit):
    value = value.strip()
    if not 1 <= len(value) <= limit or not value.isprintable():
        raise ValueError(f'Enter a {label} of up to {limit} characters.')
    return value


def issue(path, actor, email, *, preapprove=False, purpose=''):
    email = work_email(email)
    purpose = purpose.strip()
    if preapprove and (not 10 <= len(purpose) <= 1000 or not purpose.isprintable()):
        raise ValueError('Describe the reviewed sending purpose in 10 to 1,000 characters.')
    ident, invite = secrets.token_hex(10), secrets.token_urlsafe(24)
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute("""INSERT INTO suite_pilot_requests
            (id,email,invite_hash,created_at,expires_at,issued_by,state) VALUES (?,?,?,?,?,?,'invited')""",
            (ident, email, identity.digest(invite), now, now + INVITE_LIFETIME, actor))
        if preapprove:
            db.execute('UPDATE suite_pilot_requests SET reviewed_by=?,reviewed_at=?,purpose=? WHERE id=?',
                       (actor, now, purpose, ident))
        identity.audit(db, actor, ident, 'onboarding-preauthorized' if preapprove else 'pilot-invite-issued')
    return invite


def register(path, fields, *, password_auth=False, commercial=False):
    email = work_email(fields.get('email', ''))
    invite = fields.get('invite', '').strip()
    invitation_error = 'Use the invitation provided for this work email.'
    if not INVITE.fullmatch(invite):
        raise ValueError(invitation_error)
    organization = display_name(fields.get('name', ''), 'organization name', 120)
    owner_name = display_name(fields.get('owner', ''), 'display name', 80)
    if not commercial and fields.get('pilot_held') != 'yes':
        raise ValueError('Confirm that you will use sample data in the held pilot.')
    credential = None
    if password_auth:
        if fields.get('password') != fields.get('confirm'):
            raise ValueError('The passwords did not match.')
        credential = identity.password_config(email, fields.get('password', ''))
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("""SELECT id,reviewed_by FROM suite_pilot_requests
            WHERE invite_hash=? AND email=? AND state='invited' AND expires_at>?""",
            (identity.digest(invite), email, now)).fetchone()
        if row is None:
            raise ValueError(invitation_error)
        ident = row['id']
        tenant, owner = ('org-' if commercial else 'pilot-') + ident, 'owner-' + ident
        admin.create_tenant(db, tenant, organization, 10, 100, 250, 2500, in_transaction=True)
        code = identity.create_account(db, owner, owner_name, 'admin', surface='customer', credential=credential)
        db.execute('INSERT INTO customer_members VALUES (?,?)', (owner, tenant))
        db.execute("UPDATE suite_pilot_requests SET state='pending',tenant=?,owner=? WHERE id=?",
                   (tenant, owner, ident))
        admin.audit(db, tenant, 'workspace_requested', 'pilot_pending')
        if not commercial and db.execute("SELECT 1 FROM staff WHERE id=? AND active=1 AND surface='platform' AND role='admin'",
                                        (row['reviewed_by'],)).fetchone():
            initialize_sample_workspace(db, tenant, now)
            activate_registration(db, tenant, ident, row['reviewed_by'], now)
    return code


def status(path, tenant):
    with closing(admin.connect(path)) as db:
        return db.execute("""SELECT state,source,requested_at,website,purpose,volume,preferred_plan
                             FROM suite_pilot_requests WHERE tenant=?""", (tenant,)).fetchone()


def exploring(row):
    """A signed-up organization may use its inactive workspace until it is approved or declined."""
    return bool(row) and row['source'] == 'signup' and row['state'] in ('registered', 'pending')


def signup(path, fields, *, commercial=False, mailbox_verified=False, onboarding=None, google_subject=None):
    """Create a personal or organization workspace and its owner login without an invitation."""
    email = work_email(fields.get('email', ''))
    owner_name = display_name(fields.get('owner', ''), 'display name', 80)
    workspace_name = display_name(fields.get('name', '').strip() or owner_name, 'workspace name', 120)
    if not commercial and fields.get('pilot_held') != 'yes':
        raise ValueError('Confirm that you will use sample data in the held pilot.')
    if fields.get('password') != fields.get('confirm'):
        raise ValueError('The passwords did not match.')
    credential = identity.password_config(email, fields.get('password', ''))
    ident, now = secrets.token_hex(10), int(time.time())
    tenant, owner = ('org-' if commercial else 'pilot-') + ident, 'owner-' + ident
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute("SELECT 1 FROM staff_passwords WHERE surface='customer' AND email=?", (credential[0],)).fetchone():
            raise ValueError('An account already uses this email. Sign in, or use a different email address.')
        admin.create_tenant(db, tenant, workspace_name, 10, 100, 250, 2500, in_transaction=True)
        identity.create_account(db, owner, owner_name, 'admin', surface='customer', credential=credential)
        db.execute('INSERT INTO customer_members VALUES (?,?)', (owner, tenant))
        db.execute("""INSERT INTO suite_pilot_requests (id,email,created_at,state,tenant,owner,source)
                      VALUES (?,?,?,'registered',?,?,'signup')""", (ident, email, now, tenant, owner))
        if not commercial:
            initialize_sample_workspace(db, tenant, now)
        if onboarding is not None:
            selected = fields.get('plan_interest', 'free')
            if not db.execute('SELECT 1 FROM client_plans WHERE listed=1 AND id=?',(selected,)).fetchone():
                raise ValueError('The selected plan is no longer available. Choose another plan.')
            db.execute('UPDATE suite_pilot_requests SET preferred_plan=? WHERE id=?',(selected, ident))
            website, phone, version, *answers = onboarding
            db.execute('INSERT INTO workspace_onboarding VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (tenant, website, phone, version, now, *answers, google_subject))
        admin.audit(db, tenant, 'workspace_signed_up', 'registered')
        if mailbox_verified:
            identity.audit(db, owner, ident, 'signup-mailbox-verified')
    return owner


def activate_registration(db, tenant, ident, actor, now):
    db.execute('INSERT INTO tenant_approvals VALUES (?,?)', (tenant, now))
    db.execute('INSERT INTO suite_campaign_policy VALUES (?,1) ON CONFLICT(tenant) DO UPDATE SET required=1', (tenant,))
    db.execute('UPDATE v18_tenants SET active=1 WHERE id=?', (tenant,))
    db.execute("UPDATE suite_pilot_requests SET state='approved',reviewed_at=?,reviewed_by=? WHERE id=?",
               (now, actor, ident))
    admin.audit(db, tenant, 'workspace_rule_approval', 'preauthorized')
    identity.audit(db, actor, ident, 'onboarding-rule-applied')


def sending_setup(db, tenant, now):
    """Commercial self-service eligibility, independent of delivery commissioning."""
    row = db.execute("""SELECT o.company, o.policy_version, o.agreed_at, s.secret IS NOT NULL AND s.active AS mfa,
        EXISTS(SELECT 1 FROM staff_audit a WHERE a.actor=p.owner AND a.target=p.id
               AND a.action='signup-mailbox-verified') AS mailbox
        FROM suite_pilot_requests p JOIN staff s ON s.id=p.owner
        LEFT JOIN workspace_onboarding o USING(tenant) WHERE p.tenant=? AND p.source='signup'""", (tenant,)).fetchone()
    company = json.loads(row['company']) if row and row['company'] else {}
    plan = suite_plans.paid_plan(db, tenant, now, require_provider=True)
    return {
        'identity': bool(row and row['mfa'] and row['mailbox']),
        'profile': bool(row and row['policy_version'] and row['agreed_at'] and
                        all(company.get(k, '').strip() for k in ('street', 'city', 'postcode', 'country'))),
        'domain': bool(db.execute("""SELECT 1 FROM v18_domains WHERE tenant=? AND active=1
                     AND verified_at IS NOT NULL AND verification_hash IS NOT NULL""", (tenant,)).fetchone()),
        'payment': bool(plan and plan['mode'] == 'razorpay-live'),
    }


def enable_eligible_signup(db, tenant, now):
    """Apply once inside the caller's write transaction; suspended and declined accounts stay closed."""
    eligible = db.execute("""SELECT p.id FROM suite_pilot_requests p JOIN v18_tenants t ON t.id=p.tenant
        WHERE p.tenant=? AND p.source='signup' AND p.state IN ('registered','pending') AND t.active=0
        AND NOT EXISTS(SELECT 1 FROM tenant_approvals WHERE tenant=p.tenant)""", (tenant,)).fetchone()
    if not eligible or not all(sending_setup(db, tenant, now).values()):
        return
    db.execute("""UPDATE suite_pilot_requests SET state='approved',requested_at=COALESCE(requested_at,?),
               reviewed_at=?,reviewed_by=NULL WHERE id=?""", (now, now, eligible['id']))
    db.execute('INSERT INTO tenant_approvals VALUES (?,?)', (tenant, now))
    db.execute('UPDATE v18_tenants SET active=1 WHERE id=?', (tenant,))
    db.execute('INSERT INTO suite_campaign_policy VALUES (?,1) ON CONFLICT(tenant) DO UPDATE SET required=1', (tenant,))
    admin.audit(db, tenant, 'workspace_rule_approval', 'verified-commercial-setup')


def request_approval(path, tenant, fields, *, commercial=False):
    """Submit a signed-up workspace for platform review."""
    website = fields.get('website', '').strip()
    if website and (len(website) > 200 or not WEBSITE.fullmatch(website)):
        raise ValueError('Enter a website starting with http:// or https://, or leave it blank.')
    purpose = fields.get('purpose', '').strip()
    if not 10 <= len(purpose) <= 1000 or not purpose.replace('\r\n', ' ').replace('\n', ' ').isprintable():
        raise ValueError('Describe what you will send in 10 to 1,000 characters.')
    volume = fields.get('volume', '')
    if volume not in VOLUMES:
        raise ValueError('Select your expected monthly volume.')
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        plan = suite_plans.paid_plan(db, tenant, now, require_provider=commercial)
        if not plan:
            raise ValueError('Complete checkout for a paid plan before requesting approval.')
        updated = db.execute("""UPDATE suite_pilot_requests
            SET state='pending',requested_at=?,website=?,purpose=?,volume=?,preferred_plan=?
            WHERE tenant=? AND source='signup' AND state='registered'""",
            (now, website or None, purpose, volume, plan['plan'], tenant)).rowcount
        if not updated:
            raise ValueError('This workspace has already been submitted for approval.')
        admin.audit(db, tenant, 'workspace_requested', 'pending')
        if volume == 'under-10k':
            grant = db.execute("""SELECT p.id, i.id AS invite, i.reviewed_by FROM suite_pilot_requests p
                JOIN suite_pilot_requests i ON i.email=p.email AND i.state='invited' AND i.expires_at>?
                JOIN staff s ON s.id=i.reviewed_by AND s.active=1 AND s.role='admin' AND s.surface='platform'
                WHERE p.tenant=? AND i.purpose=p.purpose AND EXISTS(SELECT 1 FROM staff_audit a WHERE a.target=p.id AND a.actor=p.owner
                     AND a.action='signup-mailbox-verified') ORDER BY i.created_at DESC,i.id LIMIT 1""",
                (now, tenant)).fetchone()
            if grant:
                db.execute("UPDATE suite_pilot_requests SET state='revoked' WHERE id=?", (grant['invite'],))
                activate_registration(db, tenant, grant['id'], grant['reviewed_by'], now)


def review(path, actor, ident, decision, *, commercial=False):
    if not REFERENCE.fullmatch(ident) or decision not in {'approve', 'decline', 'revoke'}:
        raise ValueError('Select an available pilot request and action.')
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT state,tenant,source FROM suite_pilot_requests WHERE id=?', (ident,)).fetchone()
        if row is None:
            raise ValueError('Pilot request unavailable.')
        next_state = {'approve': 'approved', 'decline': 'declined', 'revoke': 'revoked'}[decision]
        if row['state'] == next_state:
            return
        required = {'invited'} if decision == 'revoke' else {'pending'}
        if decision == 'decline' and row['source'] == 'signup':
            required.add('registered')
        if row['state'] not in required:
            raise ValueError('This pilot request is no longer available for that action.')
        tenant = row['tenant']
        if decision == 'approve':
            if row['source'] == 'signup':
                plan = suite_plans.paid_plan(db, tenant, now, require_provider=commercial)
                if not plan:
                    raise ValueError('A verified payment for an active plan is required before approval.')
                db.execute('UPDATE suite_pilot_requests SET preferred_plan=? WHERE id=?', (plan['plan'], ident))
            # Signed-up pilot workspaces received their sample data at sign-up.
            if not commercial and row['source'] == 'invite':
                initialize_sample_workspace(db, tenant, now)
            db.execute('INSERT INTO tenant_approvals VALUES (?,?)', (tenant, now))
            db.execute('UPDATE v18_tenants SET active=1 WHERE id=?', (tenant,))
        db.execute('UPDATE suite_pilot_requests SET state=?,reviewed_at=?,reviewed_by=? WHERE id=?',
                   (next_state, now, actor, ident))
        if tenant:
            admin.audit(db, tenant, 'pilot_workspace_review', next_state)
        identity.audit(db, actor, ident, 'pilot-' + next_state)


def initialize_sample_workspace(db, tenant, now):
    domain = sample_domain(tenant)
    db.execute('''INSERT INTO v18_domains (tenant,domain,verification_hash,verified_at,active)
                  VALUES (?,?,NULL,?,1)''', (tenant, domain, now))
    db.execute('INSERT INTO v18_consent VALUES (?,?,?,?,?)',
               (tenant, 'reader@' + domain, 'granted', 'fictional pilot recipient', now))
    customer.save_template(db, tenant, {'id': 'pilot-welcome', 'name': 'Sample welcome email',
        'subject': 'Welcome to our newsletter', 'body': 'Thanks for trying the pilot. This is a sample email.'})


def sample_domain(tenant):
    return tenant + '.pilot.example.test'


def sample_submission(tenant, request_id='pilot:welcome'):
    return sha256(f'suite:{tenant}:{request_id}'.encode()).hexdigest()[:32]


def sample_held(path, tenant):
    with closing(admin.connect(path)) as db:
        return db.execute('SELECT 1 FROM suite_message_data WHERE submission=?', (sample_submission(tenant),)).fetchone() is not None


def queue_sample(path, tenant):
    request_id = 'pilot:welcome'
    submission = sample_submission(tenant, request_id)
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        allowed = db.execute('''SELECT 1 FROM suite_pilot_requests p JOIN v18_tenants t ON p.tenant=t.id
                                 WHERE p.tenant=? AND p.state='approved' AND t.active=1''', (tenant,)).fetchone()
        if not allowed:
            raise ValueError('This organization is unavailable for pilot rehearsals.')
        if db.execute('SELECT 1 FROM suite_message_data WHERE submission=?', (submission,)).fetchone():
            return submission
        credential = secrets.token_hex(16)
        secret = secrets.token_urlsafe(48)
        db.execute('''INSERT INTO v18_credentials (id,tenant,channel,keyhash,active,created_at)
                      VALUES (?,?,'api',?,1,?)''', (credential, tenant, identity.digest(secret), now))
        domain = sample_domain(tenant)
        held = suite_messages.queue_workspace_message(db, tenant, secret, request_id, 'welcome@' + domain,
                                                       'reader@' + domain, 'pilot-welcome', 1, now)
        db.execute('UPDATE v18_credentials SET active=0,revoked_at=? WHERE id=?', (now, credential))
        return held


def requests(path):
    with closing(admin.connect(path)) as db:
        return db.execute("""SELECT p.id,p.email,p.expires_at,p.state,p.tenant,t.name,s.name AS owner,p.source,
            p.created_at,p.requested_at,p.website,p.purpose,p.volume,p.preferred_plan,p.reviewed_by,c.name AS plan_name
            FROM suite_pilot_requests p LEFT JOIN v18_tenants t ON t.id=p.tenant
            LEFT JOIN staff s ON s.id=p.owner LEFT JOIN client_plans c ON c.id=p.preferred_plan
            ORDER BY CASE p.state WHEN 'pending' THEN 0 WHEN 'registered' THEN 1 ELSE 2 END,
                     p.created_at DESC,p.id DESC LIMIT 100""").fetchall()


def awaiting_review(path):
    with closing(admin.connect(path)) as db:
        return db.execute("SELECT COUNT(*) FROM suite_pilot_requests WHERE state='pending'").fetchone()[0]
