"""Read-only eligibility check for a live Postal campaign handoff."""
from pathlib import Path
import json
import re
import sqlite3
import subprocess
import sys
import time
from contextlib import closing


def eligible(db, envelope, plans, allowed):
    row = db.execute("""
        SELECT s.*, s.id AS submission FROM v18_submissions s
        JOIN v18_dispatch d ON d.submission=s.id
        JOIN customer_campaign_recipients r ON r.submission=s.id AND r.tenant=s.tenant AND r.recipient=s.recipient
        JOIN customer_campaigns c ON c.id=r.campaign AND c.tenant=r.tenant AND c.sender=s.sender
        JOIN suite_campaign_reviews v ON v.campaign=c.id AND v.tenant=c.tenant
        JOIN v18_domains dom ON dom.tenant=s.tenant AND dom.domain=?
        WHERE s.id=? AND s.tenant=? AND s.sender=? AND s.recipient=? AND s.content_hash=?
        AND s.state='reserved' AND d.state='held' AND c.state='queued' AND v.state='approved'
        AND dom.active=1 AND dom.verified_at IS NOT NULL AND length(dom.verification_hash)=64
        AND NOT EXISTS (SELECT 1 FROM suite_lab_rehearsals l WHERE l.submission=s.id)
    """, (envelope['sender'].rsplit('@',1)[-1], *(envelope[k] for k in
           ('submission','tenant','sender','recipient','content_hash')))).fetchone()
    if not row or not allowed(db,row) or not plans.active_tenant(db,row['tenant']):
        return False
    return plans.reservation_within_plan(db,row['tenant'],row['submission'],int(time.time()))


def main():
    raw = sys.stdin.buffer.readline(4097)
    if len(raw)>4096 or not raw.endswith(b'\n'):
        return False
    envelope = json.loads(raw)
    pid = subprocess.check_output(['systemctl','show','esp-commercial-workspace.service',
                                   '-p','MainPID','--value'],text=True).strip()
    proc = Path('/proc')/str(int(pid))
    release = (proc/'cwd').resolve(strict=True)
    args = (proc/'cmdline').read_bytes().decode().split('\0')
    data = Path(args[args.index('--data-dir')+1]).resolve(strict=True)
    if not re.fullmatch('/opt/esp-workspace/eng[0-9]+',str(release)) or not re.fullmatch(
            '/var/lib/esp-commercial-workspace-eng[0-9]+',str(data)):
        return False
    sys.path[:0] = [str(release),str(release/'core')]
    import suite_plans
    from postal_late_policy import allowed
    with closing(sqlite3.connect((data/'esp-suite.sqlite').as_uri()+'?mode=ro',uri=True,timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN')
        return eligible(db,envelope,suite_plans,allowed)


if __name__=='__main__':
    try:
        result = main()
    except (KeyError,ValueError,TypeError,AttributeError,IndexError,OSError,ImportError,sqlite3.Error,subprocess.SubprocessError):
        result = False
    print('yes' if result else 'no',flush=True)
