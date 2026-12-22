"""Local subscriber signup forms and replay-safe consent confirmation."""

from contextlib import closing
import secrets
import time

import customer
from model import admin, commercial_admin, new_id


SCHEMA = (
    """CREATE TABLE suite_signup_forms (
       tenant TEXT NOT NULL REFERENCES v18_tenants(id), id TEXT NOT NULL, public_id TEXT UNIQUE NOT NULL,
       title TEXT NOT NULL, statement TEXT NOT NULL, list TEXT, published INTEGER NOT NULL CHECK(published IN (0,1)),
       PRIMARY KEY(tenant,id), FOREIGN KEY(tenant,list) REFERENCES customer_lists(tenant,id)
    )""",
    """CREATE TABLE suite_signup_requests (
       digest TEXT PRIMARY KEY, tenant TEXT NOT NULL, form TEXT NOT NULL, recipient TEXT NOT NULL,
       statement TEXT NOT NULL, list TEXT, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, used_at INTEGER,
       FOREIGN KEY(tenant,form) REFERENCES suite_signup_forms(tenant,id),
       FOREIGN KEY(tenant,list) REFERENCES customer_lists(tenant,id)
    )""",
)
TTL = 900


def list_forms(path, tenant):
    with closing(admin.connect(path)) as db:
        return db.execute('''SELECT f.*,(SELECT COUNT(*) FROM suite_signup_requests r WHERE r.tenant=f.tenant
                              AND r.form=f.id AND r.used_at IS NOT NULL) AS confirmed
                             FROM suite_signup_forms f WHERE f.tenant=? ORDER BY f.title,f.id''', (tenant,)).fetchall()


def apply(path, tenant, form):
    operation = form.get('operation')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if operation == 'signup-form-create':
            form_id = customer.slug(form.get('id') or new_id('form'))
            title = customer.nonempty(form.get('title', ''), 80)
            statement = customer.nonempty(form.get('statement', ''), 240)
            list_id = form.get('list', '').strip() or None
            if list_id and not db.execute('SELECT 1 FROM customer_lists WHERE tenant=? AND id=?', (tenant, list_id)).fetchone():
                raise ValueError('Contact list unavailable.')
            db.execute('INSERT INTO suite_signup_forms VALUES (?,?,?,?,?,?,0)',
                       (tenant, form_id, secrets.token_urlsafe(18), title, statement, list_id))
            changed = 'created'
        elif operation in ('signup-form-publish', 'signup-form-unpublish'):
            form_id = customer.slug(form.get('id', ''))
            published = int(operation == 'signup-form-publish')
            row = db.execute('UPDATE suite_signup_forms SET published=? WHERE tenant=? AND id=?',
                             (published, tenant, form_id))
            if not row.rowcount:
                raise ValueError('Signup form unavailable.')
            changed = 'published' if published else 'unpublished'
        else:
            raise ValueError('Unknown signup form action.')
        admin.audit(db, tenant, 'suite_signup_form', changed)


def lookup_form(db, public_id):
    return db.execute('''SELECT f.* FROM suite_signup_forms f JOIN v18_tenants t ON t.id=f.tenant
                         WHERE f.public_id=? AND f.published=1 AND t.active=1''', (public_id,)).fetchone()


def get_form(path, public_id):
    with closing(admin.connect(path)) as db:
        return lookup_form(db, public_id)


def request_signup(path, public_id, form, now=None):
    address = customer.demo_address(form.get('recipient', ''))
    if form.get('consent') != 'yes':
        raise ValueError('Confirm that you want to receive these emails.')
    stamp = int(time.time()) if now is None else now
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        definition = lookup_form(db, public_id)
        if definition is None:
            raise ValueError('Signup form unavailable.')
        tenant = definition['tenant']
        if db.execute('SELECT 1 FROM suppressions WHERE tenant=? AND recipient=?', (tenant, address)).fetchone():
            return None
        token = secrets.token_urlsafe(32)
        db.execute('INSERT INTO suite_signup_requests VALUES (?,?,?,?,?,?,?,?,NULL)',
                   (commercial_admin.digest(token), tenant, definition['id'], address, definition['statement'],
                    definition['list'], stamp, stamp + TTL))
        return token


def confirm_signup(path, token, now=None):
    digest = commercial_admin.digest(token)
    stamp = int(time.time()) if now is None else now
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('''SELECT r.*, f.published, t.active FROM suite_signup_requests r
                            JOIN suite_signup_forms f ON f.tenant=r.tenant AND f.id=r.form
                            JOIN v18_tenants t ON t.id=r.tenant WHERE r.digest=?''', (digest,)).fetchone()
        if row and row['used_at'] is not None:
            return
        if row is None or row['expires_at'] <= stamp or not row['published'] or not row['active']:
            raise ValueError('This confirmation is unavailable or expired.')
        tenant, address = row['tenant'], row['recipient']
        # Refuse a late suppression and preserve the consent source in the shared ledger.
        customer.save_contact(db, tenant, {'recipient': address, 'status': 'granted',
                                          'source': 'Signup form ' + row['form']})
        if row['list']:
            db.execute('INSERT OR IGNORE INTO customer_list_members VALUES (?,?,?)', (tenant, row['list'], address))
        db.execute('UPDATE suite_signup_requests SET used_at=? WHERE digest=?', (stamp, digest))
        admin.audit(db, tenant, 'suite_signup_confirmed', 'granted')


def export_table(path, tenant, form_id):
    """(title, headers, rows, pdf report) of signup requests for one form, or None."""
    from datetime import datetime, timezone
    stamp = lambda value: datetime.fromtimestamp(value, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if value else ''
    now = int(time.time())
    with closing(admin.connect(path)) as db:
        form = db.execute('SELECT * FROM suite_signup_forms WHERE tenant=? AND id=?', (tenant, form_id)).fetchone()
        if form is None:
            return None
        records = db.execute('''SELECT r.recipient,r.created_at,r.used_at,r.expires_at,l.name AS list_name
                                FROM suite_signup_requests r LEFT JOIN customer_lists l ON l.tenant=r.tenant AND l.id=r.list
                                WHERE r.tenant=? AND r.form=? ORDER BY r.created_at''', (tenant, form_id)).fetchall()
    rows = []
    for row in records:
        status = 'confirmed' if row['used_at'] else ('expired' if row['expires_at'] <= now else 'pending')
        rows.append([row['recipient'], status, stamp(row['created_at']), stamp(row['used_at']), row['list_name'] or 'All contacts'])
    confirmed = sum(1 for row in rows if row[1] == 'confirmed')
    report = [('title', form['title']), ('muted', f'{len(rows)} signup requests · {confirmed} confirmed'), ('rule',)]
    report += [('text', f'{row[0]} · {row[1]} · requested {row[2]}' + (f' · confirmed {row[3]}' if row[3] else '')) for row in rows]
    return form['title'], ['email', 'status', 'requested_utc', 'confirmed_utc', 'list'], rows, report
