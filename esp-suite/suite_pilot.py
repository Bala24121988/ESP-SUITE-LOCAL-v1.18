"""Invitation and organization approval for the held pilot suite."""

from contextlib import closing
from datetime import timedelta
from hashlib import sha256
import re
import secrets
import time

import customer
import identity
from model import admin, commercial_admin
import suite_messages


SCHEMA = """CREATE TABLE suite_pilot_requests (
    id TEXT PRIMARY KEY, email TEXT NOT NULL, invite_hash TEXT UNIQUE NOT NULL,
    created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, issued_by TEXT NOT NULL REFERENCES staff(id),
    state TEXT NOT NULL CHECK(state IN ('invited','pending','approved','declined','revoked')),
    tenant TEXT UNIQUE REFERENCES v18_tenants(id), owner TEXT UNIQUE REFERENCES staff(id),
    reviewed_at INTEGER, reviewed_by TEXT REFERENCES staff(id),
    CHECK((state IN ('invited','revoked') AND tenant IS NULL AND owner IS NULL)
       OR (state IN ('pending','approved','declined') AND tenant IS NOT NULL AND owner IS NOT NULL))
)"""
INVITE_LIFETIME = int(timedelta(days=7).total_seconds())
INVITE = re.compile(r'[A-Za-z0-9_-]{32}')
REFERENCE = re.compile(r'[0-9a-f]{20}')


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


def issue(path, actor, email):
    email = work_email(email)
    ident, invite = secrets.token_hex(10), secrets.token_urlsafe(24)
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute("""INSERT INTO suite_pilot_requests
            (id,email,invite_hash,created_at,expires_at,issued_by,state) VALUES (?,?,?,?,?,?,'invited')""",
            (ident, email, identity.digest(invite), now, now + INVITE_LIFETIME, actor))
        identity.audit(db, actor, ident, 'pilot-invite-issued')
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
        row = db.execute("""SELECT id FROM suite_pilot_requests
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
    return code


def status(path, tenant):
    with closing(admin.connect(path)) as db:
        return db.execute('SELECT state FROM suite_pilot_requests WHERE tenant=?', (tenant,)).fetchone()


def review(path, actor, ident, decision, *, commercial=False):
    if not REFERENCE.fullmatch(ident) or decision not in {'approve', 'decline', 'revoke'}:
        raise ValueError('Select an available pilot request and action.')
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT state,tenant FROM suite_pilot_requests WHERE id=?', (ident,)).fetchone()
        if row is None:
            raise ValueError('Pilot request unavailable.')
        next_state = {'approve': 'approved', 'decline': 'declined', 'revoke': 'revoked'}[decision]
        if row['state'] == next_state:
            return
        required = 'invited' if decision == 'revoke' else 'pending'
        if row['state'] != required:
            raise ValueError('This pilot request is no longer available for that action.')
        tenant = row['tenant']
        if decision == 'approve':
            if not commercial:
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
        return db.execute("""SELECT p.id,p.email,p.expires_at,p.state,p.tenant,t.name,s.name AS owner
            FROM suite_pilot_requests p LEFT JOIN v18_tenants t ON t.id=p.tenant
            LEFT JOIN staff s ON s.id=p.owner
            ORDER BY CASE WHEN p.state='pending' THEN 0 ELSE 1 END,p.created_at DESC,p.id DESC LIMIT 100""").fetchall()
