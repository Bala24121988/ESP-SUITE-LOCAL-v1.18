"""Saved audience rules and campaign review for the integrated suite."""

from contextlib import closing
import time

import customer
from model import admin, commercial_admin, new_id
import suite_templates


SCHEMA = (
    """CREATE TABLE suite_contact_tags (
       tenant TEXT NOT NULL, recipient TEXT NOT NULL, tag TEXT NOT NULL, PRIMARY KEY(tenant,recipient,tag),
       FOREIGN KEY (tenant,recipient) REFERENCES v18_consent(tenant,recipient)
    )""",
    """CREATE INDEX suite_contact_tags_slug ON suite_contact_tags(tenant,tag,recipient)""",
    """CREATE TABLE suite_segments (
       tenant TEXT NOT NULL REFERENCES v18_tenants(id), id TEXT NOT NULL, name TEXT NOT NULL,
       list TEXT, domain TEXT, tag TEXT, PRIMARY KEY(tenant,id),
       FOREIGN KEY (tenant,list) REFERENCES customer_lists(tenant,id)
    )""",
    """CREATE TABLE suite_campaign_segments (
       tenant TEXT NOT NULL, campaign TEXT NOT NULL, segment TEXT NOT NULL, label TEXT NOT NULL,
       PRIMARY KEY(tenant,campaign), FOREIGN KEY (tenant,campaign) REFERENCES customer_campaigns(tenant,id),
       FOREIGN KEY (tenant,segment) REFERENCES suite_segments(tenant,id)
    )""",
    """CREATE TABLE suite_campaign_policy (
       tenant TEXT PRIMARY KEY REFERENCES v18_tenants(id), required INTEGER NOT NULL CHECK (required IN (0,1))
    )""",
    """CREATE TABLE suite_campaign_reviews (
       tenant TEXT NOT NULL, campaign TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','approved','changes')),
       submitted_by TEXT NOT NULL REFERENCES staff(id), submitted_at INTEGER NOT NULL,
       reviewed_by TEXT REFERENCES staff(id), reviewed_at INTEGER, reason TEXT,
       PRIMARY KEY(tenant,campaign), FOREIGN KEY (tenant,campaign) REFERENCES customer_campaigns(tenant,id)
    )""",
    """CREATE INDEX suite_campaign_pending ON suite_campaign_reviews(submitted_at,tenant,campaign) WHERE state='pending'""",
    """CREATE TABLE suite_campaign_history (
       event INTEGER PRIMARY KEY, tenant TEXT NOT NULL, campaign TEXT NOT NULL, actor TEXT NOT NULL REFERENCES staff(id),
       action TEXT NOT NULL, reason TEXT, recorded_at INTEGER NOT NULL,
       FOREIGN KEY (tenant,campaign) REFERENCES customer_campaigns(tenant,id)
    )""",
    """CREATE INDEX suite_campaign_history_scope ON suite_campaign_history(tenant,campaign,event DESC)""",
)
ELIGIBLE = """
    FROM v18_consent c
    WHERE c.tenant=? AND c.status='granted'
      AND NOT EXISTS(SELECT 1 FROM suppressions s WHERE s.tenant=c.tenant AND s.recipient=c.recipient)
      AND (? IS NULL OR EXISTS (SELECT 1 FROM customer_list_members m
                                WHERE m.tenant=c.tenant AND m.list=? AND m.recipient=c.recipient))
      AND (? IS NULL OR substr(c.recipient,instr(c.recipient,'@')+1)=?)
      AND (? IS NULL OR EXISTS (SELECT 1 FROM suite_contact_tags t
                                WHERE t.tenant=c.tenant AND t.recipient=c.recipient AND t.tag=?))
"""


def save_segment(path, tenant, form, *, commercial=False):
    segment_id = customer.slug(form.get('id') or new_id('segment'))
    name = customer.nonempty(form.get('name', ''), 80)
    domain = form.get('domain', '').strip()
    if domain:
        domain = commercial_admin.domain(domain)
        if not commercial and not domain.endswith('.test'):
            raise ValueError('Use a synthetic recipient domain ending in .test.')
    list_id = form.get('list', '').strip() or None
    tag = form.get('tag', '').strip()
    if tag:
        tag = customer.slug(tag)
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if list_id and not db.execute('SELECT 1 FROM customer_lists WHERE tenant=? AND id=?', (tenant, list_id)).fetchone():
            raise ValueError('Contact list unavailable.')
        db.execute('''INSERT INTO suite_segments VALUES (?,?,?,?,?,?) ON CONFLICT(tenant,id) DO UPDATE
                      SET name=excluded.name,list=excluded.list,domain=excluded.domain,tag=excluded.tag''',
                   (tenant, segment_id, name, list_id, domain or None, tag or None))
        admin.audit(db, tenant, 'suite_segment_save', 'saved')


def segment_query(segment):
    return (segment['tenant'], segment['list'], segment['list'], segment['domain'], segment['domain'],
            segment['tag'], segment['tag'])


def update_tag(path, tenant, form, *, remove=False, commercial=False):
    address = customer.workspace_address(form.get('recipient', ''), commercial=commercial)
    tag = customer.slug(form.get('tag', '').strip())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM v18_consent WHERE tenant=? AND recipient=?', (tenant, address)).fetchone():
            raise ValueError('Contact unavailable.')
        if remove:
            changed = db.execute('DELETE FROM suite_contact_tags WHERE tenant=? AND recipient=? AND tag=?',
                                 (tenant, address, tag))
        else:
            changed = db.execute('INSERT OR IGNORE INTO suite_contact_tags VALUES (?,?,?)', (tenant, address, tag))
        if changed.rowcount:
            admin.audit(db, tenant, 'suite_contact_tag', 'removed' if remove else 'added')


def contact_page(path, tenant, query):
    search = query.get('q', [''])[0].strip().lower()[:100]
    consent = query.get('consent', [''])[0]
    if consent not in ('granted', 'withdrawn', 'suppressed'):
        consent = ''
    raw_page = query.get('page', ['1'])[0]
    page = max(int(raw_page), 1) if raw_page.isascii() and raw_page.isdigit() and len(raw_page) < 6 else 1
    size = 50
    subset = 'FROM v18_consent c WHERE c.tenant=?'
    params = [tenant]
    if search:
        subset += ' AND instr(c.recipient,?)>0'
        params.append(search)
    if consent:
        suppressed = '''EXISTS(SELECT 1 FROM suppressions s
                               WHERE s.tenant=c.tenant AND s.recipient=c.recipient)'''
        if consent == 'suppressed':
            subset += ' AND ' + suppressed
        else:
            subset += ' AND c.status=? AND NOT ' + suppressed
            params.append(consent)
    with closing(admin.connect(path)) as db:
        db.execute('BEGIN')
        count = db.execute('SELECT COUNT(*) ' + subset, params).fetchone()[0]
        pages = max(1, (count + size - 1) // size)
        page = min(page, pages)
        rows = db.execute('''WITH page_contacts AS (
                                 SELECT c.* ''' + subset + ''' ORDER BY c.recipient LIMIT ? OFFSET ?
                             )
                             SELECT c.*,s.recipient IS NOT NULL AS suppressed,
                              (SELECT first_name FROM suite_contact_profiles p
                               WHERE p.tenant=c.tenant AND p.recipient=c.recipient) AS first_name,
                              (SELECT GROUP_CONCAT(tag,', ') FROM suite_contact_tags t
                               WHERE t.tenant=c.tenant AND t.recipient=c.recipient) AS tags
                             FROM page_contacts c
                             LEFT JOIN suppressions s ON s.tenant=c.tenant AND s.recipient=c.recipient
                             ORDER BY c.recipient''', (*params, size, (page - 1) * size)).fetchall()
    return rows, {'q': search, 'consent': consent, 'page': page, 'pages': pages, 'count': count}


def segments(path, tenant):
    with closing(admin.connect(path)) as db:
        definitions = db.execute('SELECT * FROM suite_segments WHERE tenant=? ORDER BY name,id', (tenant,)).fetchall()
        return [dict(row) | {'eligible': db.execute('SELECT COUNT(*) ' + ELIGIBLE, segment_query(row)).fetchone()[0]}
                for row in definitions]


def draft_for_segment(path, tenant, form, *, commercial=False):
    segment_id = customer.slug(form.get('segment', ''))
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        segment = db.execute('SELECT * FROM suite_segments WHERE tenant=? AND id=?', (tenant, segment_id)).fetchone()
        if segment is None:
            raise ValueError('Segment unavailable.')
        rows = db.execute('SELECT c.recipient ' + ELIGIBLE + ' ORDER BY c.recipient LIMIT 76', segment_query(segment)).fetchall()
        addresses = [row['recipient'] for row in rows]
        if not 1 <= len(addresses) <= 75:
            raise ValueError('The segment needs 1–75 eligible recipients for this rehearsal.')
        campaign = customer.draft_campaign(db, tenant, form, segment_addresses=addresses, commercial=commercial)
        db.execute('INSERT INTO suite_campaign_segments VALUES (?,?,?,?)',
                   (tenant, campaign, segment_id, segment['name']))


def requires_review(db, tenant):
    row = db.execute('SELECT required FROM suite_campaign_policy WHERE tenant=?', (tenant,)).fetchone()
    return bool(row and row['required'])


def require_approval(db, tenant, campaign):
    review = db.execute('SELECT state FROM suite_campaign_reviews WHERE tenant=? AND campaign=?',
                        (tenant, campaign)).fetchone()
    if (review and review['state'] != 'approved') or (review is None and requires_review(db, tenant)):
        raise ValueError('This campaign needs platform approval before queueing.')


def review_event(db, tenant, campaign, actor, action, now, reason=None):
    db.execute('''INSERT INTO suite_campaign_history (tenant,campaign,actor,action,reason,recorded_at)
                  VALUES (?,?,?,?,?,?)''', (tenant, campaign, actor, action, reason, now))


def revise_draft(path, tenant, actor, form, *, commercial=False):
    campaign = form.get('id', '')
    sender = customer.workspace_address(form.get('sender', ''), commercial=commercial)
    name = customer.nonempty(form.get('name', ''), 80)
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('''SELECT state,sender,name,template,revision FROM customer_campaigns
                            WHERE tenant=? AND id=?''', (tenant, campaign)).fetchone()
        if not row or row['state'] not in ('draft', 'paused'):
            raise ValueError('Only a draft or paused campaign can be revised.')
        template, revision = customer.latest_template(db, tenant, form.get('template', ''))
        if (sender, name, template, revision) == (row['sender'], row['name'], row['template'], row['revision']):
            raise ValueError('Choose a different template revision, sender or name.')
        now = int(time.time())
        db.execute('''UPDATE customer_campaigns SET name=?,sender=?,template=?,revision=?,state='draft',
                      scheduled_at=NULL,recorded_at=? WHERE tenant=? AND id=?''',
                   (name, sender, template, revision, now, tenant, campaign))
        db.execute("""UPDATE suite_campaign_reviews SET state='changes',reviewed_by=NULL,reviewed_at=NULL,
                      reason=NULL WHERE tenant=? AND campaign=?""", (tenant, campaign))
        db.execute('DELETE FROM suite_schedules WHERE tenant=? AND campaign=?', (tenant, campaign))
        review_event(db, tenant, campaign, actor, 'Revised', now)
        admin.audit(db, tenant, 'suite_campaign_revised', 'draft')


def submit_review(path, tenant, campaign, actor):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT state FROM customer_campaigns WHERE tenant=? AND id=?', (tenant, campaign)).fetchone()
        if not row or row['state'] not in ('draft', 'paused'):
            raise ValueError('Only drafts and paused campaigns can be submitted for review.')
        prior = db.execute('SELECT state,reason FROM suite_campaign_reviews WHERE tenant=? AND campaign=?',
                           (tenant, campaign)).fetchone()
        if prior and prior['state'] == 'changes' and prior['reason']:
            raise ValueError('Save a revised draft or create a new campaign before requesting another review.')
        if prior and prior['state'] in ('pending', 'approved'):
            return
        now = int(time.time())
        db.execute('''INSERT INTO suite_campaign_reviews VALUES (?,?,'pending',?,?,NULL,NULL,NULL)
                      ON CONFLICT(tenant,campaign) DO UPDATE SET state='pending',submitted_by=excluded.submitted_by,
                         submitted_at=excluded.submitted_at,reviewed_by=NULL,reviewed_at=NULL,reason=NULL''',
                   (tenant, campaign, actor, now))
        review_event(db, tenant, campaign, actor, 'Requested', now)
        admin.audit(db, tenant, 'suite_campaign_review_requested', 'pending')


def decide_review(path, tenant, campaign, actor, decision, reason):
    if decision not in ('approved', 'changes'):
        raise ValueError('Choose a campaign review decision.')
    comment = reason.strip()
    if len(comment) > 280 or (decision == 'changes' and not comment):
        raise ValueError('Enter a reason of 1–280 characters for a change request.')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('''SELECT c.state,r.state AS review_state FROM customer_campaigns c
                            JOIN suite_campaign_reviews r ON r.tenant=c.tenant AND r.campaign=c.id
                            WHERE c.tenant=? AND c.id=?''', (tenant, campaign)).fetchone()
        if not row or row['state'] not in ('draft', 'paused', 'scheduled'):
            raise ValueError('This campaign is unavailable for review.')
        if row['review_state'] == decision:
            return
        if row['review_state'] != 'pending' and not (row['review_state'] == 'approved' and decision == 'changes'):
            raise ValueError('The owner must submit the campaign for review first.')
        now = int(time.time())
        db.execute('''UPDATE suite_campaign_reviews SET state=?,reviewed_by=?,reviewed_at=?,reason=?
                      WHERE tenant=? AND campaign=?''', (decision, actor, now, comment or None, tenant, campaign))
        if decision == 'changes' and row['state'] == 'scheduled':
            db.execute("UPDATE customer_campaigns SET state='paused',recorded_at=? WHERE tenant=? AND id=?", (now, tenant, campaign))
            db.execute('UPDATE suite_schedules SET reason=? WHERE tenant=? AND campaign=?',
                       ('Platform approval was withdrawn.', tenant, campaign))
        review_event(db, tenant, campaign, actor, 'Approved' if decision == 'approved' else 'Changes requested', now, comment or None)
        admin.audit(db, tenant, 'suite_campaign_review_decided', decision)


def set_policy(path, tenant, required):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('''INSERT INTO suite_campaign_policy VALUES (?,?) ON CONFLICT(tenant) DO UPDATE
                      SET required=excluded.required''', (tenant, int(required)))
        admin.audit(db, tenant, 'suite_campaign_policy', 'required' if required else 'optional')


def review_queue(path, tenant):
    with closing(admin.connect(path)) as db:
        required = requires_review(db, tenant)
        rows = db.execute('''SELECT r.*,c.name,c.sender,c.state AS campaign_state,t.subject,t.body,t.heading,t.button,t.id,t.revision
                             FROM suite_campaign_reviews r
                             JOIN customer_campaigns c ON c.tenant=r.tenant AND c.id=r.campaign
                             JOIN customer_templates t ON t.tenant=c.tenant AND t.id=c.template AND t.revision=c.revision
                             WHERE r.tenant=? ORDER BY r.submitted_at DESC,r.campaign LIMIT 100''', (tenant,)).fetchall()
        return required, [
            dict(row) | {'sample': suite_templates.render(db, tenant, row, suite_templates.SAMPLE, example=True),
                         'audience': [item[0] for item in db.execute('''
                SELECT recipient FROM customer_campaign_recipients WHERE tenant=? AND campaign=? ORDER BY recipient
            ''', (tenant, row['campaign']))], 'history': db.execute('''
                SELECT actor,action,reason,recorded_at FROM suite_campaign_history WHERE tenant=? AND campaign=?
                ORDER BY event DESC LIMIT 30
            ''', (tenant, row['campaign'])).fetchall()}
            for row in rows
        ]


def campaign_context(path, tenant):
    with closing(admin.connect(path)) as db:
        review = {row['campaign']: row for row in db.execute('SELECT * FROM suite_campaign_reviews WHERE tenant=?', (tenant,))}
        titles = {row['campaign']: row['label'] for row in db.execute('SELECT * FROM suite_campaign_segments WHERE tenant=?', (tenant,))}
        required = requires_review(db, tenant)
    return {'required': required, 'reviews': review, 'audiences': titles, 'segments': segments(path, tenant)}
