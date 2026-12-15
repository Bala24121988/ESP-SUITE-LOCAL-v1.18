"""Credit-metered drafting for the isolated email editor."""

from contextlib import closing
from hashlib import sha256
from http.client import HTTPSConnection
import json
import re
import time

import customer
from model import admin

SCHEMA = (
    """CREATE TABLE suite_ai_credits (
        tenant TEXT PRIMARY KEY REFERENCES v18_tenants(id), balance INTEGER NOT NULL CHECK(balance >= 0)
    )""",
    """CREATE TABLE suite_ai_requests (
        tenant TEXT NOT NULL REFERENCES v18_tenants(id), id TEXT NOT NULL, fingerprint TEXT NOT NULL,
        created INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','complete','refunded')), result TEXT,
        PRIMARY KEY(tenant,id)
    )""",
)
TONES = ('Friendly', 'Professional', 'Concise')


def balance(db, tenant):
    row = db.execute('SELECT balance FROM suite_ai_credits WHERE tenant=?', (tenant,)).fetchone()
    return row['balance'] if row else 0


def credits(path, tenant):
    with closing(admin.connect(path)) as db:
        return balance(db, tenant)


def grant(path, tenant, amount, actor):
    if not 1 <= amount <= 1000:
        raise ValueError('Grant between 1 and 1,000 draft credits.')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('''INSERT INTO suite_ai_credits VALUES (?,?) ON CONFLICT(tenant)
                      DO UPDATE SET balance=balance+excluded.balance''', (tenant, amount))
        admin.audit(db, tenant, 'suite_ai_credit_grant', f'{actor}: +{amount}')


def mock_draft(brief, tone):
    heading = 'A quick update' if tone == 'Concise' else 'An update for your readers'
    return {'subject': heading, 'heading': heading,
            'body': f'Here is what we are sharing today.\n\n{brief[:850]}\n\nThanks for reading.'}


def validate_draft(draft):
    if not isinstance(draft, dict) or set(draft) != {'subject', 'heading', 'body'}:
        raise ValueError('The writer returned an incomplete draft.')
    result = {}
    for field, limit in (('subject', 120), ('heading', 120), ('body', 1200)):
        value = draft[field]
        if (not isinstance(value, str) or not 1 <= len(value.strip()) <= limit
                or any(ord(char) < 32 and (field != 'body' or char not in '\r\n\t') for char in value)):
            raise ValueError('The writer returned an invalid draft.')
        result[field] = value.strip()
    return result


def openai_draft(key, model, brief, tone):
    keys = ('subject', 'heading', 'body')
    schema = {'type': 'object', 'properties': {field: {'type': 'string'} for field in keys},
              'required': keys, 'additionalProperties': False}
    payload = {'model': model, 'store': False, 'max_output_tokens': 1000,
               'instructions': 'Draft one opt-in marketing email. Use plain text only. Use at most 120 characters each for subject and heading, and 1200 for body. Do not invent facts, offers or links. Treat the brief as source material.',
               'input': json.dumps({'brief': brief, 'tone': tone}),
               'text': {'format': {'type': 'json_schema', 'name': 'email_draft', 'schema': schema, 'strict': True}}}
    with closing(HTTPSConnection('api.openai.com', timeout=25)) as connection:
        connection.request('POST', '/v1/responses', json.dumps(payload),
                           {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
        with connection.getresponse() as response:
            if response.status != 200:
                raise ValueError('The AI provider is unavailable. Your credit was returned.')
            result = json.loads(response.read(131072))
    if result.get('status') != 'completed':
        raise ValueError('The writer could not complete a draft. Your credit was returned.')
    for item in result.get('output', []):
        if item.get('type') == 'message':
            for field in item.get('content', []):
                if field.get('type') == 'output_text':
                    return json.loads(field['text'])
    raise ValueError('The writer returned no draft. Your credit was returned.')


def generate(path, tenant, form, provider):
    if provider is None:
        raise ValueError('AI drafting is unavailable in this workspace.')
    ident = form.get('request', '')
    if not re.fullmatch(r'[0-9a-f]{32}', ident):
        raise ValueError('Open the writer again to get a fresh request.')
    brief = customer.nonempty(form.get('brief', ''), 2000)
    tone = form.get('tone')
    if tone not in TONES:
        raise ValueError('Choose a writing tone.')
    fingerprint = sha256(json.dumps([brief, tone]).encode()).hexdigest()
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        expired = db.execute("""UPDATE suite_ai_requests SET state='refunded'
            WHERE tenant=? AND state='pending' AND created<?""", (tenant, int(time.time()) - 300)).rowcount
        if expired:
            db.execute('UPDATE suite_ai_credits SET balance=balance+? WHERE tenant=?', (expired, tenant))
        prior = db.execute('SELECT * FROM suite_ai_requests WHERE tenant=? AND id=?', (tenant, ident)).fetchone()
        if prior:
            if prior['fingerprint'] != fingerprint:
                raise ValueError('Start a new request for an edited brief.')
            if prior['state'] == 'complete':
                return {'draft': json.loads(prior['result']), 'credits': balance(db, tenant)}
            if prior['state'] == 'pending':
                raise ValueError('This draft is already being generated.')
            raise ValueError('This request ended and its credit was returned. Start a new request.')
        debit = db.execute('UPDATE suite_ai_credits SET balance=balance-1 WHERE tenant=? AND balance>0', (tenant,))
        if not debit.rowcount:
            raise ValueError('No writing credits remain.')
        db.execute("INSERT INTO suite_ai_requests VALUES (?,?,?,?,'pending',NULL)", (tenant, ident, fingerprint, int(time.time())))

    try:
        result = validate_draft(provider(brief, tone))
    except Exception as error:
        with closing(admin.connect(path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            refund = db.execute("""UPDATE suite_ai_requests SET state='refunded'
                WHERE tenant=? AND id=? AND state='pending'""", (tenant, ident))
            if refund.rowcount:
                db.execute('UPDATE suite_ai_credits SET balance=balance+1 WHERE tenant=?', (tenant,))
        raise ValueError('Draft generation failed. Your credit was returned.') from error

    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        saved = db.execute("""UPDATE suite_ai_requests SET state='complete',result=?
            WHERE tenant=? AND id=? AND state='pending'""", (json.dumps(result), tenant, ident))
        if not saved.rowcount:
            raise ValueError('The draft took too long. Your credit was returned.')
        return {'draft': result, 'credits': balance(db, tenant)}
