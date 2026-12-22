"""Private campaign Postal adapter. Both transport and workspace must authorize the same job."""
from pathlib import Path
import json
import os
import socket
import sys
import time

sys.path.insert(0,'/app')
from postal_handoff_socket import LocalPostalRaw, PostalHandoffServer
from spool_authority import exchange
from worker import CLAIM_SECONDS, MAX_ATTEMPTS, allowed


def workspace_allows(job):
    fields = {k:job[k] for k in ('submission','tenant','sender','recipient','content_hash')}
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(4)
            client.connect('/policy/check.sock')
            client.sendall(json.dumps(fields).encode()+b'\n')
            with client.makefile('rb') as response:
                return response.readline(8)==b'yes\n'
    except OSError:
        return False


def holds_clear():
    try:
        return exchange(Path('/io/guard.sock'),0,{'operation':'dispatch-enabled'},32)==b'true'
    except (OSError,ValueError):
        return False


if __name__=='__main__':
    key = Path(os.environ['CREDENTIALS_DIRECTORY'],'postal-api.key').read_text().strip()
    endpoint = Path('/socket/campaign.sock')
    with PostalHandoffServer(endpoint,Path('/db/policy.sqlite'),worker_uid=982,transport=LocalPostalRaw(key),
            allowed=lambda db,job: allowed(db,job) and workspace_allows(job),holds_clear=holds_clear,
            clock=lambda:int(time.time()),claim_seconds=CLAIM_SECONDS,max_attempts=MAX_ATTEMPTS) as server:
        endpoint.chmod(0o660)
        server.serve_forever()
