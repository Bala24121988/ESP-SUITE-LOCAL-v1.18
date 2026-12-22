"""Consume ready transport claims using the existing encrypted spool and private Postal adapter."""
from pathlib import Path
import json
import os
import sys
import subprocess
import time

sys.path.insert(0,'/usr/local/lib/esp-v18-postal-handoff')
from decrypt import decrypt_ciphertext
from postal_handoff_socket import exchange as postal_exchange
from spool_authority import exchange, fetch_ciphertext

ROOT = Path('/run/esp-v18-f2')


def operation(name, **fields):
    response = json.loads(exchange(ROOT/'queue/queue.sock',65286,{'operation':name,**fields},8192))
    if response.get('ok') is not True:
        raise ValueError('Queue authority declined operation')
    return response['value']


def dispatch_one(identity):
    job = operation('claim')
    if job is None:
        return 'idle'
    ident = job['submission']
    attempt = job['attempts']+1
    claim = dict(submission=ident,attempt=attempt)
    if not operation('eligible',**claim):
        return operation('finish',outcome='held',**claim)
    try:
        encrypted = fetch_ciphertext(ROOT/'spool/spool.sock',0,ident,attempt)
        raw = decrypt_ciphertext(encrypted,identity,job['content_hash'],systemd_credential=True)
    except PermissionError:
        return operation('finish',outcome='held',**claim)
    except (ValueError,subprocess.TimeoutExpired):
        return operation('finish',outcome='failed',**claim)
    if not operation('eligible',**claim):
        return operation('finish',outcome='held',**claim)
    # After this boundary a lost response is ambiguous. The queue authority
    # resolves expired claims as unknown without sending them again.
    return postal_exchange(Path('/run/esp-campaign-adapter/campaign.sock'),65286,ident,attempt,raw)


if __name__=='__main__':
    identity = Path(os.environ['CREDENTIALS_DIRECTORY'],'spool.age')
    while True:
        outcome = dispatch_one(identity)
        if outcome=='idle':
            time.sleep(3)
        else:
            print('Campaign dispatch outcome:',outcome,flush=True)
