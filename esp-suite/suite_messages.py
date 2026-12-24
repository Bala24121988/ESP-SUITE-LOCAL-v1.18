"""Held submission inbox for the local ESP suite."""

from contextlib import closing
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formatdate
from hashlib import sha256
from http import HTTPStatus
import json
import re
import time

import customer
from customer import admission
from model import admin, commercial_admin
from one_click import unsubscribe_headers
import suite_plans
import suite_engagement
import suite_templates


SCHEMA = """
CREATE TABLE suite_message_data (
    submission TEXT PRIMARY KEY REFERENCES v18_submissions(id),
    request_hash TEXT NOT NULL, recipient TEXT NOT NULL, message BLOB NOT NULL
);
"""
CLIENT_ID = re.compile(r'[A-Za-z0-9_-]{1,80}')
JSON_FIELDS = {'request_id', 'sender', 'recipient', 'subject', 'body'}
API_BUSY_TIMEOUT_MS = 1000


class MessageError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def object_pairs(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError('Duplicate JSON field.')
    return values


def parse(body):
    try:
        fields = json.loads(body.decode('utf-8'), object_pairs_hook=object_pairs)
    except (ValueError, RecursionError) as error:
        raise ValueError('Send a UTF-8 JSON object.') from error
    if not isinstance(fields, dict) or set(fields) != JSON_FIELDS or not all(isinstance(v, str) for v in fields.values()):
        raise ValueError('Provide request_id, sender, recipient, subject and body strings.')
    if not CLIENT_ID.fullmatch(fields['request_id']):
        raise ValueError('Use 1–80 letters, numbers, underscores or hyphens for request_id.')
    return fields


def reserve(path, key, fields, *, commercial=False, unsubscribe_origin=None):
    sender = customer.workspace_address(fields['sender'], commercial=commercial)
    recipient = customer.workspace_address(fields['recipient'], commercial=commercial)
    subject = customer.nonempty(fields['subject'], 120)
    text = customer.nonempty(fields['body'], 4000)
    with closing(admin.connect(path)) as db, db:
        db.execute(f'PRAGMA busy_timeout={API_BUSY_TIMEOUT_MS}')
        db.execute('BEGIN IMMEDIATE')
        credential = admin.authenticate(db, key, 'api')
        if credential is None:
            raise MessageError(HTTPStatus.UNAUTHORIZED, 'Use an active API key.')
        return reserve_message(db, credential, 'api:' + fields['request_id'], sender,
                               recipient, subject, text, int(time.time()), unsubscribe_origin=unsubscribe_origin)


def reserve_message(db, credential, request_id, sender, recipient, subject, text, now, *, unsubscribe_origin=None,
                    html_body=None, inline_images=None):
    tenant = credential['tenant']
    if any(ord(char) < 32 or ord(char) == 127 for char in subject):
        raise ValueError('Use a single-line subject.')
    mime = EmailMessage(policy=SMTP)
    mime['From'] = sender
    mime['To'] = recipient
    mime['Subject'] = subject
    mime.set_content(text)
    if html_body:
        mime.add_alternative(html_body, subtype='html')
        # Keep the canonical MIME digest stable over a retry.
        boundary = sha256(json.dumps([sender, recipient, subject, text, html_body]).encode()).hexdigest()
        mime.set_boundary('esp-' + boundary)
        if inline_images:
            html_part = mime.get_payload()[-1]
            for ident, image in inline_images.items():
                content_id = suite_templates.image_content_id(ident)
                html_part.add_related(image['content'], maintype='image', subtype=image['subtype'],
                                      cid=f'<{content_id}>', disposition='inline')
            html_part.set_boundary('esp-images-' + boundary)
    raw = mime.as_bytes()
    admission.validate_message(raw, sender, recipient)
    fingerprint = sha256(raw).hexdigest()
    ident = sha256(f"suite:{tenant}:{request_id}".encode()).hexdigest()[:32]
    prior = db.execute('''SELECT m.request_hash,
                           CASE WHEN s.state IN ('delivered','failed') THEN s.state ELSE d.state END AS state,
                           r.submission IS NOT NULL AS rehearsed
                         FROM suite_message_data m JOIN v18_dispatch d ON d.submission=m.submission
                         JOIN v18_submissions s ON s.id=m.submission
                         LEFT JOIN suite_lab_rehearsals r ON r.submission=s.id
                         WHERE s.tenant=? AND m.submission=?''', (tenant, ident)).fetchone()
    if prior:
        if prior['request_hash'] != fingerprint:
            raise MessageError(HTTPStatus.CONFLICT, 'This request ID already has different content.')
        return status_result(ident, prior), False
    suite_plans.enforce(db, tenant, now)
    admission.recipient_policy(db, credential, sender, recipient, now)
    # Receivers expect Date and Message-ID; without them Gmail adds its own and filters treat the mail as less trustworthy.
    # Both are set after the retry fingerprint. The ID is stable per request, on the sender's domain.
    mime['Date'] = formatdate(now, usegmt=True)
    mime['Message-ID'] = f'<{ident}@{sender.rsplit("@", 1)[-1]}>'
    if unsubscribe_origin:
        token = commercial_admin.issue_optout_token(db, tenant, recipient, now)
        headers = unsubscribe_headers(unsubscribe_origin, token)
        for name, value in headers.items():
            mime[name] = value
        if request_id.startswith('campaign:'):
            # Add the per-recipient link after calculating the stable retry fingerprint.
            link = headers['List-Unsubscribe'].strip('<>') + '/confirm'
            campaign = suite_engagement.campaign_of(request_id)
            for part in mime.walk():
                if part.get_content_type() == 'text/plain':
                    part.set_content(text.rstrip() + '\n\nUnsubscribe: ' + link)
                elif part.get_content_type() == 'text/html':
                    # Tracking runs before the footer is added, so the unsubscribe link is never rewritten.
                    tracked = suite_engagement.instrument(db, tenant, campaign, recipient, html_body,
                                                          unsubscribe_origin, now) if campaign else html_body
                    footer = f'<p><a href="{link}">Unsubscribe</a></p>'
                    part.set_content(tracked.removesuffix('</body></html>') + footer + '</body></html>', subtype='html')
    raw = mime.as_bytes()
    admission.validate_message(raw, sender, recipient)
    content_hash = sha256(raw).hexdigest()
    db.execute('''INSERT INTO v18_submissions
                  (id,tenant,state,created_at,credential,channel,sender,recipient,content_hash)
                  VALUES (?,?,'reserved',?,?,'api',?,?,?)''',
               (ident, tenant, now, credential['id'], sender, recipient, content_hash))
    db.execute("INSERT INTO v18_dispatch (submission,state,created_at,updated_at) VALUES (?,'held',?,?)",
               (ident, now, now))
    db.execute("INSERT INTO v18_usage (tenant,ts,recipients,channel) VALUES (?,?,1,'api')", (tenant, now))
    db.execute('INSERT INTO suite_message_data VALUES (?,?,?,?)', (ident, fingerprint, recipient, raw))
    admin.audit(db, tenant, 'suite_message_held', 'held')
    return {'id': ident, 'state': 'held'}, True


def queue_workspace_message(db, tenant, key, request_id, sender, recipient, template, revision, now, *,
                            unsubscribe_origin=None, marketing=False):
    credential = customer.require_api_key(db, tenant, key)
    return queue_template(db, credential, request_id, sender, recipient, template, revision, now,
                          unsubscribe_origin=unsubscribe_origin if marketing else None)


def queue_template(db, credential, request_id, sender, recipient, template, revision, now, *, unsubscribe_origin=None):
    row = db.execute('''SELECT * FROM customer_templates
                        WHERE tenant=? AND id=? AND revision=?''', (credential['tenant'], template, revision)).fetchone()
    images = {}
    campaign = suite_engagement.campaign_of(request_id)
    chosen = suite_engagement.options(db, credential['tenant'], campaign)['subject'] if campaign else None
    subject, text, html_body = suite_templates.render(db, credential['tenant'], row, recipient, inline_images=images,
                                                      subject=chosen)
    if html_body:
        html_body = f'<!doctype html><html lang="en"><meta charset="utf-8"><body>{html_body}</body></html>'
    return reserve_message(db, credential, request_id, sender, recipient, subject, text, now, html_body=html_body,
                           unsubscribe_origin=unsubscribe_origin, inline_images=images)[0]['id']


def status_result(ident, row):
    result = {'id': ident, 'state': row['state']}
    if row['rehearsed']:
        result['simulation'] = True
    return result


def message_status(path, key, ident):
    with closing(admin.connect(path)) as db:
        db.execute(f'PRAGMA busy_timeout={API_BUSY_TIMEOUT_MS}')
        credential = admin.authenticate(db, key, 'api')
        if credential is None:
            raise MessageError(HTTPStatus.UNAUTHORIZED, 'Use an active API key.')
        row = db.execute('''SELECT s.id,CASE WHEN s.state IN ('delivered','failed') THEN s.state ELSE d.state END AS state,
                               r.submission IS NOT NULL AS rehearsed
                            FROM suite_message_data m JOIN v18_submissions s ON s.id=m.submission
                            JOIN v18_dispatch d ON d.submission=s.id LEFT JOIN suite_lab_rehearsals r ON r.submission=s.id
                            WHERE s.tenant=? AND s.id=?''',
                         (credential['tenant'], ident)).fetchone()
        return status_result(row['id'], row) if row else None


def list_messages(path, tenant):
    with closing(admin.connect(path)) as db:
        return db.execute('''SELECT s.id,m.recipient,d.updated_at,
                               CASE WHEN s.state IN ('delivered','failed') THEN s.state ELSE d.state END AS state,
                               r.submission IS NOT NULL AS rehearsed
                             FROM suite_message_data m JOIN v18_submissions s ON s.id=m.submission
                             JOIN v18_dispatch d ON d.submission=s.id
                             LEFT JOIN suite_lab_rehearsals r ON r.submission=s.id
                             WHERE s.tenant=? ORDER BY d.updated_at DESC,s.id LIMIT 100''', (tenant,)).fetchall()
