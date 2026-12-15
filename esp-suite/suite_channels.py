"""Tenant-scoped SMS and WhatsApp rehearsal with independent consent."""

from contextlib import closing
from time import time
import re

import customer
from model import admin, new_id

CHANNELS = {'sms': 'SMS', 'whatsapp': 'WhatsApp'}
PHONE = re.compile(r'\+120255501[0-9]{2}')
SCHEMA = (
    """CREATE TABLE suite_phone_consent (
        tenant TEXT NOT NULL REFERENCES v18_tenants(id), channel TEXT NOT NULL,
        phone TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('granted','withdrawn')),
        source TEXT NOT NULL, PRIMARY KEY(tenant,channel,phone)
    )""",
    """CREATE TABLE suite_channel_drafts (
        tenant TEXT NOT NULL REFERENCES v18_tenants(id), channel TEXT NOT NULL, id TEXT NOT NULL,
        name TEXT NOT NULL, phone TEXT NOT NULL, body TEXT NOT NULL, created INTEGER NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('draft','held','cancelled')),
        PRIMARY KEY (tenant,channel,id)
    )""",
)


def records(path, tenant):
    with closing(admin.connect(path)) as db:
        consent = db.execute('SELECT * FROM suite_phone_consent WHERE tenant=? ORDER BY channel,phone LIMIT 100', (tenant,)).fetchall()
        drafts = db.execute('SELECT * FROM suite_channel_drafts WHERE tenant=? ORDER BY created DESC,id LIMIT 100', (tenant,)).fetchall()
    return consent, drafts


def apply(path, tenant, form):
    channel = form.get('channel')
    phone = form.get('phone', '')
    if channel not in CHANNELS or not PHONE.fullmatch(phone):
        raise ValueError('Choose a channel and use a fictional number from +12025550100 to +12025550199.')
    operation = form.get('operation')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if operation == 'consent':
            status = form.get('status')
            if status not in ('granted', 'withdrawn'):
                raise ValueError('Choose a consent status.')
            source = customer.nonempty(form.get('source', ''), 100)
            db.execute('''INSERT INTO suite_phone_consent VALUES (?,?,?,?,?) ON CONFLICT(tenant,channel,phone)
                          DO UPDATE SET status=excluded.status,source=excluded.source''', (tenant, channel, phone, status, source))
        elif operation in {'save-draft', 'hold', 'cancel', 'queue-draft'}:
            ident = form.get('id', '')
            if not ident and operation in ('save-draft', 'hold'):
                ident = new_id('message')
            ident = customer.slug(ident)
            old = db.execute('SELECT * FROM suite_channel_drafts WHERE tenant=? AND channel=? AND id=?',
                             (tenant, channel, ident)).fetchone()
            if operation == 'cancel':
                if not old or old['phone'] != phone:
                    raise ValueError('Channel message unavailable.')
                if old['state'] == 'cancelled':
                    return
                db.execute("UPDATE suite_channel_drafts SET state='cancelled' WHERE tenant=? AND channel=? AND id=?",
                           (tenant, channel, ident))
                admin.audit(db, tenant, 'suite_phone_channel', f'{channel}:{operation}')
                return
            if operation == 'queue-draft':
                if not old or old['phone'] != phone or old['state'] == 'cancelled':
                    raise ValueError('Channel draft unavailable.')
                name, body = old['name'], old['body']
            else:
                name = customer.nonempty(form.get('name', ''), 80)
                body = customer.nonempty(form.get('body', ''), 480 if channel == 'sms' else 1000)
            new_state = 'draft' if operation == 'save-draft' else 'held'
            if old and old['state'] != 'draft':
                if (old['name'], old['phone'], old['body'], old['state']) != (name, phone, body, new_state):
                    raise ValueError('Compose a new message after queueing or cancelling this one.')
                return
            if new_state == 'held':
                consent = db.execute('SELECT status FROM suite_phone_consent WHERE tenant=? AND channel=? AND phone=?',
                                     (tenant, channel, phone)).fetchone()
                if not consent or consent['status'] != 'granted':
                    raise ValueError(f'{CHANNELS[channel]} consent is required for this number.')
            db.execute('''INSERT INTO suite_channel_drafts VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(tenant,channel,id)
                          DO UPDATE SET name=excluded.name,phone=excluded.phone,body=excluded.body,state=excluded.state''',
                       (tenant, channel, ident, name, phone, body, int(time()), new_state))
        else:
            raise ValueError('Choose an available channel action.')
        admin.audit(db, tenant, 'suite_phone_channel', f'{channel}:{operation}')
