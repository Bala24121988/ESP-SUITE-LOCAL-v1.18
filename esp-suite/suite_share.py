"""Sharing (link, short link, QR code, embed, button, social) and live data links for surveys and signup forms."""
from contextlib import closing
import secrets
import time
from urllib.parse import quote, urlencode

from model import admin
import suite_export
import views
from views import esc

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS share_links (
        code TEXT PRIMARY KEY, tenant TEXT NOT NULL REFERENCES v18_tenants(id),
        kind TEXT NOT NULL CHECK(kind IN ('survey','signup')), target TEXT NOT NULL, created_at INTEGER NOT NULL,
        UNIQUE(tenant,kind,target))""",
    """CREATE TABLE IF NOT EXISTS data_feeds (
        token TEXT PRIMARY KEY, tenant TEXT NOT NULL REFERENCES v18_tenants(id),
        kind TEXT NOT NULL CHECK(kind IN ('survey','signup')), target TEXT NOT NULL, created_at INTEGER NOT NULL,
        UNIQUE(tenant,kind,target))""",
)
KINDS = {'survey': '/surveys', 'signup': '/forms'}
OPERATIONS = frozenset(('share-short', 'feed-enable', 'feed-disable'))
ALPHABET = 'abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'


def upgrade(db):
    for statement in SCHEMA:
        db.execute(statement)


def public_path(db, tenant, kind, target):
    """Public page for a survey or signup form, or None when it does not belong to the tenant."""
    if kind == 'survey':
        row = db.execute('SELECT id FROM workspace_surveys WHERE tenant=? AND id=?', (tenant, target)).fetchone()
        return f'/survey/{row["id"]}' if row else None
    if kind == 'signup':
        row = db.execute('SELECT public_id FROM suite_signup_forms WHERE tenant=? AND id=?', (tenant, target)).fetchone()
        return f'/subscribe/{row["public_id"]}' if row else None
    return None


def create_short(db, tenant, kind, target):
    existing = db.execute('SELECT code FROM share_links WHERE tenant=? AND kind=? AND target=?',
                          (tenant, kind, target)).fetchone()
    if existing:
        return existing['code']
    while True:
        code = ''.join(secrets.choice(ALPHABET) for _ in range(7))
        if not db.execute('SELECT 1 FROM share_links WHERE code=?', (code,)).fetchone():
            break
    db.execute('INSERT INTO share_links VALUES (?,?,?,?,?)', (code, tenant, kind, target, int(time.time())))
    return code


def apply(path, tenant, form):
    operation, kind, target = form.get('operation'), form.get('kind', ''), form.get('target', '')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if kind not in KINDS or public_path(db, tenant, kind, target) is None:
            raise ValueError('That item is unavailable.')
        if operation == 'share-short':
            create_short(db, tenant, kind, target)
        elif operation == 'feed-enable':
            db.execute('DELETE FROM data_feeds WHERE tenant=? AND kind=? AND target=?', (tenant, kind, target))
            db.execute('INSERT INTO data_feeds VALUES (?,?,?,?,?)',
                       (secrets.token_urlsafe(24), tenant, kind, target, int(time.time())))
        elif operation == 'feed-disable':
            db.execute('DELETE FROM data_feeds WHERE tenant=? AND kind=? AND target=?', (tenant, kind, target))
        else:
            raise ValueError('Choose a sharing action.')
        admin.audit(db, tenant, 'share-' + operation, kind)


def links(path, tenant, kind):
    """{target: {'short': code, 'feed': token}} for the tenant's items of one kind."""
    found = {}
    with closing(admin.connect(path)) as db:
        for row in db.execute('SELECT target,code FROM share_links WHERE tenant=? AND kind=?', (tenant, kind)):
            found.setdefault(row['target'], {})['short'] = row['code']
        for row in db.execute('SELECT target,token FROM data_feeds WHERE tenant=? AND kind=?', (tenant, kind)):
            found.setdefault(row['target'], {})['feed'] = row['token']
    return found


def resolve(path, code):
    with closing(admin.connect(path)) as db:
        row = db.execute('SELECT * FROM share_links WHERE code=?', (code,)).fetchone()
        return public_path(db, row['tenant'], row['kind'], row['target']) if row else None


def feed(path, token):
    with closing(admin.connect(path)) as db:
        row = db.execute('''SELECT f.tenant,f.kind,f.target FROM data_feeds f JOIN v18_tenants t ON t.id=f.tenant
                            WHERE f.token=? AND t.active=1''', (token,)).fetchone()
    return tuple(row) if row else None


# ------------------------------------------------------------------ Markup
def copy_field(label, value, ident, *, multiline=False):
    control = (f'<textarea id="{ident}" rows="4" readonly spellcheck="false">{esc(value)}</textarea>' if multiline else
               f'<input id="{ident}" value="{esc(value)}" readonly spellcheck="false">')
    return (f'<div class="copy-field"><label for="{ident}">{esc(label)}</label><div class="copy-row">{control}'
            f'<button type="button" class="quiet" data-copy="{ident}">Copy</button></div></div>')


def operation_form(page, session, operation, kind, target, label, tone='quiet'):
    return (f'<form class="inline-form" method="post" action="{page}">{views.token(session.csrf)}'
            f'<input type="hidden" name="kind" value="{kind}"><input type="hidden" name="target" value="{esc(target)}">'
            f'<button class="{tone}" name="operation" value="{operation}">{esc(label)}</button></form>')


def share_dialog(session, *, kind, target, title, origin, public, short=None, live=True):
    """Modal opened by #share-<target> with every way to share one survey or form."""
    from customer_views import modal
    page = KINDS[kind]
    ident = f'share-{target}'
    url = origin + public
    noun = 'survey' if kind == 'survey' else 'signup form'
    if not live:
        body = (f'<div class="modal-body"><p>Publish this {noun} first. Its link, QR code and embed code work once it is published.</p></div>')
        return modal(ident, f'Share {title}', body, wide=True)
    short_url = f'{origin}/s/{short}' if short else ''
    qr_query = urlencode({'kind': kind, 'target': target})
    shared = short_url or url
    sections = [copy_field(f'{noun.capitalize()} link', url, f'{ident}-url')]
    if short_url:
        sections.append(copy_field('Short link', short_url, f'{ident}-short'))
    else:
        sections.append('<div class="copy-field"><span class="field-title">Short link</span>'
                        f'<p class="muted">A shorter link that is easier to type and fits in SMS or print.</p>'
                        + operation_form(page, session, 'share-short', kind, target, 'Create short link') + '</div>')
    sections.append(f'''<div class="share-qr"><img src="/share/qr?{esc(qr_query)}&amp;format=svg" alt="QR code for {esc(title)}" width="148" height="148">
<div><span class="field-title">QR code</span><p class="muted">Print it on posters, flyers, receipts or slides. It opens {esc(shared)}.</p>
<div class="action-row"><a class="button quiet" href="/share/qr?{esc(qr_query)}&amp;format=png" download="qr-code.png">{views.icon("download")}PNG</a>
<a class="button quiet" href="/share/qr?{esc(qr_query)}&amp;format=svg" download="qr-code.svg">{views.icon("download")}SVG</a></div></div></div>''')
    frame = (f'<iframe src="{url}?embed=1" title="{esc(title)}" width="100%" height="900" loading="lazy" '
             f'style="border:0;max-width:760px;width:100%"></iframe>')
    sections.append(copy_field('Embed on your website (iframe)', frame, f'{ident}-iframe', multiline=True))
    label = 'Take our survey' if kind == 'survey' else 'Subscribe'
    button = (f'<a href="{shared}" target="_blank" rel="noopener" style="display:inline-block;padding:12px 22px;'
              f'border-radius:8px;background:#5138d2;color:#ffffff;font:600 15px/1.2 Arial,sans-serif;text-decoration:none">{label}</a>')
    sections.append(copy_field('Button for your website or email', button, f'{ident}-button', multiline=True))
    text = quote(f'{title}: {shared}')
    socials = (('Email', f'mailto:?subject={quote(title)}&body={text}'),
               ('WhatsApp', f'https://wa.me/?text={text}'),
               ('Facebook', f'https://www.facebook.com/sharer/sharer.php?u={quote(shared, safe="")}'),
               ('X', f'https://twitter.com/intent/tweet?text={quote(title)}&url={quote(shared, safe="")}'),
               ('LinkedIn', f'https://www.linkedin.com/sharing/share-offsite/?url={quote(shared, safe="")}'))
    social = ''.join(f'<a class="button quiet" href="{esc(href)}" target="_blank" rel="noopener">{name}</a>' for name, href in socials)
    sections.append(f'<div class="copy-field"><span class="field-title">Share on social and messaging</span>'
                    f'<div class="action-row social-row">{social}</div></div>')
    sections.append('<div class="copy-field"><span class="field-title">In an email campaign</span><p class="muted">'
                    'Paste the link or the button code into a button block in the <a href="/templates/edit">email editor</a>, '
                    'then send it as a campaign.</p></div>')
    return modal(ident, f'Share {title}', f'<div class="modal-body share-body">{"".join(sections)}</div>', wide=True)


def export_menu(session, *, kind, target, title, origin, feed_token=None, count=0):
    """Export dropdown plus the Google Sheets dialog for one survey or form."""
    from customer_views import modal
    page = KINDS[kind]
    export_path = f'{page}/export'
    key = 'survey' if kind == 'survey' else 'form'
    items = ''.join(f'<a href="{export_path}?{key}={esc(target)}&amp;format={fmt}" download>{esc(label)}'
                    f'<span>.{extension}</span></a>' for fmt, (label, _, extension) in suite_export.FORMATS.items())
    sheets_id = f'sheets-{target}'
    items += f'<a href="#{sheets_id}">Google Sheets<span>live link</span></a>'
    menu = (f'<details class="export-menu"><summary class="button quiet">{views.icon("download")}Export</summary>'
            f'<div class="export-list" role="menu">{items}</div></details>')
    if feed_token:
        feed_url = f'{origin}/feeds/{feed_token}.csv'
        body = ('<div class="modal-body share-body"><ol class="sheet-steps"><li>Open a Google Sheet.</li>'
                '<li>Click cell A1 and paste the formula below.</li><li>Google Sheets refreshes the data about every hour.</li></ol>'
                + copy_field('Formula for Google Sheets', f'=IMPORTDATA("{feed_url}")', f'{sheets_id}-formula')
                + copy_field('Live CSV link (also works in Excel: Data > From Web)', feed_url, f'{sheets_id}-url')
                + '<p class="notice warning">Anyone with this link can read the responses. Turn it off or replace it if it is shared by mistake.</p>'
                + '<div class="action-row">'
                + operation_form(page, session, 'feed-enable', kind, target, 'Replace link')
                + operation_form(page, session, 'feed-disable', kind, target, 'Turn off live link', 'danger-text')
                + '</div></div>')
    else:
        body = ('<div class="modal-body share-body"><p>Create a private, read-only CSV link. Paste it into Google Sheets with '
                '<code>=IMPORTDATA(...)</code> and the sheet keeps itself up to date with new responses.</p>'
                '<p class="muted">Anyone who has the link can read the data, so share it only with people who should see responses. '
                'You can turn it off at any time.</p><div class="action-row">'
                + operation_form(page, session, 'feed-enable', kind, target, 'Create live link', 'primary') + '</div></div>')
    return menu + modal(sheets_id, f'Google Sheets: {title}', body, wide=True)


def export_dialog(session, *, kind, target, title, origin, feed_token=None):
    """Export choices in a dialog (for table rows), with the Google Sheets dialog."""
    from customer_views import modal
    page = KINDS[kind]
    key = 'survey' if kind == 'survey' else 'form'
    ident = f'export-{target}'
    items = ''.join(f'<a class="export-choice" href="{page}/export?{key}={esc(target)}&amp;format={fmt}" download>'
                    f'<strong>{esc(label)}</strong><span>.{extension}</span></a>'
                    for fmt, (label, _, extension) in suite_export.FORMATS.items())
    items += f'<a class="export-choice" href="#sheets-{target}"><strong>Google Sheets</strong><span>live link</span></a>'
    menu = export_menu(session, kind=kind, target=target, title=title, origin=origin, feed_token=feed_token)
    sheets = menu[menu.index('<div class="modal-sheet"'):]
    button = f'<a class="button quiet" href="#{ident}">{views.icon("download")}Export</a>'
    return button, modal(ident, f'Export {title}', f'<div class="modal-body"><div class="export-grid">{items}</div></div>') + sheets


def embed_page(title, content):
    """Bare page for iframes: no navigation, just the form."""
    version = views.asset_version(views.STATIC / 'admin.css')
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{esc(title)}</title><link rel="stylesheet" href="/static/admin.css?v={version}"></head>'
            f'<body class="embed-body"><main id="main" class="embed-main">{content}</main></body></html>')
