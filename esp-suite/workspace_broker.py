"""Commission a single workspace reservation against the existing held production edge."""
import argparse
from base64 import b64encode
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import re
import sqlite3
import time

import suite_plans
from model import admin
from postal_late_policy import allowed


def readonly(path):
    db=sqlite3.connect(path.resolve(strict=True).as_uri()+'?mode=ro',uri=True)
    db.row_factory=sqlite3.Row
    return db


def sync_receipt(workspace, policy, tenant, ident, key):
    """Mirror a confirmed transport result without initiating a delivery."""
    with closing(readonly(policy)) as transport:
        binding = admin.authenticate(transport, key, 'api')
        if not binding or binding['tenant'] != tenant:
            raise ValueError('A matching transport credential is required.')
        receipt = transport.execute("""SELECT s.sender,s.recipient,s.content_hash,s.state,s.postal_id,s.postal_token
            FROM v18_submissions s JOIN v18_dispatch d ON d.submission=s.id
            WHERE s.id=? AND s.tenant=? AND s.credential=? AND s.channel='api'
            AND s.state IN ('accepted','delivered') AND d.state='accepted' AND d.postal_id=s.postal_id""",
            (ident,tenant,binding['id'])).fetchone()
    if not receipt:
        return 'no confirmed receipt'
    postal_id, token = receipt['postal_id'], receipt['postal_token']
    if not re.fullmatch(r'[1-9][0-9]{0,18}',postal_id or '') or not re.fullmatch(r'[0-9A-Za-z]{16}',token or ''):
        raise ValueError('Invalid transport receipt.')
    with closing(admin.connect(workspace)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        job = db.execute("""SELECT s.sender,s.recipient,s.content_hash,s.state,s.postal_id,s.postal_token,
            d.state AS dispatch_state,d.postal_id AS dispatch_postal_id FROM v18_submissions s
            JOIN v18_dispatch d ON d.submission=s.id WHERE s.id=? AND s.tenant=?""",(ident,tenant)).fetchone()
        if not job or tuple(job)[:3] != tuple(receipt)[:3]:
            raise ValueError('Receipt does not match the workspace envelope.')
        if job['state'] in ('accepted','delivered'):
            if (job['postal_id'],job['postal_token'],job['dispatch_state'],job['dispatch_postal_id']) != (
                    postal_id,token,'accepted',postal_id):
                raise ValueError('Conflicting workspace receipt.')
            if job['state']=='delivered' or job['state']==receipt['state']:
                return job['state']
        elif tuple(job)[3:] != ('reserved',None,None,'held',None):
            raise ValueError('Workspace reservation requires reconciliation.')
        if db.execute("SELECT 1 FROM v18_submissions WHERE id<>? AND (postal_id=? OR postal_token=?)",
                      (ident,postal_id,token)).fetchone():
            raise ValueError('Receipt already belongs to another workspace reservation.')
        db.execute('UPDATE v18_submissions SET state=?,postal_id=?,postal_token=? WHERE id=?',
                   (receipt['state'],postal_id,token,ident))
        db.execute("""UPDATE v18_dispatch SET state='accepted',postal_id=?,updated_at=?,
            next_attempt=NULL,last_error=NULL WHERE submission=?""",(postal_id,int(time.time()),ident))
        admin.audit(db,tenant,'workspace-transport-receipt',receipt['state'])
        return receipt['state']


# The edge virus-scans every message before admitting it. A cold ClamAV scan takes 15 to 60 seconds, so the
# wait must cover the scanner's own 60 second limit plus queueing; an 18 second wait abandoned every scan.
EDGE_TIMEOUT = 150
# Replies that describe the transport, not the message: retry the whole pass later instead of skipping messages.
DEFERRED_STATUSES = frozenset((429, 502, 503, 504))


class TransportDeferred(Exception):
    """The transport is busy or a dependency (scanner, broker) is unavailable. Nothing was admitted."""


def edge_request(key, fields):
    # A timeout or dropped connection leaves the outcome unknown; admit() reconciles against the transport
    # ledger on the next pass, so a retry never creates a second reservation.
    with closing(HTTPConnection('127.0.0.1',18764,timeout=EDGE_TIMEOUT)) as client:
        client.request('POST','/v1/submit',json.dumps(fields),
                       {'Authorization':'Bearer '+key,'Content-Type':'application/json'})
        with client.getresponse() as reply:
            if reply.status in DEFERRED_STATUSES:
                detail = edge_error(reply.read(2048))
                raise TransportDeferred(f'HTTP {reply.status}' + (f': {detail}' if detail else ''))
            if reply.status != 200:
                detail = edge_error(reply.read(2048))
                raise ValueError(f'Transport admission returned HTTP {reply.status}'
                                 + (f' ({detail})' if detail else '') + '. Reconcile the reservation before retrying.')
            data=json.loads(reply.read(2048))
    if (data.get('id')!=fields['id'] or data.get('state')!='reserved' or data.get('delivery')!='disabled'
            or data.get('queued') is not False or data.get('encrypted_storage') is not True):
        raise ValueError('Unexpected admission result. Verify both ledgers.')


def edge_error(body):
    """The edge's short error text, for the journal. Never echoes message content."""
    try:
        text = json.loads(body).get('error', '')
    except (ValueError, AttributeError):
        return ''
    return re.sub(r'[^A-Za-z0-9 .,:;()_-]', '', text)[:120] if isinstance(text, str) else ''


def admit(workspace, policy, tenant, ident, key, submit=edge_request):
    if not re.fullmatch('[a-f0-9]{32}',ident):
        raise ValueError('Use an exact workspace submission ID.')
    with closing(readonly(workspace)) as db, closing(readonly(policy)) as transport:
        job=db.execute("""SELECT s.*,s.id AS submission,m.message FROM v18_submissions s
            JOIN suite_message_data m ON m.submission=s.id JOIN v18_dispatch d ON d.submission=s.id
            WHERE s.tenant=? AND s.id=? AND s.state='reserved' AND d.state='held'
            AND NOT EXISTS(SELECT 1 FROM suite_lab_rehearsals r WHERE r.submission=s.id)""",(tenant,ident)).fetchone()
        if not job or not allowed(db,job):
            raise ValueError('An eligible held workspace reservation is required.')
        sender_domain = job['sender'].rsplit('@', 1)[1]
        proof = db.execute("""SELECT verification_hash FROM v18_domains
            WHERE tenant=? AND domain=? AND active=1 AND verified_at IS NOT NULL""",
            (tenant, sender_domain)).fetchone()
        # Demo domains can have a verification timestamp without a DNS challenge.
        if not proof or not re.fullmatch(r'[0-9a-f]{64}', proof[0] or ''):
            raise ValueError('The sender domain needs DNS verification by this workspace.')
        if not suite_plans.active_tenant(db,tenant):
            raise ValueError('An approved workspace is required.')
        if not suite_plans.reservation_within_plan(db,tenant,ident,int(time.time())):
            raise ValueError('The reservation exceeds the current plan allowance.')
        binding=admin.authenticate(transport,key,'api')
        if not binding or binding['tenant']!=tenant:
            raise ValueError('The transport credential must belong to the same approved tenant.')
        if sha256(job['message']).hexdigest()!=job['content_hash']:
            raise ValueError('Stored message digest does not match.')
        def reconciled():
            record=transport.execute("""SELECT s.tenant,s.credential,s.channel,s.sender,s.recipient,s.content_hash,d.state
                FROM v18_submissions s LEFT JOIN v18_dispatch d ON d.submission=s.id WHERE s.id=?""",(ident,)).fetchone()
            if record is None:
                return False
            expected=(tenant,binding['id'],'api',job['sender'],job['recipient'],job['content_hash'],'held')
            if tuple(record)!=expected:
                raise ValueError('Transport reservation differs from the held workspace record.')
            return True
        if reconciled():
            return 'already held by transport'
        submit(key,dict(id=ident,sender=job['sender'],recipient=job['recipient'],message=b64encode(job['message']).decode()))
        if not reconciled():
            raise ValueError('Transport acknowledgement needs ledger reconciliation.')
        return 'matched held reservation'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',type=Path,required=True)
    parser.add_argument('--policy',type=Path,required=True)
    parser.add_argument('--tenant',required=True)
    parser.add_argument('--submission',required=True)
    parser.add_argument('--credential-file',type=Path,required=True)
    parser.add_argument('--sync-receipt',action='store_true',help='Record a confirmed Postal result in the workspace.')
    args=parser.parse_args()
    stat=args.credential_file.lstat()
    if args.credential_file.is_symlink() or not args.credential_file.is_file() or stat.st_mode & 0o077:
        parser.error('Use a private credential file.')
    operation = sync_receipt if args.sync_receipt else admit
    print(operation(args.workspace,args.policy,args.tenant,args.submission,args.credential_file.read_text().strip()))
