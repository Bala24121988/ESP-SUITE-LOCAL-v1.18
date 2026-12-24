"""Saved audience rules and campaign review for the integrated suite."""

from contextlib import closing
import csv
from datetime import datetime, timezone
from html.parser import HTMLParser
from io import StringIO
import re
import time

import customer
from model import admin, commercial_admin, new_id
import suite_engagement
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


IMPORT_LIMIT = 5000
IMPORT_TEXT = 400000  # matches the contacts textarea maxlength
IMPORT_BYTES = IMPORT_TEXT * 3 + 4096  # worst-case urlencoding plus the other fields
LAST_NAME_COLUMN = "ALTER TABLE suite_contact_profiles ADD COLUMN last_name TEXT NOT NULL DEFAULT ''"


def person_name(value, label):
    value = (value or '').strip()
    if len(value) > 80 or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f'Use a single-line {label} of at most 80 characters.')
    return value


def add_person(db, tenant, address, first, last, source, *, commercial):
    """Add or update one contact. Existing consent and its source are kept unless the contact had withdrawn."""
    row = db.execute('SELECT status FROM v18_consent WHERE tenant=? AND recipient=?', (tenant, address)).fetchone()
    if row is None or row['status'] != 'granted':
        customer.save_contact(db, tenant, {'recipient': address, 'status': 'granted', 'source': source},
                              commercial=commercial)
    if first or last:
        db.execute('''INSERT INTO suite_contact_profiles(tenant,recipient,first_name,last_name) VALUES (?,?,?,?)
                      ON CONFLICT(tenant,recipient) DO UPDATE SET
                      first_name=CASE WHEN excluded.first_name<>'' THEN excluded.first_name ELSE first_name END,
                      last_name=CASE WHEN excluded.last_name<>'' THEN excluded.last_name ELSE last_name END''',
                   (tenant, address, first, last))


def require_permission(form):
    if form.get('consent') != 'yes':
        raise ValueError('Confirm that these people agreed to receive email from you.')


LIST_FIELD = 'in-list-'
MAX_CONTACT_LISTS = 5


def chosen_lists(db, tenant, form):
    """Lists ticked in the Add contact dialog. Each checkbox has its own field name because forms reject repeated names."""
    chosen = sorted(name[len(LIST_FIELD):] for name, value in form.items() if name.startswith(LIST_FIELD) and value == 'yes')
    if len(chosen) > MAX_CONTACT_LISTS:
        raise ValueError(f'Choose up to {MAX_CONTACT_LISTS} lists at a time.')
    for ident in chosen:
        if not db.execute('SELECT 1 FROM customer_lists WHERE tenant=? AND id=?', (tenant, ident)).fetchone():
            raise ValueError('Contact list unavailable.')
    return chosen


def add_contact(path, tenant, form, *, commercial=False):
    require_permission(form)
    address = customer.workspace_address(form.get('recipient', ''), commercial=commercial)
    first = person_name(form.get('first_name'), 'first name')
    last = person_name(form.get('last_name'), 'last name')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        lists = chosen_lists(db, tenant, form)
        add_person(db, tenant, address, first, last, 'Added manually', commercial=commercial)
        db.executemany('INSERT OR IGNORE INTO customer_list_members VALUES (?,?,?)', ((tenant, ident, address) for ident in lists))
        admin.audit(db, tenant, 'suite_contact_added', 'complete')


def create_list(path, tenant, form):
    """Create an empty audience list. Its id comes from the name, so names stay unique within a workspace."""
    name = customer.nonempty(form.get('name', ''), 80)
    ident = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:40].strip('-')
    if len(ident) < 3:
        ident = new_id('list')[:48].lower()
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM customer_lists WHERE tenant=? AND (id=? OR lower(name)=lower(?))',
                      (tenant, ident, name)).fetchone():
            raise ValueError('A list with this name already exists.')
        db.execute('INSERT INTO customer_lists VALUES (?,?,?)', (tenant, customer.slug(ident), name))
        admin.audit(db, tenant, 'suite_list_created', 'complete')


HEADER_NAMES = {'email': 'email', 'email_address': 'email', 'e-mail': 'email', 'first_name': 'first_name',
                'firstname': 'first_name', 'first': 'first_name', 'last_name': 'last_name', 'lastname': 'last_name',
                'last': 'last_name', 'surname': 'last_name'}


def pasted_rows(text):
    """Read pasted CSV or spreadsheet rows (tab-separated). A header row is optional."""
    lines = [line for line in text.replace('\r\n', '\n').replace('\r', '\n').split('\n') if line.strip()]
    if not lines:
        raise ValueError('Paste at least one contact.')
    delimiter = '\t' if '\t' in lines[0] else ';' if ';' in lines[0] and ',' not in lines[0] else ','
    try:
        table = list(csv.reader(lines, delimiter=delimiter, strict=True))
    except csv.Error as error:
        raise ValueError('The pasted contacts could not be read.') from error
    first = [cell.strip() for cell in table[0]]
    if any('@' in cell for cell in first):
        columns = ['email', 'first_name', 'last_name']
        body = table
        start = 1
    else:
        columns = [HEADER_NAMES.get(cell.lower().replace(' ', '_')) for cell in first]
        if 'email' not in columns:
            raise ValueError('Add an Email column, or paste rows that start with the email address.')
        body = table[1:]
        start = 2
    for number, cells in enumerate(body, start):
        row = {}
        for name, cell in zip(columns, cells):
            if name and name not in row:
                row[name] = cell.strip()
        yield number, row


def import_people(path, tenant, form, *, commercial=False):
    """Import pasted contacts. The original email,status,source format keeps its exact behaviour."""
    text = form.get('csv', '').lstrip('\ufeff')
    header = text.lstrip().split('\n', 1)[0].strip().lower().replace(' ', '')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if header == 'email,status,source':
            return customer.import_contacts(db, tenant, form, commercial=commercial)
        require_permission(form)
        people = {}
        for number, row in pasted_rows(text):
            if not row.get('email'):
                raise ValueError(f'Row {number} has no email address.')
            try:
                address = customer.workspace_address(row['email'], commercial=commercial)
            except ValueError as error:
                raise ValueError(f'Row {number}: {error}') from error
            if address in people:
                raise ValueError(f'Row {number}: {address} appears more than once.')
            people[address] = (person_name(row.get('first_name'), 'first name'),
                               person_name(row.get('last_name'), 'last name'))
            if len(people) > IMPORT_LIMIT:
                raise ValueError(f'Import at most {IMPORT_LIMIT} contacts at a time.')
        if not people:
            raise ValueError('Paste at least one contact.')
        existing = form.get('existing_list', '')
        if existing:
            list_id = customer.slug(existing)
            found = db.execute('SELECT name FROM customer_lists WHERE tenant=? AND id=?', (tenant, list_id)).fetchone()
            if found is None:
                raise ValueError('Contact list unavailable.')
            label = found['name']
        else:
            list_id = customer.slug(new_id('list'))
            label = form.get('name', '').strip()[:80] or 'Import ' + datetime.now(timezone.utc).strftime('%d %b %Y %H:%M')
        for address, (first, last) in people.items():
            try:
                add_person(db, tenant, address, first, last, 'CSV import', commercial=commercial)
            except ValueError as error:
                raise ValueError(f'{address}: {error}') from error
        db.execute('''INSERT INTO customer_lists VALUES (?,?,?) ON CONFLICT(tenant,id) DO UPDATE SET name=excluded.name''',
                   (tenant, list_id, label))
        db.executemany('INSERT OR IGNORE INTO customer_list_members VALUES (?,?,?)',
                       ((tenant, list_id, address) for address in sorted(people)))
        admin.audit(db, tenant, 'preview-list-import', 'complete')
    return None


SAMPLE_CSV = 'email,first_name,last_name\r\nalex@example.com,Alex,Morgan\r\nsam@example.com,Sam,Lee\r\n'


def spreadsheet_safe(value):
    """Prefix cells that spreadsheet programs would run as formulas."""
    value = '' if value is None else str(value)
    return "'" + value if value[:1] in ('=', '+', '-', '@', '\t', '\r') else value


def export_contacts(path, tenant):
    content = StringIO(newline='')
    writer = csv.writer(content)
    writer.writerow(('email', 'first_name', 'last_name', 'status', 'source', 'updated_utc', 'tags'))
    with closing(admin.connect(path)) as db:
        rows = db.execute('''SELECT c.recipient,c.status,c.source,c.updated_at,
                                 p.first_name,p.last_name,s.recipient IS NOT NULL AS suppressed,
                                 (SELECT GROUP_CONCAT(tag,' ') FROM suite_contact_tags t
                                  WHERE t.tenant=c.tenant AND t.recipient=c.recipient) AS tags
                              FROM v18_consent c
                              LEFT JOIN suite_contact_profiles p ON p.tenant=c.tenant AND p.recipient=c.recipient
                              LEFT JOIN suppressions s ON s.tenant=c.tenant AND s.recipient=c.recipient
                              WHERE c.tenant=? ORDER BY c.recipient''', (tenant,))
        for row in rows:
            updated = datetime.fromtimestamp(row['updated_at'], timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            writer.writerow([spreadsheet_safe(value) for value in (
                row['recipient'], row['first_name'], row['last_name'], 'suppressed' if row['suppressed'] else row['status'],
                row['source'], updated, row['tags'])])
    return content.getvalue()


def contact_page(path, tenant, query):
    search = query.get('q', [''])[0].strip().lower()[:100]
    consent = query.get('consent', [''])[0]
    if consent not in ('granted', 'withdrawn', 'suppressed'):
        consent = ''
    chosen = query.get('list', [''])[0][:48]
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
        if chosen and db.execute('SELECT 1 FROM customer_lists WHERE tenant=? AND id=?', (tenant, chosen)).fetchone():
            subset += ' AND EXISTS(SELECT 1 FROM customer_list_members m WHERE m.tenant=c.tenant AND m.recipient=c.recipient AND m.list=?)'
            params.append(chosen)
        else:
            chosen = ''
        count = db.execute('SELECT COUNT(*) ' + subset, params).fetchone()[0]
        totals = db.execute('''SELECT COUNT(*) AS total,
                                      COALESCE(SUM(s.recipient IS NOT NULL),0) AS suppressed,
                                      COALESCE(SUM(s.recipient IS NULL AND c.status='granted'),0) AS granted,
                                      COALESCE(SUM(s.recipient IS NULL AND c.status='withdrawn'),0) AS withdrawn
                               FROM v18_consent c LEFT JOIN suppressions s ON s.tenant=c.tenant AND s.recipient=c.recipient
                               WHERE c.tenant=?''', (tenant,)).fetchone()
        pages = max(1, (count + size - 1) // size)
        page = min(page, pages)
        rows = db.execute('''WITH page_contacts AS (
                                 SELECT c.* ''' + subset + ''' ORDER BY c.recipient LIMIT ? OFFSET ?
                             )
                             SELECT c.*,s.recipient IS NOT NULL AS suppressed,
                              (SELECT first_name FROM suite_contact_profiles p
                               WHERE p.tenant=c.tenant AND p.recipient=c.recipient) AS first_name,
                              (SELECT last_name FROM suite_contact_profiles p
                               WHERE p.tenant=c.tenant AND p.recipient=c.recipient) AS last_name,
                              (SELECT GROUP_CONCAT(tag,', ') FROM suite_contact_tags t
                               WHERE t.tenant=c.tenant AND t.recipient=c.recipient) AS tags,
                              (SELECT json_group_array(l.name) FROM customer_list_members m JOIN customer_lists l
                               ON l.tenant=m.tenant AND l.id=m.list WHERE m.tenant=c.tenant AND m.recipient=c.recipient) AS lists
                             FROM page_contacts c
                             LEFT JOIN suppressions s ON s.tenant=c.tenant AND s.recipient=c.recipient
                             ORDER BY c.recipient''', (*params, size, (page - 1) * size)).fetchall()
    return rows, {'q': search, 'consent': consent, 'list': chosen, 'page': page, 'pages': pages, 'count': count,
                  'stats': dict(totals)}


def segments(path, tenant):
    with closing(admin.connect(path)) as db:
        definitions = db.execute('SELECT * FROM suite_segments WHERE tenant=? ORDER BY name,id', (tenant,)).fetchall()
        return [dict(row) | {'eligible': db.execute('SELECT COUNT(*) ' + ELIGIBLE, segment_query(row)).fetchone()[0]}
                for row in definitions]


def draft_for_segment(db, tenant, form, *, commercial=False):
    segment_id = customer.slug(form.get('segment', ''))
    segment = db.execute('SELECT * FROM suite_segments WHERE tenant=? AND id=?', (tenant, segment_id)).fetchone()
    if segment is None:
        raise ValueError('Segment unavailable.')
    rows = db.execute('SELECT c.recipient ' + ELIGIBLE + ' ORDER BY c.recipient LIMIT ?',
                      (*segment_query(segment), customer.audience_limit(commercial) + 1)).fetchall()
    addresses = [row['recipient'] for row in rows]
    customer.check_audience(len(addresses), commercial, 'segment')
    campaign = customer.draft_campaign(db, tenant, form, segment_addresses=addresses, commercial=commercial)
    db.execute('INSERT INTO suite_campaign_segments VALUES (?,?,?,?)',
               (tenant, campaign, segment_id, segment['name']))
    return campaign


def save_draft(path, tenant, actor, form, *, commercial=False, unsubscribe_origin=None):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        create = draft_for_segment if form.get('segment') else customer.draft_campaign
        campaign = create(db, tenant, form, commercial=commercial)
        suite_engagement.save_options(db, tenant, campaign, form)
        if not commercial and requires_review(db, tenant):
            rule = reusable_rule(db, tenant, campaign, unsubscribe_origin=unsubscribe_origin)
            if rule:
                record_submission(db, tenant, campaign, actor, rule)


def duplicate_draft(path, tenant, actor, form, *, commercial=False, unsubscribe_origin=None):
    """Start a new draft from an existing campaign. The audience, sender and consent are checked again as for any draft."""
    with closing(admin.connect(path)) as db:
        row = db.execute('SELECT name,template,sender,recipient,list FROM customer_campaigns WHERE tenant=? AND id=?',
                         (tenant, form.get('id', ''))).fetchone()
        segment = db.execute('SELECT segment FROM suite_campaign_segments WHERE tenant=? AND campaign=?',
                             (tenant, form.get('id', ''))).fetchone()
        chosen = suite_engagement.options(db, tenant, form.get('id', ''))
    if row is None:
        raise ValueError('Campaign unavailable.')
    copy = {'name': ('Copy of ' + row['name'])[:80], 'template': row['template'], 'sender': row['sender'],
            'subject': chosen['subject'] or '', 'tracking': suite_engagement.tracking_choice(chosen)}
    if segment:
        copy['segment'] = segment['segment']
    elif row['list']:
        copy['list'] = row['list']
    else:
        copy['recipient'] = row['recipient']
    save_draft(path, tenant, actor, copy, commercial=commercial, unsubscribe_origin=unsubscribe_origin)


def resend_draft(path, tenant, actor, form, *, commercial=False, unsubscribe_origin=None):
    """Create a draft of an existing campaign for a new audience: one address, a list or a segment. Returns its id."""
    with closing(admin.connect(path)) as db:
        row = db.execute('SELECT name,template,sender FROM customer_campaigns WHERE tenant=? AND id=?',
                         (tenant, form.get('id', ''))).fetchone()
        hidden = row is not None and campaign_deleted(db, tenant, form.get('id', ''))
        chosen = suite_engagement.options(db, tenant, form.get('id', ''))
    if row is None or hidden:
        raise ValueError('Campaign unavailable.')
    mode = form.get('audience_mode', 'person')
    key = {'person': 'recipient', 'list': 'list', 'segment': 'segment'}.get(mode)
    value = form.get(key, '').strip() if key else ''
    if not value:
        raise ValueError('Choose who should receive this email: an address, a list or a segment.')
    ident = new_id('campaign')
    copy = {'id': ident, 'name': ('Resend of ' + row['name'])[:80], 'template': row['template'], 'sender': row['sender'], key: value,
            'subject': chosen['subject'] or '', 'tracking': suite_engagement.tracking_choice(chosen)}
    save_draft(path, tenant, actor, copy, commercial=commercial, unsubscribe_origin=unsubscribe_origin)
    return ident


DELETED = 'Deleted'


def campaign_deleted(db, tenant, campaign):
    return db.execute('SELECT 1 FROM suite_campaign_history WHERE tenant=? AND campaign=? AND action=?',
                      (tenant, campaign, DELETED)).fetchone() is not None


def deleted_campaigns(db, tenant):
    return {row[0] for row in db.execute('SELECT DISTINCT campaign FROM suite_campaign_history WHERE tenant=? AND action=?',
                                         (tenant, DELETED))}


def delete_campaign(path, tenant, actor, form):
    """Remove a campaign from the list. Unsent campaigns are cancelled first; delivery and audit history is kept."""
    campaign = form.get('id', '')
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT state FROM customer_campaigns WHERE tenant=? AND id=?', (tenant, campaign)).fetchone()
        if row is None or campaign_deleted(db, tenant, campaign):
            raise ValueError('Campaign unavailable.')
        if row['state'] in ('draft', 'paused', 'scheduled'):
            db.execute("UPDATE customer_campaigns SET state='cancelled',recorded_at=? WHERE tenant=? AND id=?",
                       (now, tenant, campaign))
            db.execute('DELETE FROM suite_schedules WHERE tenant=? AND campaign=?', (tenant, campaign))
        review_event(db, tenant, campaign, actor, DELETED, now, 'Removed from the campaign list')
        admin.audit(db, tenant, 'suite_campaign_deleted', 'deleted')


def rename_campaign(path, tenant, form):
    """Change the internal campaign name only. Content, audience, schedule and review state are untouched."""
    name = customer.nonempty(form.get('name', ''), 80)
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('UPDATE customer_campaigns SET name=? WHERE tenant=? AND id=?',
                          (name, tenant, form.get('id', ''))).rowcount:
            raise ValueError('Campaign unavailable.')
        admin.audit(db, tenant, 'suite_campaign_renamed', 'updated')


def requires_review(db, tenant):
    row = db.execute('SELECT required FROM suite_campaign_policy WHERE tenant=?', (tenant,)).fetchone()
    return bool(row and row['required'])


REUSE_GRANT = 'Approved for template reuse'
AUTO_REASON = 'Approved using reviewed template rule '
WAIT_REASON = 'Automatic review after 15 minutes. Template rule '
REVIEW_DELAY = 15 * 60
REUSE_DAYS = 30
MANUAL_REASON = ('Individual review required. No current reusable approval covers this sender, '
                 'template revision, audience and consent on this portal.')


class OptOutLinks(HTMLParser):
    """Collect visible text of HTTPS links in the suite's generated HTML."""

    def __init__(self):
        super().__init__()
        self.label = None
        self.labels = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.label = [] if (dict(attrs).get('href') or '').startswith('https://') else None

    def handle_data(self, data):
        if self.label is not None:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == 'a' and self.label is not None:
            self.labels.append(''.join(self.label))
            self.label = None


def check_reusable_template(db, tenant, campaign):
    row = db.execute("""SELECT t.* FROM customer_campaigns c JOIN customer_templates t
        ON t.tenant=c.tenant AND t.id=c.template AND t.revision=c.revision WHERE c.tenant=? AND c.id=?""",
        (tenant, campaign)).fetchone()
    subject, plain, html = suite_templates.render(db, tenant, row, suite_templates.SAMPLE, example=True)
    if re.match(r'^\s*(re|fw|fwd)\s*:', subject, re.I):
        raise ValueError('Reply and forward subjects require individual review.')
    label = r'\b(?:unsubscribe|opt[ -]out)\b'
    if not re.search(label + r'[^\n]{0,80}\s*https://[^\s<>]+', plain, re.I):
        raise ValueError('Reusable templates need a labeled HTTPS unsubscribe link in the text version.')
    if html:
        links = OptOutLinks()
        links.feed(html)
        if not any(re.search(label, text, re.I) for text in links.labels):
            raise ValueError('Reusable HTML templates need a visible HTTPS unsubscribe link labeled Unsubscribe or Opt out.')


def reusable_rule(db, tenant, campaign, event=None, *, unsubscribe_origin=None):
    """Match the latest explicit human grant against the immutable revision and audience."""
    return db.execute("""
        SELECT h.event FROM customer_campaigns c
        JOIN customer_campaigns origin ON origin.tenant=c.tenant AND origin.template=c.template
            AND origin.revision=c.revision AND origin.sender=c.sender AND origin.id<>c.id
        JOIN suite_campaign_history h ON h.tenant=c.tenant AND h.campaign=origin.id
        JOIN staff reviewer ON reviewer.id=h.actor AND reviewer.active=1 AND reviewer.role='admin' AND reviewer.surface='platform'
        JOIN v18_tenants t ON t.id=c.tenant AND t.active=1
        JOIN v18_domains d ON d.tenant=t.id AND d.domain=substr(c.sender,instr(c.sender,'@')+1)
            AND d.active=1 AND d.verified_at IS NOT NULL
        WHERE c.tenant=? AND c.id=? AND h.action=? AND (? IS NULL OR h.event=?)
          AND h.recorded_at>=?
          AND COALESCE((SELECT subject FROM suite_campaign_options o WHERE o.tenant=c.tenant AND o.campaign=c.id),'')
            = COALESCE((SELECT subject FROM suite_campaign_options o WHERE o.tenant=origin.tenant AND o.campaign=origin.id),'')
          AND (? OR (c.sender LIKE '%.test' AND NOT EXISTS (
              SELECT 1 FROM customer_campaign_recipients WHERE tenant=c.tenant AND campaign=c.id AND recipient NOT LIKE '%.test')))
          AND h.event=(SELECT MAX(event) FROM suite_campaign_history WHERE tenant=h.tenant AND campaign=h.campaign
                       AND action NOT GLOB 'Send: *')
          AND EXISTS(SELECT 1 FROM customer_campaign_recipients WHERE tenant=c.tenant AND campaign=c.id)
          AND NOT EXISTS (
            SELECT 1 FROM customer_campaign_recipients r
            LEFT JOIN customer_campaign_recipients old ON old.tenant=r.tenant AND old.campaign=origin.id
                AND old.recipient=r.recipient
            LEFT JOIN v18_consent opt ON opt.tenant=r.tenant AND opt.recipient=r.recipient
            LEFT JOIN suppressions s ON s.tenant=r.tenant AND s.recipient=r.recipient
            WHERE r.tenant=c.tenant AND r.campaign=c.id AND
                (old.recipient IS NULL OR opt.status IS NOT 'granted' OR trim(coalesce(opt.source,''))=''
                 OR opt.updated_at>h.recorded_at OR s.recipient IS NOT NULL))
        ORDER BY h.event DESC LIMIT 1""", (tenant, campaign, REUSE_GRANT, event, event,
            int(time.time()) - REUSE_DAYS * 86400, bool(unsubscribe_origin))).fetchone()


def require_approval(db, tenant, campaign, *, unsubscribe_origin=None, automatic_actor=None):
    review = db.execute('SELECT state,reason,reviewed_by FROM suite_campaign_reviews WHERE tenant=? AND campaign=?',
                        (tenant, campaign)).fetchone()
    if automatic_actor is not None:
        if review and review['state'] == 'changes' and review['reason']:
            raise ValueError('Revise the rejected campaign before sending.')
        if review and review['state'] == 'approved':
            return
        # The transport requires a decision row. Commit it only with a successful
        # schedule or reservation, and leave reviewed_by empty for system decisions.
        if not db.execute("""SELECT 1 FROM customer_campaigns WHERE tenant=? AND id=?
                             AND state IN ('draft','paused','scheduled')""", (tenant, campaign)).fetchone():
            raise ValueError('Campaign unavailable.')
        now = int(time.time())
        db.execute("""INSERT INTO suite_campaign_reviews
                      (tenant,campaign,state,submitted_by,submitted_at,reviewed_by,reviewed_at,reason)
                      VALUES (?,?,'approved',?,?,NULL,?,NULL)
                      ON CONFLICT(tenant,campaign) DO UPDATE SET state='approved',reviewed_by=NULL,
                      reviewed_at=excluded.reviewed_at,reason=NULL""",
                   (tenant, campaign, automatic_actor, now, now))
        review_event(db, tenant, campaign, automatic_actor, 'Automatic approval', now)
        admin.audit(db, tenant, 'suite_campaign_automatic_review', 'approved')
        return
    if review and review['state'] == 'approved' and review['reviewed_by'] is None:
        event = (review['reason'] or '').removeprefix(AUTO_REASON)
        if not reusable_rule(db, tenant, campaign, event, unsubscribe_origin=unsubscribe_origin):
            raise ValueError('Template approval needs rechecking. Request approval again.')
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
        if commercial and row['state'] == 'paused':
            preserve_pause(db, tenant, campaign)
        template, revision = customer.latest_template(db, tenant, form.get('template', ''))
        before = suite_engagement.options(db, tenant, campaign)
        if 'subject' in form or 'tracking' in form:
            suite_engagement.save_options(db, tenant, campaign, {
                'subject': form.get('subject', before['subject'] or ''),
                'tracking': form.get('tracking', suite_engagement.tracking_choice(before))})
        after = suite_engagement.options(db, tenant, campaign)
        if (sender, name, template, revision) == (row['sender'], row['name'], row['template'], row['revision']) and before == after:
            raise ValueError('Change the name, sender, email, subject or tracking before saving.')
        now = int(time.time())
        db.execute('''UPDATE customer_campaigns SET name=?,sender=?,template=?,revision=?,state='draft',
                      scheduled_at=NULL,recorded_at=? WHERE tenant=? AND id=?''',
                   (name, sender, template, revision, now, tenant, campaign))
        db.execute("""UPDATE suite_campaign_reviews SET state='changes',reviewed_by=NULL,reviewed_at=NULL,
                      reason=NULL WHERE tenant=? AND campaign=?""", (tenant, campaign))
        db.execute('DELETE FROM suite_schedules WHERE tenant=? AND campaign=?', (tenant, campaign))
        review_event(db, tenant, campaign, actor, 'Revised', now)
        admin.audit(db, tenant, 'suite_campaign_revised', 'draft')


def submit_review(path, tenant, campaign, actor, *, unsubscribe_origin=None):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT state FROM customer_campaigns WHERE tenant=? AND id=?', (tenant, campaign)).fetchone()
        if not row or row['state'] not in ('draft', 'paused'):
            raise ValueError('Only drafts and paused campaigns can be submitted for review.')
        prior = db.execute('SELECT state,reason,reviewed_by FROM suite_campaign_reviews WHERE tenant=? AND campaign=?',
                           (tenant, campaign)).fetchone()
        if prior and prior['state'] == 'changes' and prior['reason']:
            raise ValueError('Save a revised draft or create a new campaign before requesting another review.')
        if prior and prior['state'] == 'approved' and prior['reviewed_by'] is not None:
            return
        rule = reusable_rule(db, tenant, campaign, unsubscribe_origin=unsubscribe_origin)
        if db.execute("SELECT 1 FROM suite_campaign_history WHERE tenant=? AND campaign=? AND action='Changes requested'",
                      (tenant, campaign)).fetchone():
            rule = None
        if rule and prior and prior['state'] == 'approved' and prior['reason'] == AUTO_REASON + str(rule['event']):
            return
        reason = WAIT_REASON + str(rule['event']) if rule else MANUAL_REASON
        if prior and prior['state'] == 'pending' and prior['reason'] == reason:
            return
        record_submission(db, tenant, campaign, actor, rule)


def record_submission(db, tenant, campaign, actor, rule):
    now = int(time.time())
    reason = WAIT_REASON + str(rule['event']) if rule else MANUAL_REASON
    db.execute('''INSERT INTO suite_campaign_reviews VALUES (?,?,?,?,?,NULL,?,?)
                      ON CONFLICT(tenant,campaign) DO UPDATE SET state=excluded.state,submitted_by=excluded.submitted_by,
                         submitted_at=excluded.submitted_at,reviewed_by=NULL,reviewed_at=excluded.reviewed_at,reason=excluded.reason''',
                   (tenant, campaign, 'pending', actor, now, None, reason))
    review_event(db, tenant, campaign, actor, 'Automatic review scheduled' if rule else 'Requested', now, reason)
    admin.audit(db, tenant, 'suite_campaign_review_requested', 'pending')


def process_template_reviews(path, now, *, unsubscribe_origin=None):
    due = """SELECT r.* FROM suite_campaign_reviews r JOIN customer_campaigns c
             ON c.tenant=r.tenant AND c.id=r.campaign
             WHERE r.state='pending' AND r.submitted_at<=? AND r.reason LIKE ?
             AND c.state IN ('draft','paused') ORDER BY r.submitted_at,r.tenant,r.campaign LIMIT 32"""
    args = (now - REVIEW_DELAY, WAIT_REASON + '%')
    with closing(admin.connect(path)) as db, db:
        if not db.execute(due, args).fetchone():
            return
        db.execute('BEGIN IMMEDIATE')
        for row in db.execute(due, args).fetchall():
            tenant, campaign = row['tenant'], row['campaign']
            event = row['reason'].removeprefix(WAIT_REASON)
            rule = reusable_rule(db, tenant, campaign, event, unsubscribe_origin=unsubscribe_origin)
            state = 'approved' if rule else 'pending'
            reason = AUTO_REASON + event if rule else MANUAL_REASON
            db.execute("""UPDATE suite_campaign_reviews SET state=?,reason=?,reviewed_at=?
                          WHERE tenant=? AND campaign=?""", (state, reason, now if rule else None, tenant, campaign))
            review_event(db, tenant, campaign, row['submitted_by'],
                         'Matched template rule' if rule else 'Automatic review referred', now, reason)
            admin.audit(db, tenant, 'suite_campaign_timed_review', state)


def decide_review(path, tenant, campaign, actor, decision, reason, *, reuse=False):
    if decision not in ('approved', 'changes'):
        raise ValueError('Choose a campaign review decision.')
    comment = reason.strip()
    if len(comment) > 280:
        raise ValueError('Review comments must be 280 characters or fewer.')
    if decision == 'changes' and not comment:
        # A null reason marks a revised draft that can be submitted again.
        comment = 'Revise the draft or create a new campaign before resubmitting.'
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('''SELECT c.state,r.state AS review_state,r.reason FROM customer_campaigns c
                            JOIN suite_campaign_reviews r ON r.tenant=c.tenant AND r.campaign=c.id
                            WHERE c.tenant=? AND c.id=?''', (tenant, campaign)).fetchone()
        if not row or row['state'] not in ('draft', 'paused', 'scheduled'):
            raise ValueError('This campaign is unavailable for review.')
        if row['review_state'] == decision:
            return
        if decision == 'approved' and (row['reason'] or '').startswith(WAIT_REASON):
            raise ValueError('Automatic review is scheduled. The campaign must finish its 15-minute check.')
        if row['review_state'] != 'pending' and not (row['review_state'] == 'approved' and decision == 'changes'):
            raise ValueError('The owner must submit the campaign for review first.')
        if reuse and decision == 'approved':
            check_reusable_template(db, tenant, campaign)
            if len(comment) < 10:
                raise ValueError('Record the reviewed markets, sending purpose and consent evidence reference before allowing reuse.')
        now = int(time.time())
        db.execute('''UPDATE suite_campaign_reviews SET state=?,reviewed_by=?,reviewed_at=?,reason=?
                      WHERE tenant=? AND campaign=?''', (decision, actor, now, comment or None, tenant, campaign))
        if decision == 'changes' and row['state'] == 'scheduled':
            db.execute("UPDATE customer_campaigns SET state='paused',recorded_at=? WHERE tenant=? AND id=?", (now, tenant, campaign))
            db.execute('UPDATE suite_schedules SET reason=? WHERE tenant=? AND campaign=?',
                       ('Platform approval was withdrawn.', tenant, campaign))
        action = 'Approved' if decision == 'approved' else 'Changes requested'
        if decision == 'approved' and reuse:
            action = REUSE_GRANT
        review_event(db, tenant, campaign, actor, action, now, comment or None)
        admin.audit(db, tenant, 'suite_campaign_review_decided', decision)


def revoke_reuse(path, tenant, campaign, actor):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("""SELECT action FROM suite_campaign_history WHERE tenant=? AND campaign=?
                            AND action NOT GLOB 'Send: *' ORDER BY event DESC LIMIT 1""",
                         (tenant, campaign)).fetchone()
        if row and row['action'] == REUSE_GRANT:
            review_event(db, tenant, campaign, actor, 'Template reuse withdrawn', int(time.time()))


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
                         'timed': row['state'] == 'pending' and (row['reason'] or '').startswith(WAIT_REASON),
                         'audience': [item[0] for item in db.execute('''
                SELECT recipient FROM customer_campaign_recipients WHERE tenant=? AND campaign=? ORDER BY recipient
            ''', (tenant, row['campaign']))], 'history': db.execute('''
                SELECT actor,action,reason,recorded_at FROM suite_campaign_history WHERE tenant=? AND campaign=?
                AND action NOT GLOB 'Send: *' ORDER BY event DESC LIMIT 30
            ''', (tenant, row['campaign'])).fetchall()}
            for row in rows
        ]


def send_reason(error):
    # Only customer-facing diagnostics belong in persistent history. Never copy
    # arbitrary exception text, credentials, message content or provider replies.
    message = str(error)
    hints = {
        'Sender domain not verified': 'Sender domain not verified. Change the sender in Revise draft or verify its domain in Sending.',
        'Recipient consent missing': 'Recipient consent missing. Check the audience in Contacts.',
        'Recipient suppressed': 'Recipient suppressed. Check unsubscribe and suppression status in Contacts.',
        'The workspace or scheduled API key is inactive.': 'Scheduling access is inactive. Check workspace access before rescheduling.',
        'The owner’s scheduling authorization changed.': 'Scheduling authorization changed. Sign in again and reschedule.',
        'rpm quota exceeded': 'Per-minute sending limit reached. Try again later.',
        'Invalid message size': 'The message is empty or exceeds 1 MB. Check the template and embedded images.',
        'Invalid mailbox': 'Check the sender and recipient email addresses.',
    }
    if message in hints:
        return hints[message]
    if message in {
        'No recipients remain after unsubscribes.', 'This workspace has reached its plan allowance for the last 30 days.',
        'An approved workspace is required.', 'hourly quota exceeded', 'daily quota exceeded', 'monthly quota exceeded',
        'Choose a valid date, time and time zone.', 'Choose a future date and time in the selected time zone.',
        'That time is skipped by a clock change. Choose a different time.',
        'That local time occurs twice. Select UTC and enter the intended UTC time.',
        'Revise the rejected campaign before sending.', 'This campaign is armed for automatic queueing.',
        'Campaign status changed. Refresh the campaign list.', 'This campaign cannot be scheduled.',
        'This request ID already has different content.', 'Malformed message', 'Use a single-line subject.',
        'Missing or duplicate address header', 'Envelope/header mismatch', 'Unsupported address header',
        'Scanner did not approve message', 'Scanner unavailable',
    }:
        return message
    return 'Campaign could not be queued. Check the sender, template and audience or contact support with the attempt time.'


def send_event(db, tenant, campaign, actor, action, stamp, error=None):
    review_event(db, tenant, campaign, actor, 'Send: ' + action, stamp,
                 send_reason(error) if error is not None else None)


def preserve_pause(db, tenant, campaign):
    """Keep a pre-logging failure before its schedule is replaced or removed."""
    row = db.execute("""SELECT s.reason,s.actor,c.recorded_at FROM suite_schedules s
                        JOIN customer_campaigns c ON c.tenant=s.tenant AND c.id=s.campaign
                        WHERE s.tenant=? AND s.campaign=? AND s.reason IS NOT NULL
                        AND NOT EXISTS (SELECT 1 FROM suite_campaign_history h
                            WHERE h.tenant=s.tenant AND h.campaign=s.campaign
                            AND h.action='Send: Scheduled send failed' AND h.recorded_at=c.recorded_at)""",
                     (tenant, campaign)).fetchone()
    if row:
        send_event(db, tenant, campaign, row['actor'], 'Scheduled send failed', row['recorded_at'], row['reason'])


def campaign_logs(db, tenant):
    logs = {}
    for row in db.execute("""
        SELECT * FROM (
            SELECT campaign, action, reason, recorded_at, event,
                   row_number() OVER (PARTITION BY campaign ORDER BY recorded_at DESC,event DESC) AS position
            FROM suite_campaign_history WHERE tenant=? AND action GLOB 'Send: *'
        ) WHERE position<=20 ORDER BY recorded_at DESC,event DESC
    """, (tenant,)):
        logs.setdefault(row['campaign'], []).append(
            (row['recorded_at'], row['action'][6:], row['reason']))
    # Older installations kept only the current pause reason.
    for row in db.execute("""SELECT c.id,c.recorded_at,s.reason FROM customer_campaigns c
                            JOIN suite_schedules s ON s.tenant=c.tenant AND s.campaign=c.id
                            WHERE c.tenant=? AND c.state='paused' AND s.reason IS NOT NULL""", (tenant,)):
        if len(logs.get(row['id'], ())) < 20 and not any(event[1] == 'Scheduled send failed' for event in logs.get(row['id'], ())):
            logs.setdefault(row['id'], []).append((row['recorded_at'], 'Scheduled send failed', send_reason(row['reason'])))
    return logs


def delivery_counts(db, tenant):
    counts = {}
    for row in db.execute("""
        SELECT r.campaign, CASE WHEN s.state IN ('failed','delivered') THEN s.state ELSE d.state END AS outcome,
               count(*) AS total, sum(d.attempts) AS attempts,
               CASE WHEN d.last_error='Interrupted dispatch; reconciliation required' THEN 'Interrupted dispatch'
                    WHEN d.last_error='postal outcome unknown' THEN 'Postal outcome unknown' END AS diagnostic
        FROM customer_campaign_recipients r
        JOIN v18_submissions s ON s.id=r.submission AND s.tenant=r.tenant AND s.recipient=r.recipient
        JOIN v18_dispatch d ON d.submission=s.id
        WHERE r.tenant=? GROUP BY r.campaign,outcome,diagnostic ORDER BY r.campaign,outcome
    """, (tenant,)):
        counts.setdefault(row['campaign'], []).append(row)
    return counts


def sender_choices(db, tenant):
    """Sender suggestions on domains that pass the send-time check: recent senders first, then common addresses."""
    domains = [row[0] for row in db.execute("""SELECT domain FROM v18_domains WHERE tenant=? AND active=1
                                               AND verified_at IS NOT NULL ORDER BY domain""", (tenant,))]
    recent = db.execute("""SELECT sender FROM (
                               SELECT sender, MAX(recorded_at) AS last FROM customer_campaigns WHERE tenant=? GROUP BY sender
                               UNION ALL SELECT sender, 0 FROM customer_workflows WHERE tenant=?)
                           GROUP BY sender ORDER BY MAX(last) DESC, sender LIMIT 24""", (tenant, tenant))
    senders = [row[0] for row in recent if row[0].rsplit('@', 1)[-1] in domains][:12]
    common = [f'{local}@{domain}' for domain in domains for local in ('hello', 'news', 'team')]
    return {'domains': domains, 'senders': senders,
            'suggestions': (senders + [address for address in common if address not in senders])[:24]}


def campaign_context(path, tenant, *, commercial=False):
    with closing(admin.connect(path)) as db:
        review = {row['campaign']: row for row in db.execute('SELECT * FROM suite_campaign_reviews WHERE tenant=?', (tenant,))}
        titles = {row['campaign']: row['label'] for row in db.execute('SELECT * FROM suite_campaign_segments WHERE tenant=?', (tenant,))}
        required = requires_review(db, tenant)
        senders = sender_choices(db, tenant)
        delivery = {'logs': campaign_logs(db, tenant), 'delivery': delivery_counts(db, tenant)} if commercial else {}
    return {'required': required, 'reviews': review, 'audiences': titles, 'segments': segments(path, tenant),
            'senders': senders, **delivery}
