"""Rehearse Postal claims and signed feedback with no external transport."""

import base64
from contextlib import closing
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import time

import customer
from model import admin
from postal_delivery import ingest as record_delivery
from postal_events import OPENSSL, ingest as record_failure
from postal_late_policy import allowed
from postal_receipt import handoff


SCHEMA = """
CREATE TABLE suite_lab_rehearsals (
    submission TEXT PRIMARY KEY REFERENCES v18_submissions(id),
    scenario TEXT NOT NULL CHECK(scenario IN ('delivery','bounce')),
    actor TEXT NOT NULL REFERENCES staff(id)
)
"""
COLUMNS = ('credential', 'channel', 'sender', 'recipient', 'content_hash', 'postal_id', 'postal_token')
CLAIM_SECONDS = 180
KEY_ID = 'esp-local-postal-lab'


def open_lab(directory):
    """Use a transient signer for a disposable demo workspace."""
    if not shutil.which(OPENSSL):
        raise ValueError('The delivery lab requires OpenSSL.')
    private_key = directory / 'lab-signing.pem'
    public_key = directory / 'lab-public.pem'
    try:
        subprocess.run([OPENSSL, 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048',
                        '-out', str(private_key)], capture_output=True, check=True, timeout=15)
        subprocess.run([OPENSSL, 'pkey', '-in', str(private_key), '-pubout', '-out', str(public_key)],
                       capture_output=True, check=True, timeout=5)
    except (subprocess.SubprocessError, OSError) as error:
        raise ValueError('Could not initialize the disposable delivery signer.') from error
    return DeliveryLab(private_key, public_key)


def fake_raw_transport(payload):
    """Return a Postal-shaped receipt from memory."""
    recipient, = payload['rcpt_to']
    customer.demo_address(payload['mail_from'])
    customer.demo_address(recipient)
    customer.admission.validate_message(base64.b64decode(payload['data'], validate=True),
                                        payload['mail_from'], recipient)
    return {'status': 'success', 'data': {'messages': {recipient: {
        'id': secrets.randbelow(2**63 - 1) + 1, 'token': secrets.token_hex(8)
    }}}}


def job_for(db, submission):
    return db.execute('''SELECT d.submission,d.attempts,d.state AS dispatch,s.tenant,s.credential,s.channel,
                                s.sender,s.recipient,s.content_hash,s.state,s.postal_id,s.postal_token,m.message,
                                r.scenario
                         FROM v18_submissions s JOIN v18_dispatch d ON d.submission=s.id
                         JOIN suite_message_data m ON m.submission=s.id
                         LEFT JOIN suite_lab_rehearsals r ON r.submission=s.id
                         WHERE s.id=?''', (submission,)).fetchone()


def claim(db, submission, scenario, actor):
    with db:
        db.execute('BEGIN IMMEDIATE')
        job = job_for(db, submission)
        if not job or not job['credential']:
            raise ValueError('Choose a held message created in this suite.')
        customer.demo_address(job['sender'])
        customer.demo_address(job['recipient'])
        if job['scenario'] and job['scenario'] != scenario:
            raise ValueError('A different rehearsal is already recorded for this submission.')
        if job['dispatch'] == 'accepted':
            return job
        if job['dispatch'] != 'held' or job['attempts'] != 0:
            raise ValueError('Only an unattempted held message can enter the lab.')
        if not allowed(db, job):
            raise ValueError('The current sending domain, credential, consent or suppression policy blocks this rehearsal.')
        db.execute('INSERT INTO suite_lab_rehearsals VALUES (?,?,?)', (submission, scenario, actor))
        db.execute("UPDATE v18_dispatch SET state='processing',attempts=1,updated_at=? WHERE submission=?",
                   (int(time.time()), submission))
        admin.audit(db, job['tenant'], 'suite_lab_attempt', scenario)
        return job


def queue_context(path, rows):
    identifiers = [row['submission'] for row in rows]
    if not identifiers:
        return {}
    placeholders = ','.join('?' for _ in identifiers)
    with closing(admin.connect(path)) as db:
        return {row['id']: row['scenario'] for row in db.execute(f'''
            SELECT s.id,r.scenario FROM v18_submissions s JOIN suite_message_data m ON m.submission=s.id
            LEFT JOIN suite_lab_rehearsals r ON r.submission=s.id
            WHERE s.credential IS NOT NULL AND s.id IN ({placeholders})
        ''', identifiers)}


def finish_failure(db, job):
    with db:
        db.execute('BEGIN IMMEDIATE')
        changed = db.execute("UPDATE v18_submissions SET state='failed' WHERE id=? AND state='accepted'",
                             (job['submission'],))
        if changed.rowcount:
            db.execute('UPDATE v18_dispatch SET updated_at=? WHERE submission=?', (int(time.time()), job['submission']))


class DeliveryLab:
    def __init__(self, private_key, public_key):
        self.private_key = Path(private_key)
        self.public_key = Path(public_key)

    def sign(self, event):
        raw = json.dumps(event, separators=(',', ':')).encode()
        try:
            result = subprocess.run([OPENSSL, 'dgst', '-sha256', '-sign', str(self.private_key)],
                                    input=raw, capture_output=True, check=True, timeout=5)
        except (subprocess.SubprocessError, OSError) as error:
            raise ValueError('The rehearsal receipt is stored. Retry the signed feedback from the queue.') from error
        return raw, base64.b64encode(result.stdout).decode('ascii')

    def rehearse(self, database, submission, scenario, actor):
        if scenario not in ('delivery', 'bounce'):
            raise ValueError('Unknown delivery rehearsal.')
        with closing(admin.connect(database)) as db:
            job = claim(db, submission, scenario, actor)
            if job['dispatch'] == 'held':
                outcome = handoff(db, job, job['message'], transport=fake_raw_transport, allowed=allowed,
                                  holds_clear=lambda: True, clock=lambda: int(time.time()), claim_seconds=CLAIM_SECONDS)
                if outcome != 'accepted':
                    return outcome
                job = job_for(db, submission)
            message = {'id': int(job['postal_id']), 'token': job['postal_token'], 'direction': 'outgoing',
                       'from': job['sender'], 'to': job['recipient']}
            if scenario == 'delivery':
                raw, signature = self.sign({'event': 'MessageSent', 'payload': {'status': 'Sent', 'message': message}})
                return record_delivery(db, raw, signature, KEY_ID, KEY_ID, self.public_key)['status']
            raw, signature = self.sign({'event': 'MessageDeliveryFailed', 'payload': {
                'status': 'HardFail', 'output': '550 5.1.1 Synthetic permanent failure', 'message': message
            }})
            outcome = record_failure(db, raw, signature, KEY_ID, KEY_ID, self.public_key)['status']
            if outcome in ('suppressed', 'duplicate'):
                finish_failure(db, job)
            return outcome
