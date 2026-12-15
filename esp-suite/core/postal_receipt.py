"""Validate one raw-send receipt and bind it atomically to its V1.8 claim."""

import base64
from hashlib import sha256
import re
import sqlite3


IDENTIFIER = re.compile(r'[0-9a-f]{32}')
TOKEN = re.compile(r'[0-9A-Za-z]{16}')
SYNTHETIC = 'd8524cda6a3662ad645a5ce3c89803e8'
IN_PROGRESS = 'postal handoff started'


def receipt_for(response, recipient):
    """Reject an ambiguous or multi-recipient response as an unknown outcome."""
    if not isinstance(response, dict) or response.get('status') != 'success':
        raise ValueError('Postal success receipt missing')
    data = response.get('data')
    messages = data.get('messages') if isinstance(data, dict) else None
    if not isinstance(messages, dict) or set(messages) != {recipient}:
        raise ValueError('Postal receipt recipient differs from the authorized envelope')
    message = messages[recipient]
    if not isinstance(message, dict):
        raise ValueError('Malformed Postal message receipt')
    postal_id, token = message.get('id'), message.get('token')
    if type(postal_id) is not int or not 0 < postal_id < 2**63 or not isinstance(token, str) or not TOKEN.fullmatch(token):
        raise ValueError('Malformed Postal message identity')
    return str(postal_id), token


def check_claim(submission, attempt, tenant, now, claim_seconds, db):
    if (not isinstance(submission, str) or not IDENTIFIER.fullmatch(submission)
            or submission == SYNTHETIC or not isinstance(tenant, str) or not tenant
            or tenant.startswith('e6-accept-')):
        raise ValueError('Invalid or held-only V1.8 reservation')
    if (type(attempt) is not int or attempt < 1 or type(claim_seconds) is not int or claim_seconds < 1
            or type(now) is not int or db.in_transaction):
        raise ValueError('Invalid dispatch claim')


def accept_receipt(db, *, submission, attempt, tenant, sender, recipient, response, now, claim_seconds):
    """Update a still-current claim once, without logging or returning its token."""
    check_claim(submission, attempt, tenant, now, claim_seconds, db)
    postal_id, token = receipt_for(response, recipient)
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('''
            SELECT d.state, d.attempts, d.updated_at, d.postal_id,
                   s.tenant, s.sender, s.recipient, s.state, s.postal_id, s.postal_token
            FROM v18_dispatch d JOIN v18_submissions s ON s.id = d.submission
            WHERE d.submission = ?
        ''', (submission,)).fetchone()
        if row is None or (row[1], *row[4:7]) != (attempt, tenant, sender, recipient):
            raise ValueError('Receipt does not match the original V1.8 claim')
        if (row[0], row[3], *row[7:]) == ('accepted', postal_id, 'accepted', postal_id, token):
            return 'already accepted'
        if (row[0], row[3], *row[7:]) != ('processing', None, 'reserved', None, None) or row[2] <= now - claim_seconds:
            raise ValueError('Receipt claim is stale, ambiguous or already bound')
        if db.execute('''
            SELECT 1 FROM v18_submissions WHERE postal_id = ? OR postal_token = ? LIMIT 1
        ''', (postal_id, token)).fetchone():
            raise ValueError('Postal receipt is already bound to another reservation')
        db.execute('''
            UPDATE v18_submissions SET state = 'accepted', postal_id = ?, postal_token = ? WHERE id = ?
        ''', (postal_id, token, submission))
        db.execute('''
            UPDATE v18_dispatch SET state = 'accepted', postal_id = ?, updated_at = ?,
                next_attempt = NULL, last_error = NULL WHERE submission = ?
        ''', (postal_id, now, submission))
    return 'accepted'


def handoff(db, job, raw, *, transport, allowed, holds_clear, clock, claim_seconds):
    """Make one attempt through an injected private adapter and reconcile its receipt.

    The caller owns the private transport and supplies the existing policy and
    delivery-hold checks. A failure after the transport boundary stays unknown.
    """
    submission, attempt = job['submission'], job['attempts'] + 1
    tenant, sender, recipient = (job[key] for key in ('tenant', 'sender', 'recipient'))
    now = clock()
    check_claim(submission, attempt, tenant, now, claim_seconds, db)
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 1048576:
        raise ValueError('Expected bounded raw MIME bytes')
    if sha256(raw).hexdigest() != job['content_hash']:
        raise ValueError('Payload differs from the claimed reservation')

    def place_on_hold():
        db.execute('''
            UPDATE v18_dispatch SET state = 'held', updated_at = ?, next_attempt = NULL, last_error = 'held'
            WHERE submission = ? AND state = 'processing' AND attempts = ?
        ''', (clock(), submission, attempt))

    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('''
            SELECT d.state, d.attempts, d.updated_at, d.last_error,
                   s.tenant, s.sender, s.recipient, s.content_hash, s.credential, s.channel, s.state
            FROM v18_dispatch d JOIN v18_submissions s ON s.id = d.submission
            WHERE d.submission = ?
        ''', (submission,)).fetchone()
        expected = (tenant, sender, recipient, job['content_hash'], job['credential'], job['channel'], 'reserved')
        if (row is None or tuple(row[:2]) != ('processing', attempt) or row[2] <= now - claim_seconds
                or tuple(row[4:]) != expected):
            raise ValueError('Postal handoff requires the current claim and canonical envelope')
        if row[3] == IN_PROGRESS:
            return 'unknown'
        if not holds_clear() or not allowed(db, job):
            place_on_hold()
            return 'held'
        db.execute('UPDATE v18_dispatch SET last_error = ? WHERE submission = ?', (IN_PROGRESS, submission))
    if not holds_clear() or not allowed(db, job):
        with db:
            db.execute('BEGIN IMMEDIATE')
            place_on_hold()
        return 'held'
    try:
        response = transport({'mail_from': sender, 'rcpt_to': [recipient],
                              'data': base64.b64encode(raw).decode('ascii')})
        return accept_receipt(db, submission=submission, attempt=attempt, tenant=tenant, sender=sender,
                              recipient=recipient, response=response, now=clock(), claim_seconds=claim_seconds)
    except (OSError, ValueError, sqlite3.Error):
        with db:
            db.execute('BEGIN IMMEDIATE')
            changed = db.execute('''
                UPDATE v18_dispatch SET state = 'unknown', updated_at = ?, next_attempt = NULL,
                    last_error = 'postal outcome unknown'
                WHERE submission = ? AND state = 'processing' AND attempts = ? AND last_error = ?
            ''', (clock(), submission, attempt, IN_PROGRESS))
            if changed.rowcount:
                db.execute("UPDATE v18_submissions SET state = 'unknown' WHERE id = ? AND state = 'reserved'",
                           (submission,))
        return 'unknown'
