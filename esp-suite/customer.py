"""Tenant-scoped customer workflows on an isolated synthetic ESP database."""

import argparse
from contextlib import closing
import csv
from datetime import datetime, timezone
from functools import partial
from hashlib import sha256
from http import HTTPStatus
from io import StringIO
import json
import re
import secrets
import sqlite3
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import app
import billing
import identity
import model
import customer_views as ui
from views import AUTHENTICATOR_SCRIPT
from model import admin
import admission


SCHEMA = """
CREATE TABLE customer_members (
    account TEXT PRIMARY KEY REFERENCES staff(id), tenant TEXT NOT NULL REFERENCES v18_tenants(id)
);
CREATE TABLE customer_templates (
    tenant TEXT NOT NULL REFERENCES v18_tenants(id), id TEXT NOT NULL, revision INTEGER NOT NULL,
    name TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL, heading TEXT NOT NULL, button TEXT NOT NULL,
    PRIMARY KEY (tenant,id,revision)
);
CREATE TABLE customer_lists (
    tenant TEXT NOT NULL REFERENCES v18_tenants(id), id TEXT NOT NULL, name TEXT NOT NULL,
    PRIMARY KEY(tenant,id)
);
CREATE TABLE customer_list_members (
    tenant TEXT NOT NULL, list TEXT NOT NULL, recipient TEXT NOT NULL,
    PRIMARY KEY(tenant,list,recipient), FOREIGN KEY(tenant,list) REFERENCES customer_lists(tenant,id),
    FOREIGN KEY(tenant,recipient) REFERENCES v18_consent(tenant,recipient)
);
CREATE TABLE customer_campaigns (
    tenant TEXT NOT NULL REFERENCES v18_tenants(id), id TEXT NOT NULL, name TEXT NOT NULL,
    template TEXT NOT NULL, revision INTEGER NOT NULL, sender TEXT NOT NULL, recipient TEXT NOT NULL, list TEXT,
    state TEXT NOT NULL CHECK (state IN ('draft','scheduled','paused','simulated','queued','cancelled')),
    recorded_at INTEGER NOT NULL, scheduled_at INTEGER, PRIMARY KEY (tenant,id),
    FOREIGN KEY(tenant,template,revision) REFERENCES customer_templates(tenant,id,revision)
);
CREATE TABLE customer_campaign_recipients (
    tenant TEXT NOT NULL, campaign TEXT NOT NULL, recipient TEXT NOT NULL, submission TEXT REFERENCES v18_submissions(id),
    PRIMARY KEY(tenant,campaign,recipient), FOREIGN KEY(tenant,campaign) REFERENCES customer_campaigns(tenant,id)
);
CREATE TABLE customer_workflows (
    tenant TEXT NOT NULL REFERENCES v18_tenants(id), id TEXT NOT NULL, label TEXT NOT NULL,
    trigger TEXT NOT NULL, template TEXT NOT NULL, revision INTEGER NOT NULL, sender TEXT NOT NULL,
    active INTEGER NOT NULL CHECK(active IN (0,1)), PRIMARY KEY(tenant,id),
    FOREIGN KEY(tenant,template,revision) REFERENCES customer_templates(tenant,id,revision)
);
CREATE TABLE customer_events (
    tenant TEXT NOT NULL REFERENCES v18_tenants(id), id TEXT NOT NULL,
    workflow TEXT NOT NULL, trigger TEXT NOT NULL, template TEXT NOT NULL, revision INTEGER NOT NULL,
    sender TEXT NOT NULL, recipient TEXT NOT NULL, fingerprint TEXT NOT NULL, recorded_at INTEGER NOT NULL,
    submission TEXT REFERENCES v18_submissions(id),
    PRIMARY KEY (tenant,id), FOREIGN KEY(tenant,template,revision) REFERENCES customer_templates(tenant,id,revision)
);
"""
# Local rehearsals stay small. Live workspaces may send larger campaigns; their plan allowance still applies per recipient.
REHEARSAL_RECIPIENTS = 75
CAMPAIGN_RECIPIENTS = 5000


def audience_limit(commercial):
    return CAMPAIGN_RECIPIENTS if commercial else REHEARSAL_RECIPIENTS


def check_audience(count, commercial, kind):
    limit = audience_limit(commercial)
    if not 1 <= count <= limit:
        if commercial:
            raise ValueError(f'The {kind} needs 1–{limit:,} eligible recipients. Split larger audiences into several campaigns.')
        raise ValueError(f'The {kind} needs 1–{limit} eligible recipients for this rehearsal.')


SLUG = re.compile(r'[a-z0-9][a-z0-9-]{2,47}')
PAGES = ('/', '/team', '/contacts', '/templates', '/campaigns', '/sending', '/billing', '/developers', '/automation', '/analytics')


def initialize(path, codes):
    billing.initialize(path)
    identity.initialize(path, codes[0], codes[1], surface='customer')
    identity.manage(path, 'preview-bootstrap', 'papertrail-owner', 'staff-create', role='admin', name='Papertrail owner', surface='customer')
    with closing(admin.connect(path)) as db, db:
        db.executescript(SCHEMA)
        db.execute("UPDATE staff SET code_hash=? WHERE id='papertrail-owner'", (identity.digest(codes[2]),))
        db.executemany('INSERT INTO customer_members VALUES (?,?)', (
            ('workspace-admin', 'northstar'), ('workspace-auditor', 'northstar'), ('papertrail-owner', 'papertrail'),
        ))
        db.execute("""INSERT INTO v18_consent VALUES ('northstar','reader@news.example.test','granted','Sample contact',?),
                   ('papertrail','private@studio.example.test','granted','Sample contact',?)""",
                   (int(time.time()), int(time.time())))
    billing.assign_plan(path, 'northstar', 'starter', 'monthly')
    billing.issue_invoice(path, 'northstar')


def scope(path, account):
    with closing(admin.connect(path)) as db:
        return db.execute('''SELECT t.id,t.name,t.active,
                               EXISTS(SELECT 1 FROM tenant_approvals a WHERE a.tenant=t.id) AS approved
                             FROM customer_members m JOIN v18_tenants t ON t.id=m.tenant
                             WHERE m.account=?''', (account,)).fetchone()


def records(path, tenant, page):
    with closing(admin.connect(path)) as db:
        if page in ('/', '/analytics'):
            return {
                'campaigns': db.execute('SELECT state,COUNT(*) AS total FROM customer_campaigns WHERE tenant=? GROUP BY state',
                                        (tenant,)).fetchall(),
                'events': db.execute('SELECT trigger,COUNT(*) AS total FROM customer_events WHERE tenant=? GROUP BY trigger',
                                     (tenant,)).fetchall(),
                'contacts': db.execute('''SELECT COUNT(*) AS total,
                     COALESCE(SUM(c.status='granted' AND s.recipient IS NULL),0) AS eligible
                     FROM v18_consent c LEFT JOIN suppressions s ON s.tenant=c.tenant AND s.recipient=c.recipient
                     WHERE c.tenant=?''', (tenant,)).fetchone(),
                'sending': db.execute('''SELECT
                     (SELECT COUNT(*) FROM v18_domains WHERE tenant=? AND active=1 AND verified_at IS NOT NULL) AS verified,
                     (SELECT COUNT(*) FROM v18_credentials WHERE tenant=? AND keyhash IS NOT NULL
                      AND active=1 AND revoked_at IS NULL) AS active''',
                     (tenant, tenant)).fetchone(),
            }
        if page == '/team':
            return db.execute('''SELECT s.id,s.name,s.role,s.active FROM customer_members m JOIN staff s ON s.id=m.account
                                WHERE m.tenant=? ORDER BY s.name''', (tenant,)).fetchall()
        if page == '/lists':
            return db.execute('''SELECT l.*,COUNT(m.recipient) AS total FROM customer_lists l
                                 LEFT JOIN customer_list_members m ON m.tenant=l.tenant AND m.list=l.id
                                 WHERE l.tenant=? GROUP BY l.id,l.name ORDER BY l.id''', (tenant,)).fetchall()
        if page == '/contacts':
            return db.execute("""SELECT c.*, s.recipient IS NOT NULL AS suppressed FROM v18_consent c
                                 LEFT JOIN suppressions s ON s.tenant=c.tenant AND s.recipient=c.recipient
                                 WHERE c.tenant=? ORDER BY c.recipient""", (tenant,)).fetchall()
        if page == '/templates':
            return db.execute('SELECT * FROM customer_templates WHERE tenant=? ORDER BY id,revision DESC', (tenant,)).fetchall()
        if page == '/campaigns':
            return db.execute('''SELECT c.*,t.subject,t.name AS template_name,(SELECT COUNT(*) FROM customer_campaign_recipients r
                                 WHERE r.tenant=c.tenant AND r.campaign=c.id) AS total
                                 FROM customer_campaigns c JOIN customer_templates t
                                 ON t.tenant=c.tenant AND t.id=c.template AND t.revision=c.revision
                                 WHERE c.tenant=? ORDER BY c.recorded_at DESC,c.id''', (tenant,)).fetchall()
        if page == '/automation':
            workflows = db.execute('SELECT * FROM customer_workflows WHERE tenant=? ORDER BY id', (tenant,)).fetchall()
            events = db.execute('SELECT * FROM customer_events WHERE tenant=? ORDER BY recorded_at DESC,id LIMIT 100',
                                (tenant,)).fetchall()
            return workflows, events
        if page == '/billing':
            return db.execute('SELECT * FROM demo_invoices WHERE tenant=? ORDER BY issued_at DESC', (tenant,)).fetchall()
        return None


def demo_address(value):
    return workspace_address(value)


def workspace_address(value, *, commercial=False):
    try:
        address = admission.mailbox(value.strip())
    except admission.Rejected as error:
        raise ValueError('Enter a valid email address.' if commercial else 'Enter a valid synthetic email address.') from error
    if not commercial and not address.rsplit('@', 1)[1].endswith('.test'):
        raise ValueError('Use an address under the .test domain.')
    return address


def slug(value):
    if not SLUG.fullmatch(value):
        raise ValueError('Use an ID with 3–48 lowercase letters, digits or hyphens.')
    return value


def nonempty(value, limit):
    value = value.strip()
    if not 1 <= len(value) <= limit:
        raise ValueError(f'Enter text of up to {limit} characters.')
    return value


def save_contact(db, tenant, form, *, commercial=False):
    address = workspace_address(form.get('recipient', ''), commercial=commercial)
    status = form.get('status')
    if status not in ('granted', 'withdrawn'):
        raise ValueError('Select a consent status.')
    source = nonempty(form.get('source', ''), 100)
    if status == 'granted' and db.execute('SELECT 1 FROM suppressions WHERE tenant=? AND recipient=?',
                                          (tenant, address)).fetchone():
        raise ValueError('This recipient is suppressed.')
    db.execute('''INSERT INTO v18_consent VALUES (?,?,?,?,?) ON CONFLICT(tenant,recipient) DO UPDATE
                  SET status=excluded.status,source=excluded.source,updated_at=excluded.updated_at''',
               (tenant, address, status, source, int(time.time())))
    admin.audit(db, tenant, 'preview-contact-consent', status)


def import_contacts(db, tenant, form, *, commercial=False):
    existing_list = form.get('existing_list', '')
    if existing_list:
        list_id = slug(existing_list)
        existing = db.execute('SELECT name FROM customer_lists WHERE tenant=? AND id=?', (tenant, list_id)).fetchone()
        if existing is None:
            raise ValueError('Contact list unavailable.')
        label = existing['name']
    else:
        list_id = slug(form.get('list') or model.new_id('list'))
        label = nonempty(form.get('name', ''), 80)
    source = StringIO(form.get('csv', ''), newline='')
    reader = csv.DictReader(source, strict=True)
    columns = ['email', 'status', 'source']
    seen = set()
    try:
        if reader.fieldnames != columns:
            raise ValueError('Use the CSV header email,status,source.')
        rows = list(reader)
    except csv.Error as error:
        raise ValueError('The CSV could not be parsed.') from error
    if not 1 <= len(rows) <= 50:
        raise ValueError('Import between 1 and 50 contacts at a time.')
    for raw in rows:
        if set(raw) != set(columns) or any(raw[key] is None for key in columns):
            raise ValueError('Every CSV row must include email, status and source.')
        address = workspace_address(raw['email'], commercial=commercial)
        if address in seen:
            raise ValueError('Use each address only once in an import.')
        seen.add(address)
        save_contact(db, tenant, {'recipient': address, 'status': raw['status'].strip(), 'source': raw['source']},
                     commercial=commercial)
    db.execute('''INSERT INTO customer_lists VALUES (?,?,?) ON CONFLICT(tenant,id) DO UPDATE SET name=excluded.name''',
               (tenant, list_id, label))
    db.executemany('INSERT OR IGNORE INTO customer_list_members VALUES (?,?,?)',
                   ((tenant, list_id, address) for address in sorted(seen)))
    admin.audit(db, tenant, 'preview-list-import', 'complete')


def save_template(db, tenant, form):
    template = slug(form.get('id') or model.new_id('template'))
    name = nonempty(form.get('name', ''), 80)
    subject = nonempty(form.get('subject', ''), 120)
    if '\r' in subject or '\n' in subject:
        raise ValueError('Enter a single-line subject.')
    body = nonempty(form.get('body', ''), 1200)
    heading = form.get('heading', '').strip()
    button = form.get('button', '').strip()
    if len(heading) > 90 or len(button) > 40:
        raise ValueError('Use at most 90 characters for the heading and 40 for the action label.')
    revision = db.execute('SELECT COALESCE(MAX(revision),0)+1 FROM customer_templates WHERE tenant=? AND id=?',
                          (tenant, template)).fetchone()[0]
    db.execute('INSERT INTO customer_templates VALUES (?,?,?,?,?,?,?,?)',
               (tenant, template, revision, name, subject, body, heading, button))
    admin.audit(db, tenant, 'preview-template-save', 'revised')
    return revision


def latest_template(db, tenant, value):
    template = slug(value)
    revision = db.execute('SELECT MAX(revision) FROM customer_templates WHERE tenant=? AND id=?',
                          (tenant, template)).fetchone()[0]
    if revision is None:
        raise ValueError('Create a template in this workspace first.')
    return template, revision


def draft_campaign(db, tenant, form, *, segment_addresses=None, commercial=False):
    campaign = slug(form.get('id') or model.new_id('campaign'))
    name = nonempty(form.get('name', ''), 80)
    sender = workspace_address(form.get('sender', ''), commercial=commercial)
    template, revision = latest_template(db, tenant, form.get('template', ''))
    target_list = form.get('list') or None
    target_recipient = form.get('recipient', '').strip()
    if sum((bool(target_recipient), bool(target_list), segment_addresses is not None)) != 1:
        raise ValueError('Choose one audience: a recipient, list or available segment.')
    if segment_addresses is not None:
        addresses = segment_addresses
    elif target_list:
        targets = db.execute('''SELECT m.recipient FROM customer_list_members m JOIN v18_consent c
                                ON c.tenant=m.tenant AND c.recipient=m.recipient AND c.status='granted'
                                LEFT JOIN suppressions s ON s.tenant=m.tenant AND s.recipient=m.recipient
                                WHERE m.tenant=? AND m.list=? AND s.recipient IS NULL ORDER BY m.recipient LIMIT ?''',
                             (tenant, slug(target_list), audience_limit(commercial) + 1)).fetchall()
        addresses = [row['recipient'] for row in targets]
        check_audience(len(addresses), commercial, 'contact list')
    else:
        target_recipient = workspace_address(target_recipient, commercial=commercial)
        addresses = [target_recipient]
    db.execute('INSERT INTO customer_campaigns VALUES (?,?,?,?,?,?,?,?,?,?,?)',
               (tenant, campaign, name, template, revision, sender, target_recipient, target_list, 'draft', int(time.time()), None))
    db.executemany('INSERT INTO customer_campaign_recipients (tenant,campaign,recipient) VALUES(?,?,?)',
                   ((tenant, campaign, recipient) for recipient in addresses))
    admin.audit(db, tenant, 'preview-campaign-draft', 'created')
    return campaign


def require_api_key(db, tenant, key):
    account = admin.authenticate(db, key, 'api')
    if account is None or account['tenant'] != tenant:
        raise ValueError('Use an active API key for this workspace.')
    return account


def simulate_recipient(db, tenant, key, sender, recipient, stamp):
    try:
        admission.policy(db, key, 'api', sender, recipient, stamp)
    except admission.Rejected as error:
        raise ValueError(str(error)) from error
    db.execute("INSERT INTO v18_usage VALUES (?,?,1,'api')", (tenant, stamp))


def process_campaign(db, tenant, form, *, enqueue=None, approve_campaign=None, reserve=None):
    campaign = db.execute('SELECT * FROM customer_campaigns WHERE tenant=? AND id=?',
                          (tenant, form.get('id', ''))).fetchone()
    if campaign is None:
        raise ValueError('Campaign unavailable.')
    key = form.get('key', '')
    if reserve is None:
        require_api_key(db, tenant, key)
    if campaign['state'] in ('simulated', 'queued'):
        return
    if approve_campaign:
        approve_campaign(db, tenant, campaign['id'])
    stamp = int(time.time())
    if campaign['state'] == 'scheduled' and stamp < campaign['scheduled_at']:
        raise ValueError('The scheduled UTC time has yet to arrive.')
    if campaign['state'] not in ('draft', 'scheduled'):
        raise ValueError('Only drafts and due scheduled campaigns can be processed.')
    if enqueue:
        reserve = partial(enqueue, db, tenant, key, marketing=True)
    record_campaign(db, campaign, stamp, reserve=reserve, key=key)


def within_allowance(db, tenant, count, now):
    """Refuse a send that cannot finish inside the plan allowance, before any recipient is reserved."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='suite_pilot_requests'").fetchone():
        return  # the standalone customer portal has no plans
    import suite_plans
    if not suite_plans.active_tenant(db, tenant):
        return
    allowance = suite_plans.effective(db, tenant, now)['recipients']
    used = db.execute('SELECT COALESCE(SUM(recipients),0) FROM v18_usage WHERE tenant=? AND ts>?',
                      (tenant, now - 2592000)).fetchone()[0]
    if used + count > allowance:
        left = max(0, allowance - used)
        raise ValueError(f'This campaign has {count:,} recipients but your plan has {left:,} left for the last 30 days. '
                         'Upgrade the plan or send to a smaller audience.')


def record_campaign(db, campaign, stamp, *, reserve=None, key=None):
    tenant = campaign['tenant']
    # Preserve the original audience for reporting, but skip subsequent opt-outs.
    recipients = db.execute('''SELECT r.recipient FROM customer_campaign_recipients r
                               WHERE r.tenant=? AND r.campaign=? AND NOT EXISTS (
                                   SELECT 1 FROM v18_optout o JOIN suppressions s
                                   ON s.tenant=o.tenant AND s.recipient=o.recipient
                                   WHERE o.tenant=r.tenant AND o.recipient=r.recipient AND o.used_at IS NOT NULL
                               )''', (tenant, campaign['id'])).fetchall()
    if not recipients:
        raise ValueError('No recipients remain after unsubscribes.')
    if reserve:
        within_allowance(db, tenant, len(recipients), stamp)
    for row in recipients:
        address = row['recipient']
        if reserve:
            ident = reserve(f"campaign:{campaign['id']}:{address}", campaign['sender'], address,
                            campaign['template'], campaign['revision'], stamp)
            db.execute('UPDATE customer_campaign_recipients SET submission=? WHERE tenant=? AND campaign=? AND recipient=?',
                       (ident, tenant, campaign['id'], address))
        else:
            simulate_recipient(db, tenant, key, campaign['sender'], address, stamp)
    state = 'queued' if reserve else 'simulated'
    db.execute('UPDATE customer_campaigns SET state=?,recorded_at=? WHERE tenant=? AND id=?',
               (state, stamp, tenant, campaign['id']))
    admin.audit(db, tenant, 'customer-campaign-processed', state)


def schedule_timestamp(value, zone_name):
    try:
        local = datetime.strptime(value, '%Y-%m-%dT%H:%M')
        if zone_name != 'UTC' and zone_name not in ui.campaign_zones():
            raise ValueError
        zone = timezone.utc if zone_name == 'UTC' else ZoneInfo(zone_name)
        # Round-trip both offsets to detect skipped or repeated local times.
        choices = set()
        for fold in (0, 1):
            instant = local.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
            if instant.astimezone(zone).replace(tzinfo=None) == local:
                choices.add(instant)
    except (ValueError, OverflowError, OSError, ZoneInfoNotFoundError) as error:
        raise ValueError('Choose a valid date, time and time zone.') from error
    if not choices:
        raise ValueError('That time is skipped by a clock change. Choose a different time.')
    if len(choices) > 1:
        raise ValueError('That local time occurs twice. Select UTC and enter the intended UTC time.')
    return int(choices.pop().timestamp())


def schedule_campaign(db, tenant, form):
    when = schedule_timestamp(form.get('scheduled_at', ''), form.get('time_zone', 'UTC'))
    if when <= time.time():
        raise ValueError('Choose a future date and time in the selected time zone.')
    updated = db.execute("UPDATE customer_campaigns SET state='scheduled',scheduled_at=? WHERE tenant=? AND id=? AND state IN ('draft','paused','scheduled')",
                         (when, tenant, form.get('id', '')))
    if not updated.rowcount:
        raise ValueError('This campaign cannot be scheduled.')
    admin.audit(db, tenant, 'preview-campaign-scheduled', 'scheduled')


def pause_campaign(db, tenant, form):
    changed = db.execute("UPDATE customer_campaigns SET state='paused' WHERE tenant=? AND id=? AND state='scheduled'",
                         (tenant, form.get('id', '')))
    if not changed.rowcount:
        raise ValueError('Only scheduled campaigns can be paused.')
    admin.audit(db, tenant, 'preview-campaign-paused', 'paused')


def cancel_campaign(db, tenant, form):
    changed = db.execute("UPDATE customer_campaigns SET state='cancelled',recorded_at=? WHERE tenant=? AND id=? AND state IN ('draft','paused','scheduled')",
                         (int(time.time()), tenant, form.get('id', '')))
    if changed.rowcount != 1:
        raise ValueError('This campaign cannot be cancelled.')
    admin.audit(db, tenant, 'preview-campaign-cancelled', 'cancelled')


def create_workflow(db, tenant, form, *, commercial=False):
    workflow = slug(form.get('id') or model.new_id('workflow'))
    label = nonempty(form.get('name', ''), 80)
    trigger = form.get('trigger')
    if trigger not in ('welcome', 'confirmation'):
        raise ValueError('Choose a supported workflow event.')
    template, revision = latest_template(db, tenant, form.get('template', ''))
    sender = workspace_address(form.get('sender', ''), commercial=commercial)
    db.execute('INSERT INTO customer_workflows VALUES (?,?,?,?,?,?,?,1)',
               (tenant, workflow, label, trigger, template, revision, sender))
    admin.audit(db, tenant, 'preview-workflow-create', 'created')


def pause_workflow(db, tenant, form):
    updated = db.execute('UPDATE customer_workflows SET active=0 WHERE tenant=? AND id=? AND active=1',
                         (tenant, form.get('id', '')))
    if not updated.rowcount:
        raise ValueError('Active workflow unavailable.')
    admin.audit(db, tenant, 'preview-workflow-pause', 'paused')


def process_event(db, tenant, form, *, enqueue=None, commercial=False):
    event = slug(form.get('event') or model.new_id('event'))
    recipient = workspace_address(form.get('recipient', ''), commercial=commercial)
    workflow_id = form.get('workflow', '')
    key = form.get('key', '')
    require_api_key(db, tenant, key)
    if workflow_id:
        workflow = db.execute('SELECT * FROM customer_workflows WHERE tenant=? AND id=?',
                              (tenant, workflow_id)).fetchone()
        if workflow is None:
            raise ValueError('Workflow unavailable.')
        trigger = workflow['trigger']
        template = workflow['template']
        revision = workflow['revision']
        sender = workflow['sender']
        request = ['workflow', workflow_id, recipient]
    else:
        trigger = 'transactional'
        template, revision = latest_template(db, tenant, form.get('template', ''))
        sender = workspace_address(form.get('sender', ''), commercial=commercial)
        request = ['transactional', sender, recipient, template]
    fingerprint = sha256(json.dumps(request, separators=(',', ':')).encode()).hexdigest()
    existing = db.execute('SELECT fingerprint FROM customer_events WHERE tenant=? AND id=?', (tenant, event)).fetchone()
    if existing:
        if existing['fingerprint'] != fingerprint:
            raise ValueError('This event ID already belongs to a different request.')
        return
    if workflow_id and not workflow['active']:
        raise ValueError('This workflow is paused.')
    stamp = int(time.time())
    submission = None
    if enqueue:
        submission = enqueue(db, tenant, key, 'event:' + event, sender, recipient, template, revision, stamp,
                             marketing=trigger == 'welcome')
    else:
        simulate_recipient(db, tenant, key, sender, recipient, stamp)
    db.execute('INSERT INTO customer_events VALUES (?,?,?,?,?,?,?,?,?,?,?)',
               (tenant, event, workflow_id, trigger, template, revision, sender, recipient, fingerprint, stamp, submission))
    admin.audit(db, tenant, 'customer-event-processed', 'queued' if enqueue else 'simulated')


def create_member(db, tenant, actor, form, *, password_auth=False):
    account = form.get('account') or model.new_id('viewer')
    name = nonempty(form.get('name', ''), 80)
    credential = identity.password_config(form.get('email', ''), form.get('password', '')) if password_auth else None
    code = identity.create_account(db, account, name, 'auditor', surface='customer', credential=credential)
    db.execute('INSERT INTO customer_members VALUES (?,?)', (account, tenant))
    identity.audit(db, actor, account, 'staff-create')
    return code


def change_member(db, tenant, actor, form, active):
    account = form.get('account', '')
    changed = db.execute('''UPDATE staff SET active=?,revision=revision+1,pending=NULL,pending_until=NULL
                           WHERE role='auditor' AND id=? AND EXISTS
                           (SELECT 1 FROM customer_members WHERE account=staff.id AND tenant=?)''',
                        (int(active), account, tenant))
    if changed.rowcount != 1:
        raise ValueError('Team member unavailable.')
    identity.audit(db, actor, account, 'staff-restore' if active else 'staff-suspend')


def sending(path, tenant, form, *, commercial=False):
    operation = form.get('operation')
    if operation in app.DOMAIN_OPERATIONS:
        return model.manage_domain(path, tenant, operation, form.get('domain', ''), form.get('proof', ''),
                                   commercial=commercial)
    if operation in app.CREDENTIAL_OPERATIONS:
        return model.manage_credential(path, tenant, operation, channel=form.get('channel', ''),
                                       credential=form.get('credential', ''))
    raise ValueError('Unknown sending operation.')


def apply(path, page, tenant, actor, form, *, enqueue=None, approve_campaign=None, password_auth=False,
          commercial=False):
    if page == '/sending':
        return sending(path, tenant, form, commercial=commercial)
    operation = form.get('operation')
    handler = {('/contacts', 'save'): partial(save_contact, commercial=commercial),
               ('/contacts', 'import'): partial(import_contacts, commercial=commercial), ('/templates', 'save'): save_template,
               ('/campaigns', 'draft'): partial(draft_campaign, commercial=commercial),
               ('/campaigns', 'cancel'): cancel_campaign, ('/campaigns', 'schedule'): schedule_campaign,
               ('/campaigns', 'pause'): pause_campaign, ('/automation', 'create'): partial(create_workflow, commercial=commercial),
               ('/automation', 'pause'): pause_workflow}.get((page, operation))
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if operation == ('hold' if enqueue else 'simulate'):
            if page == '/campaigns':
                return process_campaign(db, tenant, form, enqueue=enqueue, approve_campaign=approve_campaign)
            if page == '/automation':
                return process_event(db, tenant, form, enqueue=enqueue, commercial=commercial)
        if handler:
            handler(db, tenant, form)
            return None
        if page == '/team':
            if operation == 'create':
                return create_member(db, tenant, actor, form, password_auth=password_auth)
            if operation in ('suspend', 'restore'):
                change_member(db, tenant, actor, form, operation == 'restore')
                return None
        raise ValueError('Unknown customer operation.')


class CustomerServer(app.Preview):
    def __init__(self, port, database, codes):
        self.bind_preview(port, database, CustomerHandler)
        initialize(database, codes)


class CustomerHandler(app.Handler):
    surface = 'customer'
    login_view = staticmethod(ui.login)
    account_view = staticmethod(ui.account)
    form_limit = 16384
    contacts_form_limit = 16384
    cookie_name = 'esp_customer_preview'
    pages = PAGES
    restrict_inactive = False
    enqueue = None
    editable_pages = ('/team', '/contacts', '/templates', '/campaigns', '/sending', '/automation')

    def do_GET(self):
        if not self.allowed_host():
            return self.reply(HTTPStatus.FORBIDDEN)
        page = urlsplit(self.path).path
        if page in app.LOGIN_PATHS + ('/static/admin.css', '/static/inter.woff2', '/favicon.ico', '/account',
                                      AUTHENTICATOR_SCRIPT):
            return super().do_GET()
        session = self.session()
        if session is None:
            return self.reply(HTTPStatus.SEE_OTHER, location='/login')
        if session.enrollment_only:
            return self.reply(HTTPStatus.SEE_OTHER, location='/account')
        if page not in self.pages:
            return self.reply(HTTPStatus.NOT_FOUND)
        return self.render(page, session)

    def render(self, page, session, *, status=HTTPStatus.OK, message='', result=None):
        workspace = scope(self.server.database, session.account)
        if workspace is None:
            return self.reply(HTTPStatus.FORBIDDEN)
        payload = self.page_data(page, workspace['id'])
        commercial = getattr(self.server, 'commercial', False)
        script = self.page_scripts.get(page) if commercial or page != '/campaigns' else None
        return self.reply(status, ui.page(page, workspace, session, payload, message=message, result=result,
                                          layout_view=self.page_layout, integrated=self.restrict_inactive,
                                          password_auth=self.server.password_auth,
                                          commercial=commercial, script=script,
                                          **self.page_options(workspace)), script=bool(script))

    def page_options(self, workspace):
        """Extra presentation options for a workspace. Subclasses describe trial workspaces here."""
        return {}

    def edit_blocked(self, workspace, page, form):
        """Return the reason a change is refused for this workspace, or an empty string."""
        if self.restrict_inactive and not workspace['active']:
            return 'This workspace is inactive.' if workspace['approved'] else 'This workspace is awaiting approval.'
        return ''

    page_layout = staticmethod(ui.layout)
    page_scripts = {}

    def page_data(self, page, tenant):
        path = self.server.database
        if page == '/sending':
            return model.tenant_details(path, tenant, commercial=getattr(self.server, 'commercial', False))
        if page == '/campaigns':
            return (records(path, tenant, page), records(path, tenant, '/templates'), records(path, tenant, '/lists'))
        if page == '/automation':
            return (records(path, tenant, page), records(path, tenant, '/templates'))
        if page == '/contacts':
            return (records(path, tenant, page), records(path, tenant, '/lists'))
        return records(path, tenant, page)

    def do_POST(self):
        page = self.path
        if page in app.LOGIN_PATHS + ('/logout', '/account'):
            return super().do_POST()
        if not self.allowed_post_origin():
            return self.reply(HTTPStatus.FORBIDDEN)
        session = self.session()
        if session is None or not session.can_manage:
            return self.reply(HTTPStatus.FORBIDDEN)
        try:
            form = self.read_form(limit=self.contacts_form_limit if page == '/contacts' else None)
        except (ValueError, UnicodeError):
            return self.reply(HTTPStatus.BAD_REQUEST)
        csrf = form.get('csrf', '')
        if not csrf.isascii() or not secrets.compare_digest(csrf, session.csrf):
            return self.reply(HTTPStatus.FORBIDDEN)
        if page not in self.editable_pages:
            return self.reply(HTTPStatus.NOT_FOUND)
        workspace = scope(self.server.database, session.account)
        if workspace is None:
            return self.reply(HTTPStatus.FORBIDDEN)
        if message := self.edit_blocked(workspace, page, form):
            return self.render(page, session, status=HTTPStatus.FORBIDDEN, message=message)
        try:
            answer = self.apply_operation(page, workspace['id'], session, form)
        except (ValueError, admission.Rejected, sqlite3.IntegrityError) as error:
            message = 'This ID is already in use.' if isinstance(error, sqlite3.IntegrityError) else str(error)
            return self.render(page, session, status=HTTPStatus.BAD_REQUEST, message=message)
        if page == '/team' and answer:
            return self.render(page, session, result=answer)
        if page == '/sending' and ('secret' in answer or form.get('operation') == 'domain-challenge'):
            return self.render(page, session, result=answer)
        return self.reply(HTTPStatus.SEE_OTHER, location=page)


    def apply_operation(self, page, tenant, session, form):
        return apply(self.server.database, page, tenant, session.account, form, enqueue=self.enqueue,
                     commercial=getattr(self.server, 'commercial', False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8766)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Use a port from 1024 through 65535.')
    codes = tuple(secrets.token_urlsafe(18) for _ in range(3))
    with TemporaryDirectory(prefix='esp-customer-') as directory:
        with CustomerServer(args.port, model.initialize(directory), codes) as server:
            print(f'Customer preview at http://127.0.0.1:{server.server_port}/', flush=True)
            for name, code in zip(('Northstar owner', 'Northstar viewer', 'Papertrail owner'), codes):
                print(f'{name} access code: {code}', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
