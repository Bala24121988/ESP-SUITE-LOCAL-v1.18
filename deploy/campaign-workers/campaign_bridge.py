"""Bridge queued customer campaigns and their definitive Postal receipts."""
from contextlib import closing
from http.client import HTTPException
from pathlib import Path
import os
import sys

sys.path[:0]=['/usr/local/lib/esp-campaign-workers','/release','/release/core']
import workspace_broker as broker
import campaign_policy
import suite_plans
from postal_late_policy import allowed


def log(message):
    # Journal lines carry a short submission prefix and the error text only; never keys or message content.
    print(message, file=sys.stderr, flush=True)


class EdgeUnavailable(Exception):
    """The local transport edge did not answer. Every later admission would fail the same way."""


class Deferred(Exception):
    """The edge answered that it is busy or a dependency is down. Stop the pass; nothing is skipped or lost."""


def run(tenant, key, *, admit=None):
    admit = admit or broker.admit
    workspace = Path('/workspace/esp-suite.sqlite')
    policy = Path('/transport/policy.sqlite')
    with closing(broker.readonly(policy)) as transport:
        binding = broker.admin.authenticate(transport,key,'api')
        if not binding or binding['tenant']!=tenant:
            raise ValueError('Tenant transport credential mismatch')
    # Keyset pagination avoids blocking later campaigns behind a held entry.
    # A message that fails its own checks is logged and skipped so it cannot block the rest of the tenant.
    cursor = ''
    skipped = admitted = 0
    while True:
        with closing(broker.readonly(workspace)) as db:
            rows = db.execute("""SELECT DISTINCT s.id AS submission,s.sender,s.recipient,s.tenant,s.content_hash
                FROM v18_submissions s JOIN customer_campaign_recipients r ON r.tenant=s.tenant AND r.submission=s.id
                WHERE s.tenant=? AND s.id>? AND s.state IN ('reserved','accepted')
                ORDER BY s.id LIMIT 100""",(tenant,cursor)).fetchall()
        if not rows:
            break
        for row in rows:
            cursor = row['submission']
            try:
                if broker.sync_receipt(workspace,policy,tenant,cursor,key)!='no confirmed receipt':
                    continue
                with closing(broker.readonly(workspace)) as db:
                    if not campaign_policy.eligible(db,row,suite_plans,allowed):
                        continue
                with closing(broker.readonly(policy)) as transport:
                    exists = transport.execute('SELECT 1 FROM v18_submissions WHERE id=?',(cursor,)).fetchone()
                if not exists:
                    try:
                        admit(workspace,policy,tenant,cursor,key)
                    except broker.TransportDeferred as error:
                        raise Deferred(str(error)) from error
                    except (OSError, HTTPException) as error:
                        raise EdgeUnavailable(f'{type(error).__name__}: {error}') from error
                    admitted += 1
                    log(f'{tenant}: admitted {cursor[:12]} to the transport queue')
            except ValueError as error:
                skipped += 1
                log(f'{tenant}: skipped {cursor[:12]}: {error}')
    if admitted or skipped:
        log(f'{tenant}: pass finished, {admitted} admitted, {skipped} skipped')
    if skipped:
        raise SystemExit(1)


if __name__=='__main__':
    tenant = sys.argv[1]
    try:
        run(tenant,Path(os.environ['CREDENTIALS_DIRECTORY'],'tenant.key').read_text().strip())
    except EdgeUnavailable as error:
        log(f'{tenant}: transport edge at 127.0.0.1:18764 did not answer within {broker.EDGE_TIMEOUT}s ({error}). '
            'Held messages stay held and are retried on the next pass; check the edge, broker and scanner services.')
        raise SystemExit(2)
    except Deferred as error:
        log(f'{tenant}: transport deferred admission ({error}). Usually the virus scanner is busy or restarting. '
            'Held messages stay held and are retried on the next pass.')
        raise SystemExit(3)
