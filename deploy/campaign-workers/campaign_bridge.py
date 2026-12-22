"""Bridge queued customer campaigns and their definitive Postal receipts."""
from contextlib import closing
from pathlib import Path
import os
import sys

sys.path[:0]=['/usr/local/lib/esp-campaign-workers','/release','/release/core']
import workspace_broker as broker
import campaign_policy
import suite_plans
from postal_late_policy import allowed


def run(tenant, key):
    workspace = Path('/workspace/esp-suite.sqlite')
    policy = Path('/transport/policy.sqlite')
    with closing(broker.readonly(policy)) as transport:
        binding = broker.admin.authenticate(transport,key,'api')
        if not binding or binding['tenant']!=tenant:
            raise ValueError('Tenant transport credential mismatch')
    # Keyset pagination avoids blocking later campaigns behind a held entry.
    cursor = ''
    while True:
        with closing(broker.readonly(workspace)) as db:
            rows = db.execute("""SELECT DISTINCT s.id AS submission,s.sender,s.recipient,s.tenant,s.content_hash
                FROM v18_submissions s JOIN customer_campaign_recipients r ON r.tenant=s.tenant AND r.submission=s.id
                WHERE s.tenant=? AND s.id>? AND s.state IN ('reserved','accepted')
                ORDER BY s.id LIMIT 100""",(tenant,cursor)).fetchall()
        if not rows:
            return
        for row in rows:
            cursor = row['submission']
            if broker.sync_receipt(workspace,policy,tenant,cursor,key)!='no confirmed receipt':
                continue
            with closing(broker.readonly(workspace)) as db:
                if not campaign_policy.eligible(db,row,suite_plans,allowed):
                    continue
            with closing(broker.readonly(policy)) as transport:
                exists = transport.execute('SELECT 1 FROM v18_submissions WHERE id=?',(cursor,)).fetchone()
            if not exists:
                broker.admit(workspace,policy,tenant,cursor,key)


if __name__=='__main__':
    run(sys.argv[1],Path(os.environ['CREDENTIALS_DIRECTORY'],'tenant.key').read_text().strip())
