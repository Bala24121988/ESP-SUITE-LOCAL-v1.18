"""Campaign subjects, open and click tracking, imported HTML emails and reviewed re-subscribe requests."""

from contextlib import closing
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
import re
import secrets
import time
from urllib.parse import urlsplit

import customer
from model import admin, new_id


SCHEMA = (
    """CREATE TABLE IF NOT EXISTS suite_campaign_options (
       tenant TEXT NOT NULL, campaign TEXT NOT NULL, subject TEXT,
       opens INTEGER NOT NULL DEFAULT 1 CHECK(opens IN (0,1)), clicks INTEGER NOT NULL DEFAULT 1 CHECK(clicks IN (0,1)),
       PRIMARY KEY(tenant,campaign), FOREIGN KEY(tenant,campaign) REFERENCES customer_campaigns(tenant,id)
    )""",
    """CREATE TABLE IF NOT EXISTS suite_tracking_links (
       digest TEXT PRIMARY KEY, tenant TEXT NOT NULL, campaign TEXT NOT NULL, recipient TEXT NOT NULL,
       kind TEXT NOT NULL CHECK(kind IN ('open','click')), url TEXT, created_at INTEGER NOT NULL,
       first_at INTEGER, last_at INTEGER, hits INTEGER NOT NULL DEFAULT 0,
       FOREIGN KEY(tenant,campaign) REFERENCES customer_campaigns(tenant,id)
    )""",
    """CREATE INDEX IF NOT EXISTS suite_tracking_scope ON suite_tracking_links(tenant,campaign,kind,recipient)""",
    """CREATE TABLE IF NOT EXISTS suite_template_html (
       tenant TEXT NOT NULL, template TEXT NOT NULL, revision INTEGER NOT NULL, html TEXT NOT NULL, plain TEXT NOT NULL,
       PRIMARY KEY(tenant,template,revision),
       FOREIGN KEY(tenant,template,revision) REFERENCES customer_templates(tenant,id,revision)
    )""",
    """CREATE TABLE IF NOT EXISTS suite_resubscribe_requests (
       id TEXT PRIMARY KEY, tenant TEXT NOT NULL REFERENCES v18_tenants(id), recipient TEXT NOT NULL,
       evidence TEXT NOT NULL, requested_by TEXT NOT NULL REFERENCES staff(id), requested_at INTEGER NOT NULL,
       state TEXT NOT NULL CHECK(state IN ('pending','approved','declined')),
       reviewed_by TEXT REFERENCES staff(id), reviewed_at INTEGER, reason TEXT,
       FOREIGN KEY(tenant,recipient) REFERENCES v18_consent(tenant,recipient)
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS suite_resubscribe_open ON suite_resubscribe_requests(tenant,recipient) WHERE state='pending'""",
)

TRACKING_CHOICES = {'all': (1, 1), 'clicks': (0, 1), 'off': (0, 0)}
TOKEN = re.compile(r'[A-Za-z0-9_-]{22}')
OPEN_ROUTE = re.compile(r'/t/o/([A-Za-z0-9_-]{22})\.gif')
CLICK_ROUTE = re.compile(r'/t/c/([A-Za-z0-9_-]{22})')
PIXEL = (b'GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00'
         b',\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;')
LINK_LIMIT = 40
MARKER = re.compile(r'\{\{([^{}]+)\}\}')
MERGE_FIELDS = frozenset(('email', 'first_name'))


def digest(token):
    return sha256(token.encode('ascii')).hexdigest()


# Campaign options: subject line and tracking

def subject_line(value):
    """An optional per-campaign subject. Empty keeps the template subject."""
    value = (value or '').strip()
    if not value:
        return None
    if len(value) > 120 or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError('Use a single-line subject of at most 120 characters.')
    unknown = {name.strip() for name in MARKER.findall(value)} - MERGE_FIELDS
    if unknown:
        raise ValueError('Use only {{first_name}} and {{email}} as merge fields in the subject.')
    return value


def save_options(db, tenant, campaign, form):
    subject = subject_line(form.get('subject'))
    choice = form.get('tracking', 'all')
    if choice not in TRACKING_CHOICES:
        raise ValueError('Choose how opens and clicks are tracked.')
    opens, clicks = TRACKING_CHOICES[choice]
    db.execute('''INSERT INTO suite_campaign_options VALUES (?,?,?,?,?) ON CONFLICT(tenant,campaign)
                  DO UPDATE SET subject=excluded.subject,opens=excluded.opens,clicks=excluded.clicks''',
               (tenant, campaign, subject, opens, clicks))


def copy_options(db, tenant, source, target):
    db.execute('''INSERT OR REPLACE INTO suite_campaign_options SELECT tenant,?,subject,opens,clicks
                  FROM suite_campaign_options WHERE tenant=? AND campaign=?''', (target, tenant, source))


def options(db, tenant, campaign):
    row = db.execute('SELECT subject,opens,clicks FROM suite_campaign_options WHERE tenant=? AND campaign=?',
                     (tenant, campaign)).fetchone()
    return {'subject': row['subject'] if row else None, 'opens': bool(row['opens']) if row else True,
            'clicks': bool(row['clicks']) if row else True}


def all_options(db, tenant):
    return {row['campaign']: {'subject': row['subject'], 'opens': bool(row['opens']), 'clicks': bool(row['clicks'])}
            for row in db.execute('SELECT * FROM suite_campaign_options WHERE tenant=?', (tenant,))}


def tracking_choice(option):
    if option['opens'] and option['clicks']:
        return 'all'
    return 'clicks' if option['clicks'] else 'off'


def campaign_of(request_id):
    """The campaign id inside a campaign request id 'campaign:<id>:<recipient>'."""
    if not request_id.startswith('campaign:'):
        return None
    parts = request_id.split(':', 2)
    return parts[1] if len(parts) == 3 else None


# Open and click tracking

HREF = re.compile(r'(<a\b[^>]*?\bhref=")(https?://[^"\s<>]+)(")', re.IGNORECASE)


def issue(db, tenant, campaign, recipient, kind, url, now):
    token = secrets.token_urlsafe(16)
    db.execute('INSERT INTO suite_tracking_links (digest,tenant,campaign,recipient,kind,url,created_at) VALUES (?,?,?,?,?,?,?)',
               (digest(token), tenant, campaign, recipient, kind, url, now))
    return token


def instrument(db, tenant, campaign, recipient, html_body, origin, now):
    """Rewrite web links through the click route and add the open pixel. Runs after the retry fingerprint,
    before the unsubscribe footer, so the unsubscribe link is never rewritten."""
    if not origin or not html_body or not db.execute('SELECT 1 FROM customer_campaigns WHERE tenant=? AND id=?',
                                                     (tenant, campaign)).fetchone():
        return html_body
    option = options(db, tenant, campaign)
    base = origin.rstrip('/')
    if option['clicks']:
        issued = {}

        def rewrite(match):
            url = match[2].replace('&amp;', '&')
            if len(url) > 2000 or len(issued) >= LINK_LIMIT and url not in issued:
                return match[0]
            if url not in issued:
                issued[url] = issue(db, tenant, campaign, recipient, 'click', url, now)
            return f'{match[1]}{base}/t/c/{issued[url]}{match[3]}'

        html_body = HREF.sub(rewrite, html_body)
    if option['opens']:
        token = issue(db, tenant, campaign, recipient, 'open', None, now)
        pixel = (f'<img src="{base}/t/o/{token}.gif" width="1" height="1" alt="" '
                 'style="display:block;width:1px;height:1px;border:0">')
        if html_body.endswith('</body></html>'):
            html_body = html_body.removesuffix('</body></html>') + pixel + '</body></html>'
        else:
            html_body += pixel
    return html_body


def record_hit(path, kind, token, now=None):
    """Count one open or click. Returns the stored destination for a click, True for an open, or None."""
    if not TOKEN.fullmatch(token or ''):
        return None
    now = int(now or time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT tenant,campaign,recipient,kind,url FROM suite_tracking_links WHERE digest=?',
                         (digest(token),)).fetchone()
        if row is None or row['kind'] != kind:
            return None
        db.execute('UPDATE suite_tracking_links SET hits=hits+1,first_at=COALESCE(first_at,?),last_at=? WHERE digest=?',
                   (now, now, digest(token)))
        if kind == 'click':
            # A click proves the email was opened, even when images were blocked.
            db.execute('''UPDATE suite_tracking_links SET hits=hits+1,first_at=COALESCE(first_at,?),last_at=?
                          WHERE rowid=(SELECT rowid FROM suite_tracking_links WHERE tenant=? AND campaign=? AND recipient=?
                                       AND kind='open' ORDER BY created_at LIMIT 1) AND first_at IS NULL''',
                       (now, now, row['tenant'], row['campaign'], row['recipient']))
            return row['url']
        return True


def safe_destination(url):
    if not url or len(url) > 2000 or re.search(r'[\x00-\x20\x7f]', url):
        return None
    parts = urlsplit(url)
    return url if parts.scheme in ('http', 'https') and parts.netloc else None


def campaign_stats(db, tenant):
    """Unique opens and clicks per campaign, and the most clicked links."""
    stats = {}
    for row in db.execute('''SELECT campaign,
                                COUNT(DISTINCT CASE WHEN kind='open' AND first_at IS NOT NULL THEN recipient END) AS opens,
                                COUNT(DISTINCT CASE WHEN kind='click' AND first_at IS NOT NULL THEN recipient END) AS clicks,
                                COUNT(DISTINCT CASE WHEN kind='open' THEN recipient END) AS tracked,
                                COALESCE(SUM(CASE WHEN kind='click' THEN hits END),0) AS total_clicks
                             FROM suite_tracking_links WHERE tenant=? GROUP BY campaign''', (tenant,)):
        stats[row['campaign']] = {'opens': row['opens'], 'clicks': row['clicks'], 'tracked': row['tracked'],
                                  'total_clicks': row['total_clicks'], 'links': []}
    for row in db.execute('''SELECT campaign,url,COUNT(DISTINCT recipient) AS people,SUM(hits) AS hits
                             FROM suite_tracking_links WHERE tenant=? AND kind='click' AND first_at IS NOT NULL
                             GROUP BY campaign,url ORDER BY people DESC,hits DESC,url''', (tenant,)):
        entry = stats.setdefault(row['campaign'], {'opens': 0, 'clicks': 0, 'tracked': 0, 'total_clicks': 0, 'links': []})
        if len(entry['links']) < 5:
            entry['links'].append({'url': row['url'], 'people': row['people'], 'hits': row['hits']})
    return stats


# Imported HTML emails

HTML_LIMIT = 100_000
ALLOWED_TAGS = frozenset('''a abbr address article aside b bdi bdo big blockquote br caption center cite code col colgroup
    dd del dfn div dl dt em figcaption figure font footer h1 h2 h3 h4 h5 h6 header hr i img ins kbd li main mark nav ol p
    pre q s samp section small span strike strong sub summary sup table tbody td tfoot th thead time tr tt u ul wbr'''.split())
VOID_TAGS = frozenset(('br', 'col', 'hr', 'img', 'wbr'))
DROP_WITH_CONTENT = frozenset(('script', 'iframe', 'object', 'embed', 'noscript', 'template', 'svg', 'math', 'form',
                               'textarea', 'select', 'button', 'title', 'applet', 'frameset', 'frame', 'audio',
                               'video', 'canvas', 'xml'))
COMMON_ATTRIBUTES = frozenset(('style', 'class', 'align', 'valign', 'bgcolor', 'border', 'width', 'height', 'dir',
                               'lang', 'title', 'role', 'color', 'face', 'size', 'cellpadding', 'cellspacing',
                               'colspan', 'rowspan', 'nowrap', 'aria-label', 'aria-hidden', 'background'))
TAG_ATTRIBUTES = {'a': {'href', 'target', 'rel', 'name'}, 'img': {'src', 'alt'}, 'td': {'scope'}, 'th': {'scope'},
                  'ol': {'start', 'type'}, 'li': {'value'}, 'table': {'summary'}}
UNSAFE_CSS = re.compile(r'expression\s*\(|javascript:|vbscript:|behavior\s*:|-moz-binding|@import|url\s*\(\s*[\'"]?\s*(?!https?:)',
                        re.IGNORECASE)


def safe_url(value, *, image=False):
    value = value.strip()
    if not value or len(value) > 2000 or re.search(r'[\x00-\x20\x7f]', value):
        return None
    if image:
        return value if re.match(r'https?://', value, re.IGNORECASE) else None
    return value if value.startswith('#') or re.match(r'(https?:|mailto:|tel:)', value, re.IGNORECASE) else None


class Sanitizer(HTMLParser):
    """Allow-list HTML cleaner for imported emails: no scripts, forms, frames, event handlers or unsafe URLs."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.styles, self.stack = [], [], []
        self.skip = 0
        self.in_style = False
        self.removed = set()

    def handle_starttag(self, tag, attrs):
        if self.skip:
            if tag in DROP_WITH_CONTENT:
                self.skip += 1
            return
        if tag == 'style':
            self.in_style = True
            self.styles.append('')
            return
        if tag in DROP_WITH_CONTENT:
            self.skip = 1
            if tag != 'title':
                self.removed.add(tag)
            return
        if tag not in ALLOWED_TAGS:
            if tag not in ('html', 'head', 'body', 'meta', 'link', 'base'):
                self.removed.add(tag)
            return
        allowed = COMMON_ATTRIBUTES | TAG_ATTRIBUTES.get(tag, set())
        kept = []
        for name, value in attrs:
            value = value or ''
            if name not in allowed:
                if name.startswith('on') or name in ('srcset', 'formaction', 'xlink:href'):
                    self.removed.add('event or unsafe attributes')
                continue
            if name == 'href':
                value = safe_url(value)
            elif name in ('src', 'background'):
                value = safe_url(value, image=True)
            elif name == 'style' and UNSAFE_CSS.search(value):
                value = None
            elif name == 'target':
                value = '_blank'
            if value is None:
                self.removed.add('unsafe links or styles')
                continue
            kept.append(f' {name}="{escape(value, quote=True)}"')
        if tag == 'a' and any(part.startswith(' target=') for part in kept):
            kept = [part for part in kept if not part.startswith(' rel=')] + [' rel="noopener"']
        self.out.append(f'<{tag}{"".join(kept)}>')
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS and self.stack and self.stack[-1] == tag and not self.skip:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.skip:
            if tag in DROP_WITH_CONTENT:
                self.skip -= 1
            return
        if tag == 'style':
            self.in_style = False
            return
        if tag in self.stack:
            while self.stack:
                current = self.stack.pop()
                self.out.append(f'</{current}>')
                if current == tag:
                    break

    def handle_data(self, data):
        if self.skip:
            return
        if self.in_style:
            self.styles[-1] += data
            return
        self.out.append(escape(data, quote=False))

    def handle_comment(self, data):
        # Comments are dropped, including Outlook conditional blocks.
        if not self.skip and data.strip().startswith('[if'):
            self.removed.add('Outlook conditional comments')

    def result(self):
        while self.stack:
            self.out.append(f'</{self.stack.pop()}>')
        css = []
        for block in self.styles:
            if UNSAFE_CSS.search(block):
                self.removed.add('unsafe styles')
                continue
            css.append(block.replace('</', ''))
        head = f'<style>{"".join(css)}</style>' if any(block.strip() for block in css) else ''
        return head + ''.join(self.out)


class TextExtractor(HTMLParser):
    BLOCKS = frozenset(('p', 'div', 'br', 'tr', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'table', 'hr', 'blockquote'))

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.links, self.style = [], [], False

    def handle_starttag(self, tag, attrs):
        if tag == 'style':
            self.style = True
        if tag in self.BLOCKS:
            self.parts.append('\n')
        if tag == 'a':
            self.links.append(dict(attrs).get('href') or '')
        if tag == 'li':
            self.parts.append('• ')

    def handle_endtag(self, tag):
        if tag == 'style':
            self.style = False
        if tag == 'a' and self.links:
            href = self.links.pop()
            if href.startswith(('http://', 'https://')):
                self.parts.append(f' ({href})')
        if tag in self.BLOCKS:
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.style:
            self.parts.append(re.sub(r'[ \t\r\f\v]+', ' ', data))


def sanitize(markup):
    if not isinstance(markup, str) or not markup.strip():
        raise ValueError('Paste the HTML code of your email.')
    if len(markup) > HTML_LIMIT:
        raise ValueError(f'Keep the HTML under {HTML_LIMIT // 1000} KB. Gmail clips longer emails.')
    cleaner = Sanitizer()
    cleaner.feed(markup)
    cleaner.close()
    html_body = cleaner.result()
    unknown = {name.strip() for name in MARKER.findall(html_body)} - MERGE_FIELDS
    if unknown:
        raise ValueError('Use only {{first_name}} and {{email}} as merge fields.')
    plain = plain_text(html_body)
    if not plain.strip():
        raise ValueError('The email has no readable text after unsafe code was removed.')
    return html_body, plain, sorted(cleaner.removed)


def plain_text(html_body):
    extractor = TextExtractor()
    extractor.feed(html_body)
    extractor.close()
    text = ''.join(extractor.parts)
    lines = [line.strip() for line in text.splitlines()]
    text = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()
    return text[:20000]


def import_html(path, tenant, form, *, commercial=False):
    """Save a pasted HTML email as a new template revision. Returns the template id and what the cleaner removed."""
    html_body, plain, removed = sanitize(form.get('html', ''))
    name = customer.nonempty(form.get('name', ''), 80)
    subject = subject_line(form.get('subject'))
    if not subject:
        raise ValueError('Enter a subject line.')
    template = form.get('id', '').strip()
    personalize = 1 if MARKER.search(html_body + subject) else 0
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if template:
            customer.slug(template)
            if not db.execute('SELECT 1 FROM customer_templates WHERE tenant=? AND id=?', (tenant, template)).fetchone():
                raise ValueError('Template unavailable.')
        else:
            template = new_id('template')
        revision = (db.execute('SELECT MAX(revision) FROM customer_templates WHERE tenant=? AND id=?',
                               (tenant, template)).fetchone()[0] or 0) + 1
        db.execute('INSERT INTO customer_templates VALUES (?,?,?,?,?,?,?,?)',
                   (tenant, template, revision, name, subject, plain[:1200], name[:90], ''))
        db.execute('INSERT INTO suite_template_options VALUES (?,?,?,?,?,NULL)',
                   (tenant, template, revision, 'html', personalize))
        db.execute('INSERT INTO suite_template_html VALUES (?,?,?,?,?)', (tenant, template, revision, html_body, plain))
        admin.audit(db, tenant, 'suite_template_html_import', 'saved')
    return {'template': template, 'revision': revision, 'removed': removed}


def imported(db, tenant, template, revision):
    return db.execute('SELECT html,plain FROM suite_template_html WHERE tenant=? AND template=? AND revision=?',
                      (tenant, template, revision)).fetchone()


def imported_keys(db, tenant):
    return {(row[0], row[1]) for row in db.execute('SELECT template,revision FROM suite_template_html WHERE tenant=?', (tenant,))}


def merge_html(html_body, values):
    return MARKER.sub(lambda match: escape(values.get(match[1].strip(), ''), quote=True), html_body)


def preview_document(html_body):
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"></head><body>{html_body}</body></html>')


# Reviewed re-subscribe requests

RESUBSCRIBE_REASONS = {'verified_complaint': 'Marked an email as spam', 'permanent_recipient_failure': 'Address bounced permanently',
                       'manual_suppression': 'Suppressed manually', None: 'Unsubscribed'}


def suppression_reason(db, tenant, recipient):
    row = db.execute('SELECT reason FROM v18_complaints WHERE tenant=? AND recipient=? ORDER BY ts DESC LIMIT 1',
                     (tenant, recipient)).fetchone() if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='v18_complaints'").fetchone() else None
    return row['reason'] if row else None


def request_resubscribe(path, tenant, actor, form, *, commercial=False):
    """A workspace asks to send to a suppressed or unsubscribed contact again. Platform staff review the evidence."""
    address = customer.workspace_address(form.get('recipient', ''), commercial=commercial)
    evidence = (form.get('evidence') or '').strip()
    if not 20 <= len(evidence) <= 500 or any(ord(char) < 32 and char not in '\n\t' for char in evidence):
        raise ValueError('Describe how and when this person agreed again, in 20 to 500 characters.')
    if form.get('consent') != 'yes':
        raise ValueError('Confirm that this person asked to receive your emails again.')
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        consent = db.execute('SELECT status FROM v18_consent WHERE tenant=? AND recipient=?', (tenant, address)).fetchone()
        if consent is None:
            raise ValueError('Contact unavailable.')
        suppressed = db.execute('SELECT 1 FROM suppressions WHERE tenant=? AND recipient=?', (tenant, address)).fetchone()
        if not suppressed:
            if consent['status'] == 'granted':
                raise ValueError('This contact is already subscribed.')
            # Withdrawn without a suppression: the workspace may record fresh consent itself.
            customer.save_contact(db, tenant, {'recipient': address, 'status': 'granted',
                                               'source': ('Re-subscribed: ' + evidence)[:100]}, commercial=commercial)
            admin.audit(db, tenant, 'suite_contact_resubscribed', 'granted')
            return 'resubscribed'
        if db.execute("SELECT 1 FROM suite_resubscribe_requests WHERE tenant=? AND recipient=? AND state='pending'",
                      (tenant, address)).fetchone():
            raise ValueError('A re-subscribe request for this contact is already waiting for review.')
        db.execute('INSERT INTO suite_resubscribe_requests VALUES (?,?,?,?,?,?,?,NULL,NULL,NULL)',
                   (new_id('resub'), tenant, address, evidence, actor, now, 'pending'))
        admin.audit(db, tenant, 'suite_resubscribe_requested', 'pending')
        return 'requested'


def tenant_requests(db, tenant):
    return {row['recipient']: dict(row) for row in db.execute(
        '''SELECT recipient,state,reason,requested_at,reviewed_at FROM suite_resubscribe_requests r
           WHERE tenant=? AND requested_at=(SELECT MAX(requested_at) FROM suite_resubscribe_requests x
                                           WHERE x.tenant=r.tenant AND x.recipient=r.recipient)''', (tenant,))}


def pending_requests(path):
    with closing(admin.connect(path)) as db:
        rows = db.execute('''SELECT r.*,t.name AS tenant_name FROM suite_resubscribe_requests r
                             JOIN v18_tenants t ON t.id=r.tenant WHERE r.state='pending'
                             ORDER BY r.requested_at,r.id LIMIT 50''').fetchall()
        return [dict(row) | {'why': RESUBSCRIBE_REASONS.get(suppression_reason(db, row['tenant'], row['recipient']),
                                                            'Suppressed')} for row in rows]


def review_resubscribe(path, actor, form):
    """Approve or decline a pending request. Approval lifts the suppression and records the new consent evidence."""
    decision = form.get('decision')
    if decision not in ('approve', 'decline'):
        raise ValueError('Choose approve or decline.')
    reason = (form.get('reason') or '').strip()
    if decision == 'decline' and not 5 <= len(reason) <= 300:
        raise ValueError('Give the workspace a reason of 5 to 300 characters.')
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT * FROM suite_resubscribe_requests WHERE id=? AND state='pending'",
                         (form.get('id', ''),)).fetchone()
        if row is None:
            raise ValueError('This request was already reviewed.')
        if decision == 'decline':
            db.execute("UPDATE suite_resubscribe_requests SET state='declined',reviewed_by=?,reviewed_at=?,reason=? WHERE id=?",
                       (actor, now, reason, row['id']))
            admin.audit(db, row['tenant'], 'suite_resubscribe_declined', 'declined')
            staff_audit(db, actor, row['id'], 'resubscribe:declined', now)
            return 'declined'
        db.execute('DELETE FROM suppressions WHERE tenant=? AND recipient=?', (row['tenant'], row['recipient']))
        db.execute('''UPDATE v18_consent SET status='granted',source=?,updated_at=? WHERE tenant=? AND recipient=?''',
                   (('Re-subscribed: ' + row['evidence'])[:100], now, row['tenant'], row['recipient']))
        db.execute("UPDATE suite_resubscribe_requests SET state='approved',reviewed_by=?,reviewed_at=?,reason=? WHERE id=?",
                   (actor, now, reason or None, row['id']))
        admin.audit(db, row['tenant'], 'suite_resubscribe_approved', 'granted')
        staff_audit(db, actor, row['id'], 'resubscribe:approved', now)
        return 'approved'


def staff_audit(db, actor, target, action, now):
    db.execute('INSERT INTO staff_audit (actor,target,action,ts) VALUES(?,?,?,?)', (actor, target, action, now))


def approved_lifts(db, tenant):
    """Reviewed lifts still in force, for the transport mirror: approved, and not suppressed again since."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='suite_resubscribe_requests'").fetchone():
        return []
    return db.execute('''SELECT r.recipient,MAX(r.reviewed_at) FROM suite_resubscribe_requests r
                         WHERE r.tenant=? AND r.state='approved'
                           AND NOT EXISTS (SELECT 1 FROM suppressions s WHERE s.tenant=r.tenant AND s.recipient=r.recipient)
                         GROUP BY r.recipient''', (tenant,)).fetchall()
