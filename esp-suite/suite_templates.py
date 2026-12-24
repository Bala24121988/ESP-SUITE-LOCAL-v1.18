"""Tenant-scoped merge fields and safe HTML template rendering."""

from base64 import b32encode
from contextlib import closing
from hashlib import sha256
from html import escape
import json
import re
import secrets
from urllib.parse import urlsplit

import customer
from model import admin, commercial_admin, new_id


SCHEMA = (
    """CREATE TABLE suite_contact_profiles (
       tenant TEXT NOT NULL, recipient TEXT NOT NULL, first_name TEXT NOT NULL,
       PRIMARY KEY(tenant,recipient), FOREIGN KEY(tenant,recipient) REFERENCES v18_consent(tenant,recipient)
    )""",
    """CREATE TABLE suite_template_options (
       tenant TEXT NOT NULL, template TEXT NOT NULL, revision INTEGER NOT NULL,
       format TEXT NOT NULL CHECK(format IN ('plain','html')), personalize INTEGER NOT NULL CHECK(personalize IN (0,1)),
       action_url TEXT, PRIMARY KEY(tenant,template,revision),
       FOREIGN KEY(tenant,template,revision) REFERENCES customer_templates(tenant,id,revision)
    )""",
)
LAYOUT_SCHEMA = """
CREATE TABLE suite_template_layouts (
    tenant TEXT NOT NULL, template TEXT NOT NULL, revision INTEGER NOT NULL, blocks TEXT NOT NULL,
    PRIMARY KEY (tenant,template,revision),
    FOREIGN KEY (tenant,template,revision) REFERENCES customer_templates(tenant,id,revision)
)
"""
LIBRARY_SCHEMA = """
CREATE TABLE suite_block_library (
    tenant TEXT NOT NULL REFERENCES v18_tenants(id), id TEXT NOT NULL,
    name TEXT NOT NULL COLLATE NOCASE, block TEXT NOT NULL,
    PRIMARY KEY(tenant,id), UNIQUE(tenant,name)
)
"""
IMAGE_SCHEMA = """CREATE TABLE suite_template_images (
    tenant TEXT NOT NULL REFERENCES v18_tenants(id), id TEXT NOT NULL,
    subtype TEXT NOT NULL CHECK(subtype IN ('png','jpeg')), content BLOB NOT NULL,
    PRIMARY KEY(tenant,id)
)"""
MARKER = re.compile(r'\{\{([^{}]+)\}\}')
FIELDS = frozenset(('email', 'first_name'))
SAMPLE = 'alex@example.com'
BLOCK_LIMIT = 12
TEXT_FIELDS = {'heading': {'text': 120}, 'text': {'text': 1200}, 'button': {'text': 80},
               'divider': {}, 'spacer': {}, 'image': {'alt': 160}, 'image-pair': {'alt': 160, 'alt2': 160},
               'image-text': {'alt': 160, 'text': 1200}, 'columns': {'text': 1200, 'text2': 1200},
               'list': {'text': 1200}, 'numbered': {'text': 1200}, 'quote': {'text': 1200}, 'link': {'text': 80},
               'linked-image': {'alt': 160}, 'header': {'title': 120, 'text': 1200},
               'callout': {'title': 120, 'text': 1200}, 'footer': {'title': 120, 'text': 1200},
               'article': {'title': 120, 'text': 1200}, 'social': {}}
COLUMN_LAYOUTS = {'columns-3': (1,1,1), 'columns-4': (1,1,1,1), 'columns-1-2': (1,2),
                  'columns-2-1': (2,1), 'columns-1-3': (1,3), 'columns-3-1': (3,1)}
for layout, weights in COLUMN_LAYOUTS.items():
    TEXT_FIELDS[layout] = {'text' if i == 0 else f'text{i+1}': 1200 for i in range(len(weights))}
IMAGE_FIELDS = {'image': ('image',), 'image-pair': ('image', 'image2'), 'image-text': ('image',),
                'linked-image': ('image',)}
LINK_BLOCKS = {'button', 'link', 'linked-image', 'article'}
SOCIAL_HOSTS = {'Instagram': 'www.instagram.com', 'Facebook': 'www.facebook.com', 'LinkedIn': 'www.linkedin.com',
                'YouTube': 'www.youtube.com', 'X': 'x.com'}
IMAGE_ID = re.compile(r'[0-9a-f]{64}')
IMAGE_LIMIT = 65536
THEMES = {'indigo': '#354bd7', 'forest': '#1c6a53', 'berry': '#9a345f', 'ink': '#263452'}


FONTS = {'arial':'Arial,sans-serif','georgia':'Georgia,serif','verdana':'Verdana,sans-serif'}
BRAND_SCHEMA = (
    """CREATE TABLE workspace_brands (tenant TEXT PRIMARY KEY REFERENCES v18_tenants(id),name TEXT NOT NULL,
           logo TEXT,theme TEXT NOT NULL,font TEXT NOT NULL, FOREIGN KEY(tenant,logo) REFERENCES suite_template_images(tenant,id))""",
    """CREATE TABLE workspace_design_fonts (tenant TEXT NOT NULL, template TEXT NOT NULL, revision INTEGER NOT NULL,
           font TEXT NOT NULL,PRIMARY KEY(tenant,template,revision),
           FOREIGN KEY(tenant,template,revision) REFERENCES suite_template_layouts(tenant,template,revision))""",
)


def save_brand(path,tenant,fields):
    name = customer.nonempty(fields.get('name',''),80)
    logo = fields.get('logo','') or None
    theme,font = fields.get('theme'),fields.get('font')
    if theme not in THEMES or font not in FONTS or not name.isprintable():
        raise ValueError('Enter a brand name and choose supported colors and typography.')
    with closing(admin.connect(path)) as db,db:
        db.execute('BEGIN IMMEDIATE')
        if logo and not read_image(db,tenant,logo):
            raise ValueError('Select an image from your workspace.')
        db.execute("""INSERT INTO workspace_brands VALUES(?,?,?,?,?) ON CONFLICT(tenant) DO UPDATE
            SET name=excluded.name,logo=excluded.logo,theme=excluded.theme,font=excluded.font""",(tenant,name,logo,theme,font))
        admin.audit(db,tenant,'brand-updated','ok')


def brand(path,tenant):
    with closing(admin.connect(path)) as db:
        row=db.execute('SELECT * FROM workspace_brands WHERE tenant=?',(tenant,)).fetchone()
        return dict(row) if row else {}


def action_url(value, *, article=False, commercial=False):
    value = value.strip()
    if not value:
        return None
    parsed = urlsplit(value)
    if (len(value) > 500 or parsed.scheme != 'https' or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.port not in (None, 443)
            or any(char.isspace() or ord(char) < 32 or char == '\\' for char in value)):
        raise ValueError('Use a valid HTTPS link.')
    domain = commercial_admin.domain(parsed.hostname)
    if article or commercial:
        if '.' not in domain or domain.rsplit('.', 1)[-1].isdigit():
            raise ValueError('Use a named HTTPS website for the link.')
    elif not domain.endswith('.test'):
        raise ValueError('Use an HTTPS link on a synthetic .test domain.')
    return value


def save_profile(path, tenant, form, *, commercial=False):
    recipient = customer.workspace_address(form.get('recipient', ''), commercial=commercial)
    name = form.get('first_name', '').strip()
    if len(name) > 80 or any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise ValueError('Use a single-line first name of at most 80 characters.')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM v18_consent WHERE tenant=? AND recipient=?', (tenant, recipient)).fetchone():
            raise ValueError('Contact unavailable.')
        db.execute('''INSERT INTO suite_contact_profiles(tenant,recipient,first_name) VALUES (?,?,?) ON CONFLICT(tenant,recipient)
                      DO UPDATE SET first_name=excluded.first_name''', (tenant, recipient, name))
        admin.audit(db, tenant, 'suite_contact_profile', 'updated')


def save(path, tenant, form, *, commercial=False):
    if not form.get('id'):
        form = form | {'id': new_id('template')}
    mode = form.get('format', 'plain')
    if mode not in ('plain', 'html'):
        raise ValueError('Select plain text or HTML.')
    personalize = form.get('personalize') == 'yes'
    if personalize:
        check_fields(form.get(key, '') for key in ('subject', 'heading', 'body', 'button'))
    link = action_url(form.get('action_url', ''), commercial=commercial)
    if link and not form.get('button', '').strip():
        raise ValueError('Add an action label for the link.')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        revision = customer.save_template(db, tenant, form)
        db.execute('INSERT INTO suite_template_options VALUES (?,?,?,?,?,?)',
                   (tenant, form['id'], revision, mode, int(personalize), link))


def check_fields(values):
    if any(marker not in FIELDS for text in values for marker in MARKER.findall(text)):
        raise ValueError('Use {{first_name}} and {{email}} as merge fields.')


def save_image(path, tenant, subtype, content, name=''):
    if not 0 < len(content) <= IMAGE_LIMIT or not (
        subtype == 'png' and content.startswith(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR')
        or subtype == 'jpeg' and content.startswith(b'\xff\xd8\xff') and content.endswith(b'\xff\xd9')
    ):
        raise ValueError('Upload a PNG or JPEG image up to 64 KB.')
    ident = sha256(content).hexdigest()
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if read_image(db, tenant, ident) is None:
            if db.execute('SELECT COUNT(*) FROM suite_template_images WHERE tenant=?', (tenant,)).fetchone()[0] >= 100:
                raise ValueError('This workspace has reached its 100-image limit.')
            name = ''.join(char for char in name if char.isprintable()).strip()[:120]
            db.execute('INSERT INTO suite_template_images (tenant,id,subtype,content,name) VALUES (?,?,?,?,?)',
                       (tenant, ident, subtype, content, name))
        row = db.execute('SELECT id,name FROM suite_template_images WHERE tenant=? AND id=?', (tenant, ident)).fetchone()
    return dict(row)


def image_library(path, tenant):
    with closing(admin.connect(path)) as db:
        return [dict(row) for row in db.execute('SELECT id,name FROM suite_template_images WHERE tenant=? ORDER BY rowid DESC', (tenant,))]


def social_links(values):
    result = {}
    for name, value in values.items():
        value = value.strip()
        if not value:
            result[name] = ''
            continue
        parsed = urlsplit(value)
        host = SOCIAL_HOSTS[name]
        profile = r'/(?:[A-Za-z0-9_@.-]+/)*[A-Za-z0-9_@.-]+/?'
        if (parsed.scheme != 'https' or parsed.netloc.lower() not in {host, host.removeprefix('www.')}
                or not re.fullmatch(profile, parsed.path) or parsed.query or parsed.fragment or len(value) > 300):
            raise ValueError(f'Enter a direct HTTPS {name} profile or page link.')
        result[name] = value
    if not any(result.values()):
        raise ValueError('Add at least one social profile link.')
    return result


def read_image(db, tenant, ident):
    return db.execute('SELECT subtype,content FROM suite_template_images WHERE tenant=? AND id=?',
                      (tenant, ident)).fetchone()


def image_ids(blocks):
    return dict.fromkeys(block[key] for block in blocks for key in IMAGE_FIELDS.get(block['type'], ()))


def require_images(db, tenant, blocks):
    if any(read_image(db, tenant, ident) is None for ident in image_ids(blocks)):
        raise ValueError('Choose images uploaded to this workspace.')


def design_blocks(value, *, allow_empty_content=False, commercial=False):
    try:
        blocks = json.loads(value)
    except (ValueError, RecursionError) as error:
        raise ValueError('Save a valid email layout.') from error
    if not isinstance(blocks, list) or not 1 <= len(blocks) <= BLOCK_LIMIT:
        raise ValueError('Add between 1 and 12 blocks.')
    result = []
    total = 0
    for block in blocks:
        if not isinstance(block, dict) or not isinstance(block.get('type'), str) or block['type'] not in TEXT_FIELDS:
            raise ValueError('Choose a supported block type.')
        kind = block['type']
        fields = TEXT_FIELDS[kind]
        images = IMAGE_FIELDS.get(kind, ())
        expected = {'type', *fields, *images}
        if kind == 'social':
            expected.update(SOCIAL_HOSTS)
        if kind in LINK_BLOCKS:
            expected.add('url')
        if set(block) != expected or any(not isinstance(block[key], str) for key in expected - {'url'}):
            raise ValueError('Check the fields for each email block.')
        if kind == 'social':
            block.update(social_links({name: block[name] for name in SOCIAL_HOSTS}))
            total += 1
        for key, limit in fields.items():
            block[key] = customer.nonempty(block[key], limit)
            if limit < 1200 and len(block[key].splitlines()) != 1:
                raise ValueError('Short labels and image descriptions must fit on one line.')
            total += len(block[key])
        if any(not IMAGE_ID.fullmatch(block[key]) for key in images):
            raise ValueError('Choose an image for each picture slot.')
        if kind in LINK_BLOCKS:
            link = block['url']
            if link is not None and not isinstance(link, str):
                raise ValueError('Enter a valid link.')
            block['url'] = action_url(link or '', article=kind == 'article', commercial=commercial)
            if kind in {'link', 'linked-image'} and not block['url']:
                raise ValueError('Enter a link URL.')
        result.append(block)
    if (not total and not allow_empty_content) or total > 4000:
        raise ValueError('Use between 1 and 4,000 characters of email content.')
    if len(image_ids(result)) > 8:
        raise ValueError('Use at most eight different images in a design.')
    return result


def save_design(path, tenant, form, *, commercial=False):
    blocks = design_blocks(form.get('blocks', ''), commercial=commercial)
    font = form.get('font','arial')
    if font not in FONTS:
        raise ValueError('Choose a supported font.')
    theme = form.get('theme', 'indigo')
    if theme not in THEMES:
        raise ValueError('Choose a supported accent color.')
    base = form.get('base_revision', '')
    if not re.fullmatch(r'[0-9]{1,9}', base):
        raise ValueError('Open the email editor again before saving.')
    template = form.get('id', '')
    if not template and int(base) == 0:
        template = new_id('template')
    template = customer.slug(template)
    personalize = form.get('personalize') == 'yes'
    text = [block[key] for block in blocks for key in TEXT_FIELDS[block['type']]]
    if personalize:
        check_fields([form.get('subject', ''), *text])
    overview = next((block['text'] for block in blocks if block['type'] == 'text'), text[0] if text else 'Social profiles')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        require_images(db, tenant, blocks)
        latest = db.execute('SELECT COALESCE(MAX(revision),0) FROM customer_templates WHERE tenant=? AND id=?',
                            (tenant, template)).fetchone()[0]
        if latest != int(base):
            raise ValueError('This template changed since the editor opened. Open the latest revision before saving.')
        revision = customer.save_template(db, tenant, {
            'id': template, 'name': form.get('name', ''), 'subject': form.get('subject', ''), 'body': overview,
        })
        db.execute('INSERT INTO suite_template_options VALUES (?,?,?,?,?,NULL)',
                   (tenant, template, revision, 'html', int(personalize)))
        db.execute('INSERT INTO suite_template_layouts (tenant,template,revision,blocks,theme) VALUES (?,?,?,?,?)',
                   (tenant, template, revision, json.dumps(blocks, separators=(',', ':')), theme))
        db.execute('INSERT INTO workspace_design_fonts VALUES(?,?,?,?)',(tenant,template,revision,font))
    return revision


def load_design(path, tenant, template, revision):
    if not template:
        return {'id': new_id('template'), 'name': '', 'subject': '', 'personalize': False, 'base_revision': 0, 'theme': 'indigo',
                'blocks': []}
    with closing(admin.connect(path)) as db:
        row = db.execute('''SELECT t.*,o.personalize,o.action_url,l.blocks,l.theme,
                              (SELECT MAX(revision) FROM customer_templates x WHERE x.tenant=t.tenant AND x.id=t.id) AS latest
                            FROM customer_templates t
                            LEFT JOIN suite_template_options o ON o.tenant=t.tenant AND o.template=t.id AND o.revision=t.revision
                            LEFT JOIN suite_template_layouts l ON l.tenant=t.tenant AND l.template=t.id AND l.revision=t.revision
                            WHERE t.tenant=? AND t.id=? AND (? IS NULL OR t.revision=?)
                            ORDER BY t.revision DESC LIMIT 1''', (tenant, template, revision, revision)).fetchone()
        if row is None:
            raise ValueError('Template unavailable.')
        font = db.execute('SELECT font FROM workspace_design_fonts WHERE tenant=? AND template=? AND revision=?',
                          (tenant,template,row['revision'])).fetchone()
    if row['blocks']:
        blocks = json.loads(row['blocks'])
    else:
        blocks = []
        for kind, key in (('heading', 'heading'), ('text', 'body'), ('button', 'button')):
            if row[key]:
                block = {'type': kind, 'text': row[key]}
                if kind == 'button':
                    block['url'] = row['action_url'] or ''
                blocks.append(block)
    return {'id': row['id'], 'name': row['name'], 'subject': row['subject'], 'revision': row['revision'],
            'base_revision': row['latest'], 'font':font[0] if font else 'arial',
            'personalize': bool(row['personalize']), 'theme': row['theme'] or 'indigo', 'blocks': blocks}


def library(path, tenant):
    with closing(admin.connect(path)) as db:
        rows = db.execute('SELECT id,name,block FROM suite_block_library WHERE tenant=? ORDER BY name', (tenant,))
        return [{'id': row['id'], 'name': row['name'], 'block': json.loads(row['block'])} for row in rows]


def change_library(path, tenant, form, *, commercial=False):
    operation = form.get('operation')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if operation == 'save':
            name = customer.nonempty(form.get('name', ''), 80)
            blocks = design_blocks(form.get('blocks', ''), allow_empty_content=True, commercial=commercial)
            if len(blocks) != 1:
                raise ValueError('Save one block at a time.')
            require_images(db, tenant, blocks)
            if db.execute('SELECT COUNT(*) FROM suite_block_library WHERE tenant=?', (tenant,)).fetchone()[0] >= 100:
                raise ValueError('The workspace block library holds up to 100 blocks.')
            id_value = secrets.token_hex(16)
            db.execute('INSERT INTO suite_block_library VALUES (?,?,?,?)',
                       (tenant, id_value, name, json.dumps(blocks[0], separators=(',', ':'))))
        elif operation == 'remove':
            result = db.execute('DELETE FROM suite_block_library WHERE tenant=? AND id=?', (tenant, form.get('id', '')))
            if not result.rowcount:
                raise ValueError('Saved block unavailable.')
        else:
            raise ValueError('Unknown block library action.')
        admin.audit(db, tenant, 'suite_block_library', operation)


def paragraphs(value):
    return ''.join(f'<p>{escape(line)}</p>' for line in value.splitlines() if line)


def columns(first, second):
    style = 'display:inline-block;width:100%;max-width:260px;vertical-align:top;text-align:left'
    return (f'<div style="text-align:center"><div style="{style}">{first}</div> '
            f'<div style="{style}">{second}</div></div>')


def image_content_id(ident):
    return b32encode(bytes.fromhex(ident)).decode('ascii').rstrip('=').lower() + '@esp.test'


def picture(ident, alt, width, example):
    source = f'/templates/images/{ident}' if example else f'cid:{image_content_id(ident)}'
    return (f'<img src="{source}" alt="{escape(alt, quote=True)}" width="{width}" '
            'style="display:block;width:100%;max-width:100%;height:auto">')


def render_layout(blocks, merge, theme, *, example=False, font='arial'):
    plain, markup = [], []
    accent = THEMES[theme]
    for block in blocks:
        kind = block['type']
        if kind == 'divider':
            plain.append('---')
            markup.append('<hr>')
            continue
        if kind == 'spacer':
            markup.append('<div aria-hidden="true" style="height:24px;line-height:24px">&nbsp;</div>')
            continue
        if kind == 'social':
            links = [(name, block[name]) for name in SOCIAL_HOSTS if block[name]]
            plain.extend(f'{name}: {url}' for name, url in links)
            anchors = ' · '.join(f'<a href="{escape(url, quote=True)}">{name}</a>' for name, url in links)
            markup.append(f'<p>{anchors}</p>')
            continue
        if kind in IMAGE_FIELDS:
            alt = merge(block['alt'])
            plain.append(alt)
            first = picture(block['image'], alt, 600 if kind in {'image', 'linked-image'} else 260, example)
            if kind == 'linked-image':
                plain[-1] += ': ' + block['url']
                markup.append(f'<p><a href="{escape(block["url"], quote=True)}">{first}</a></p>')
            elif kind == 'image':
                markup.append(f'<p>{first}</p>')
            elif kind == 'image-pair':
                second_alt = merge(block['alt2'])
                plain.append(second_alt)
                markup.append(columns(first, picture(block['image2'], second_alt, 260, example)))
            else:
                description = merge(block['text'])
                plain.append(description)
                markup.append(columns(first, paragraphs(description)))
            continue
        text = merge(block['text'])
        safe = escape(text)
        url = block.get('url')
        plain.append(f'{text}: {url}' if url else text)
        if kind in {'header', 'footer', 'callout', 'article'}:
            title = merge(block['title'])
            plain.insert(len(plain) - 1, title)
            tag = 'h1' if kind == 'header' else 'h2'
            title_markup = f'<{tag} style="font-size:20px">{escape(title)}</{tag}>'
            style = {'header': f'border-bottom:2px solid {accent}', 'footer': 'border-top:1px solid #ccd2dc;color:#45536e',
                     'callout': 'background:#eef2f8;padding:12px 16px', 'article': 'border-bottom:1px solid #ccd2dc'}[kind]
            link = f'<p><a href="{escape(url, quote=True)}">Read more</a></p>' if url else ''
            markup.append(f'<div style="{style}">{title_markup}{paragraphs(text)}{link}</div>')
        elif kind == 'heading':
            markup.append(f'<h1 style="font-size:24px">{safe}</h1>')
        elif kind == 'text':
            markup.append(paragraphs(text))
        elif kind in COLUMN_LAYOUTS:
            weights = COLUMN_LAYOUTS[kind]
            values = [merge(block[key]) for key in TEXT_FIELDS[kind]]
            plain.extend(values[1:])
            cells = []
            for value, weight in zip(values, weights):
                width = 520 * weight // sum(weights)
                cells.append(f'<div style="display:inline-block;width:100%;max-width:{width}px;vertical-align:top;text-align:left">{paragraphs(value)}</div>')
            markup.append('<div style="text-align:center">' + ''.join(cells) + '</div>')
        elif kind == 'columns':
            other = merge(block['text2'])
            plain.append(other)
            markup.append(columns(paragraphs(text), paragraphs(other)))
        elif kind in {'list', 'numbered'}:
            items = [line for line in text.splitlines() if line.strip()]
            tag = 'ol' if kind == 'numbered' else 'ul'
            plain[-1] = '\n'.join(f'{index}.' + ' ' + line if kind == 'numbered' else f'• {line}'
                                  for index, line in enumerate(items, 1))
            entries = ''.join(f'<li>{escape(line)}</li>' for line in items)
            markup.append(f'<{tag}>{entries}</{tag}>')
        elif kind == 'quote':
            markup.append(f'<blockquote style="border-left:3px solid {accent};padding-left:16px">'
                          f'{paragraphs(text)}</blockquote>')
        elif kind == 'link':
            markup.append(f'<p><a href="{escape(url, quote=True)}">{safe}</a></p>')
        elif url:
            markup.append(f'<p><a href="{escape(url, quote=True)}" style="background:{accent};color:#fff;'
                          f'display:inline-block;padding:10px 16px;border-radius:6px;text-decoration:none">{safe}</a></p>')
        else:
            markup.append(f'<p><strong>{safe}</strong></p>')
    return '\n\n'.join(plain), email_wrapper(''.join(markup),font)


def email_wrapper(markup,font='arial'):
    return f'<div style="max-width:600px;padding:24px;margin:auto;font-family:{FONTS[font]}">{markup}</div>'


def render(db, tenant, row, recipient, *, example=False, inline_images=None, subject=None):
    option = db.execute('''SELECT format,personalize,action_url FROM suite_template_options
                           WHERE tenant=? AND template=? AND revision=?''',
                        (tenant, row['id'], row['revision'])).fetchone()
    profile = None if example else db.execute(
        'SELECT first_name FROM suite_contact_profiles WHERE tenant=? AND recipient=?', (tenant, recipient)
    ).fetchone()
    values = {'email': recipient, 'first_name': 'Alex' if example else (profile['first_name'] if profile and profile['first_name'] else 'there')}

    def merge(value):
        if option and option['personalize']:
            return MARKER.sub(lambda match: values[match[1]], value)
        return value

    subject = merge(subject or row['subject'])
    pasted = imported_html(db, tenant, row['id'], row['revision'])
    if pasted:
        # Imported HTML was cleaned when saved. Merge values are escaped for HTML and left plain in the text part.
        merged = values if option and option['personalize'] else {}
        markup = pasted['html'] if not merged else MARKER.sub(
            lambda match: escape(merged.get(match[1].strip(), ''), quote=True), pasted['html'])
        return subject, merge(pasted['plain']), markup
    layout = db.execute('SELECT blocks,theme FROM suite_template_layouts WHERE tenant=? AND template=? AND revision=?',
                        (tenant, row['id'], row['revision'])).fetchone()
    if layout:
        font = db.execute('SELECT font FROM workspace_design_fonts WHERE tenant=? AND template=? AND revision=?',
                          (tenant,row['id'],row['revision'])).fetchone()
        blocks = json.loads(layout['blocks'])
        if inline_images is not None:
            for ident in image_ids(blocks):
                image = read_image(db, tenant, ident)
                if image is None:
                    raise ValueError('An image in the pinned template is unavailable.')
                inline_images[ident] = image
        plain, markup = render_layout(blocks, merge, layout['theme'], example=example, font=font[0] if font else 'arial')
        return subject, plain, markup
    heading, body, label = (merge(row[name]) for name in ('heading', 'body', 'button'))
    link = option['action_url'] if option else None
    action = f'{label}: {link}' if link else label
    plain = '\n\n'.join(part for part in (heading, body, action) if part)
    markup = None
    if option and option['format'] == 'html':
        title = f'<h1 style="font-size:24px">{escape(heading)}</h1>' if heading else ''
        paragraphs = ''.join(f'<p>{escape(line)}</p>' for line in body.splitlines() if line)
        button = f'<p><a href="{escape(link, quote=True)}">{escape(label)}</a></p>' if link else ''
        if label and not link:
            button = f'<p><strong>{escape(label)}</strong></p>'
        markup = email_wrapper(title + paragraphs + button)
    return subject, plain, markup


def imported_html(db, tenant, template, revision):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='suite_template_html'").fetchone():
        return None
    return db.execute('SELECT html,plain FROM suite_template_html WHERE tenant=? AND template=? AND revision=?',
                      (tenant, template, revision)).fetchone()


def previews(path, tenant):
    with closing(admin.connect(path)) as db:
        rows = db.execute('SELECT * FROM customer_templates WHERE tenant=? ORDER BY id,revision DESC', (tenant,)).fetchall()
        papers = {(paper['id'], paper['revision']): paper for paper in paper_rows(db, tenant, latest=False)}
        return [dict(row) | {'sample': render(db, tenant, row, SAMPLE, example=True),
                             'paper': papers.get((row['id'], row['revision']))} for row in rows]


def paper_rows(db, tenant, *, latest=True):
    """Template blocks for script-free thumbnails. Plain templates are described as heading, text and button blocks."""
    query = """SELECT t.id,t.name,t.subject,t.revision,t.heading,t.body,t.button,o.action_url,l.blocks,l.theme,
                      EXISTS(SELECT 1 FROM suite_template_html h WHERE h.tenant=t.tenant AND h.template=t.id
                             AND h.revision=t.revision) AS pasted
               FROM customer_templates t
               LEFT JOIN suite_template_options o ON o.tenant=t.tenant AND o.template=t.id AND o.revision=t.revision
               LEFT JOIN suite_template_layouts l ON l.tenant=t.tenant AND l.template=t.id AND l.revision=t.revision
               WHERE t.tenant=?"""
    if latest:
        query += ' AND t.revision=(SELECT MAX(x.revision) FROM customer_templates x WHERE x.tenant=t.tenant AND x.id=t.id)'
    result = []
    for row in db.execute(query + ' ORDER BY t.name COLLATE NOCASE,t.id,t.revision DESC', (tenant,)):
        if row['pasted']:
            blocks = [{'type': 'heading', 'text': row['name']}, {'type': 'text', 'text': row['body'][:400]}]
        elif row['blocks']:
            blocks = json.loads(row['blocks'])
        else:
            blocks = [{'type': kind, 'text': row[key], **({'url': row['action_url'] or ''} if kind == 'button' else {})}
                      for kind, key in (('heading', 'heading'), ('text', 'body'), ('button', 'button')) if row[key]]
        result.append({'id': row['id'], 'name': row['name'], 'subject': row['subject'], 'revision': row['revision'],
                       'theme': row['theme'] if row['theme'] in THEMES else 'indigo', 'blocks': blocks,
                       'html': bool(row['pasted'])})
    return result


def papers(path, tenant):
    with closing(admin.connect(path)) as db:
        return paper_rows(db, tenant)


def revision_papers(path, tenant):
    """Every saved revision keyed by template and revision, so a campaign previews the exact email it uses."""
    with closing(admin.connect(path)) as db:
        return {(row['id'], row['revision']): row for row in paper_rows(db, tenant, latest=False)}
