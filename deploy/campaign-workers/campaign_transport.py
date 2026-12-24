"""Mirror verified sender domains, allowances and consent for an explicitly bound workspace."""
import json
import sqlite3
import sys
import time
from contextlib import closing
from hashlib import sha256
from pathlib import Path

POLICY = Path('/run/esp-campaign-policy-writer/policy.sqlite')


def snapshot(data, tenant):
    with closing(sqlite3.connect((data/'esp-suite.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        row=db.execute("""SELECT t.name,t.active,t.rpm,t.hourly,t.daily,t.monthly FROM v18_tenants t
            JOIN suite_pilot_requests p ON p.tenant=t.id WHERE t.id=? AND p.state='approved'""",(tenant,)).fetchone()
        if not row or not row[1]:
            return None
        domains=db.execute("""SELECT domain,verification_hash,verified_at FROM v18_domains
            WHERE tenant=? AND active=1 AND verified_at IS NOT NULL AND length(verification_hash)=64""",(tenant,)).fetchall()
        consent=db.execute("""SELECT recipient,status,source,updated_at FROM v18_consent WHERE tenant=?""",(tenant,)).fetchall()
        blocked=db.execute('SELECT recipient FROM suppressions WHERE tenant=?',(tenant,)).fetchall()
        # Suppressions lifted after a platform review, and not suppressed again since.
        lifted=db.execute("""SELECT r.recipient,MAX(r.reviewed_at) FROM suite_resubscribe_requests r
            WHERE r.tenant=? AND r.state='approved'
              AND NOT EXISTS (SELECT 1 FROM suppressions s WHERE s.tenant=r.tenant AND s.recipient=r.recipient)
            GROUP BY r.recipient""",(tenant,)).fetchall() if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='suite_resubscribe_requests'").fetchone() else []
        return dict(name=row[0],limits=row[2:],domains=domains,consent=consent,blocked=[r[0] for r in blocked],
                    lifted=[list(r) for r in lifted])


def apply(db, tenant, fingerprint, data, *, create=False):
    now=int(time.time())
    db.execute('BEGIN IMMEDIATE')
    existing=db.execute('SELECT 1 FROM v18_tenants WHERE id=?',(tenant,)).fetchone()
    if existing:
        if not db.execute("""SELECT 1 FROM v18_credentials WHERE tenant=? AND keyhash=? AND channel='api'
                AND active=1 AND revoked_at IS NULL""",(tenant,fingerprint)).fetchone():
            raise ValueError('Credential does not match existing transport tenant')
    elif not create or not data or not data['domains']:
        raise ValueError('Cannot initialize transport tenant without approved workspace and verified domain')
    else:
        import secrets
        db.execute('INSERT INTO v18_tenants VALUES (?,?,1,?,?,?,?,?)',(tenant,data['name'],*data['limits'],now))
        db.execute("""INSERT INTO v18_credentials (id,tenant,channel,keyhash,active,created_at)
            VALUES (?,?,'api',?,1,?)""",(secrets.token_hex(16),tenant,fingerprint,now))
        db.execute('INSERT INTO v18_audit(tenant,action,result,ts) VALUES (?,?,?,?)',
                   (tenant,'workspace-transport-bind','verified',now))
    # Explicit suspensions and revocations in transport remain authoritative.
    if data is None:
        return
    db.execute('UPDATE v18_tenants SET rpm=?,hourly=?,daily=?,monthly=? WHERE id=?',(*data['limits'],tenant))
    for domain,proof,stamp in data['domains']:
        db.execute("""INSERT OR IGNORE INTO v18_domains VALUES (?,?,?,?,1)""",(tenant,domain,proof,stamp))
        if not db.execute('SELECT 1 FROM v18_domains WHERE tenant=? AND domain=?',(tenant,domain)).fetchone():
            raise ValueError('Domain belongs to a different transport tenant')
    db.executemany('INSERT OR IGNORE INTO suppressions(tenant,recipient) VALUES (?,?)',
                   ((tenant,r) for r in data['blocked']))
    lifted=lift(db,tenant,data,now)
    for recipient,status,source,stamp in data['consent']:
        if status=='granted' and recipient in lifted:
            db.execute("""INSERT INTO v18_consent VALUES (?,?,'granted',?,?) ON CONFLICT(tenant,recipient)
                       DO UPDATE SET status='granted',source=excluded.source,updated_at=excluded.updated_at""",
                       (tenant,recipient,source,stamp))
        elif status=='withdrawn':
            db.execute("UPDATE v18_consent SET status='withdrawn',source=?,updated_at=? WHERE tenant=? AND recipient=?",
                       (source,stamp,tenant,recipient))
        else:
            db.execute("""INSERT OR IGNORE INTO v18_consent SELECT ?,?,'granted',?,?
                       WHERE NOT EXISTS (SELECT 1 FROM suppressions WHERE tenant=? AND recipient=?)""",
                       (tenant,recipient,source,stamp,tenant,recipient))


def lift(db, tenant, data, now):
    """Apply reviewed re-subscribes. A complaint the transport recorded after the review keeps the address blocked."""
    blocked=set(data['blocked'])
    complaints=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='v18_complaints'").fetchone()
    done=set()
    for recipient,approved_at in data.get('lifted',()):
        if recipient in blocked or not isinstance(approved_at,int):
            continue
        if complaints and db.execute('SELECT 1 FROM v18_complaints WHERE tenant=? AND recipient=? AND ts>?',
                                     (tenant,recipient,approved_at)).fetchone():
            continue
        if db.execute('DELETE FROM suppressions WHERE tenant=? AND recipient=?',(tenant,recipient)).rowcount:
            db.execute('INSERT INTO v18_audit(tenant,action,result,ts) VALUES (?,?,?,?)',
                       (tenant,'workspace-resubscribe-lift','reviewed',now))
        done.add(recipient)
    return done


def sync(data, tenant, key_file, *, create=False):
    import subprocess
    fields=dict(tenant=tenant,fingerprint=sha256(key_file.read_text().strip().encode()).hexdigest(),
                data=snapshot(data,tenant),create=create)
    subprocess.run(['systemd-run','--wait','--pipe','--collect','--quiet','-p','User=esp-commercial-stage',
                    '-p','BindPaths=/var/lib/private/esp-commercial-stage:/run/esp-campaign-policy-writer',
                    '-p','ProtectSystem=strict','-p','ReadWritePaths=/run/esp-campaign-policy-writer',
                    '-p','PrivateNetwork=yes','-p','NoNewPrivileges=yes','-p','CapabilityBoundingSet=',
                    '/usr/bin/python3','-IB',str(Path(__file__).resolve())],
                   input=json.dumps(fields).encode(),check=True)


if __name__=='__main__':
    fields=json.load(sys.stdin)
    with closing(sqlite3.connect(POLICY.as_uri()+'?mode=rw',uri=True,timeout=8)) as db,db:
        db.execute('PRAGMA foreign_keys=ON')
        apply(db,**fields)
