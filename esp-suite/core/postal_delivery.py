"""Record signed native Postal delivery for an already-bound receipt."""

import re
import time

import admission
from postal_events import authenticate_event

TOKEN = re.compile(r'[0-9A-Za-z]{16}')


def ingest(db, raw, signature, key_id, expected_key_id, public_key):
    event = authenticate_event(raw, signature, key_id, expected_key_id, public_key)
    if event.get('event') != 'MessageSent':
        return {'status': 'ignored'}
    payload = event.get('payload')
    if not isinstance(payload, dict) or payload.get('status') != 'Sent':
        raise ValueError('Invalid native Postal delivery status')
    message = payload.get('message')
    if not isinstance(message, dict) or message.get('direction') != 'outgoing':
        raise ValueError('Invalid native Postal message reference')
    postal_id, token = str(message.get('id')), message.get('token')
    if (not re.fullmatch(r'[1-9][0-9]{0,18}', postal_id)
            or not isinstance(token, str) or not TOKEN.fullmatch(token)):
        raise ValueError('Invalid native Postal delivery receipt')
    sender, recipient = admission.mailbox(message.get('from')), admission.mailbox(message.get('to'))
    if db.in_transaction:
        raise ValueError('Delivery recording requires an independent transaction')
    with db:
        db.execute('BEGIN IMMEDIATE')
        matches = db.execute('''
            SELECT s.id, s.tenant, s.state
            FROM v18_submissions s JOIN v18_dispatch d ON d.submission = s.id
            WHERE s.postal_id = ? AND s.postal_token = ? AND s.sender = ? AND s.recipient = ?
              AND d.state = 'accepted' AND d.postal_id = s.postal_id
        ''', (postal_id, token, sender, recipient)).fetchmany(2)
        if len(matches) != 1:
            raise ValueError('Unmatched or ambiguous Postal delivery')
        submission, tenant, state = matches[0]
        if state == 'delivered':
            return {'status': 'duplicate'}
        if state != 'accepted':
            raise ValueError('Reservation is not eligible for a delivered transition')
        db.execute("UPDATE v18_submissions SET state = 'delivered' WHERE id = ?", (submission,))
        db.execute("INSERT INTO v18_audit(tenant,action,result,ts) VALUES (?,'postal_delivery','delivered',?)",
                   (tenant, int(time.time())))
    return {'status': 'delivered'}
