"""Move matching encrypted campaign reservations to ready after both policy checks."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys
import time

sys.path[:0]=['/usr/local/lib/esp-campaign-workers','/app']
from campaign_adapter import holds_clear, workspace_allows
from worker import allowed


def promote():
    if not holds_clear():
        return
    with closing(sqlite3.connect('file:/db/policy.sqlite?mode=rw',uri=True,timeout=5)) as db:
        db.row_factory=sqlite3.Row
        cursor=''
        while True:
            jobs=db.execute("""SELECT s.id AS submission,s.tenant,s.credential,s.channel,s.sender,s.recipient,s.content_hash
                FROM v18_submissions s JOIN v18_dispatch d ON d.submission=s.id
                WHERE d.state='held' AND s.state='reserved' AND s.id>? ORDER BY s.id LIMIT 100""",(cursor,)).fetchall()
            if not jobs:
                return
            for job in jobs:
                cursor=job['submission']
                if not workspace_allows(job):
                    continue
                if not holds_clear():
                    return
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    if allowed(db,job):
                        db.execute("""UPDATE v18_dispatch SET state='ready',updated_at=?
                            WHERE submission=? AND state='held' AND EXISTS
                            (SELECT 1 FROM v18_submissions WHERE id=? AND state='reserved'
                             AND tenant=? AND sender=? AND recipient=? AND content_hash=? AND credential=? AND channel=?)""",
                            (int(time.time()),cursor,cursor,job['tenant'],job['sender'],job['recipient'],
                             job['content_hash'],job['credential'],job['channel']))


if __name__=='__main__':
    promote()
