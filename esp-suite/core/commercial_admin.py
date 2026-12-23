import hashlib, secrets, sqlite3, time, re, subprocess, shlex, json, sys, os, socketserver
from http.server import BaseHTTPRequestHandler
from contextlib import contextmanager
DB='/var/lib/esp-commercial-stage/policy.sqlite'
SOCK='/run/esp-v18-admin/admin.sock'
DOMAIN_CHALLENGE_TTL=24*60*60
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def need(ok,msg):
    if not ok: raise ValueError(msg)
def domain(s):
    need(isinstance(s,str),'Invalid domain')
    s=s.lower().rstrip('.')
    need(len(s)<=253 and '.' in s and all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',x) for x in s.split('.')),'Invalid domain')
    return s
def recipient(s):
    import admission
    return admission.mailbox(s)
@contextmanager
def tx(path):
    db=sqlite3.connect(path,timeout=30); db.row_factory=sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    try:
        db.execute('BEGIN IMMEDIATE'); yield db; db.commit()
    except BaseException:
        db.rollback(); raise
    finally: db.close()
def migrate(path):
    with tx(path) as db:
        db.execute('''CREATE TABLE IF NOT EXISTS v18_optout (digest TEXT PRIMARY KEY, tenant TEXT NOT NULL REFERENCES v18_tenants(id), recipient TEXT NOT NULL, created_at INTEGER NOT NULL, used_at INTEGER)''')
        db.execute('CREATE INDEX IF NOT EXISTS v18_optout_recipient ON v18_optout(tenant,recipient)')
        db.execute('''
            CREATE TABLE IF NOT EXISTS v18_domain_challenges (
                tenant TEXT NOT NULL,
                domain TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                PRIMARY KEY (tenant, domain),
                FOREIGN KEY (tenant, domain) REFERENCES v18_domains(tenant, domain) ON DELETE CASCADE
            )
        ''')
        need(db.execute('PRAGMA quick_check').fetchone()[0]=='ok','Database integrity failed')
        need(not db.execute('PRAGMA foreign_key_check').fetchall(),'Foreign key integrity failed')
def dns_txt(name):
    r=subprocess.run(['dig','+time=5','+tries=1','+short','TXT',name+'.'],capture_output=True,text=True,timeout=12)
    need(r.returncode==0,'DNS query failed')
    values=[]
    for line in r.stdout.splitlines():
        if line.startswith('"'):
            try: values.append(''.join(shlex.split(line)))
            except ValueError: pass
    return values
def issue_optout_token(db, tenant, email, now):
    address=recipient(email)
    need(db.execute("SELECT 1 FROM v18_consent WHERE tenant=? AND recipient=? AND status='granted'",
                    (tenant,address)).fetchone(),'No active consent')
    token=secrets.token_urlsafe(32)
    db.execute('INSERT INTO v18_optout VALUES(?,?,?,?,NULL)',(digest(token),tenant,address,now))
    return token

def run(path,op,p,resolver=dns_txt):
    need(isinstance(p,dict),'Expected JSON object')
    t=p.get('tenant')
    if op=='domain-verify':
        d=domain(p['domain']); proof=p['proof']
        need(isinstance(proof,str) and re.fullmatch(r'esp-verification=[A-Za-z0-9_-]{43}',proof),'Invalid proof')
        # Resolve outside the SQLite write transaction. Recheck challenge in transaction.
        need(proof in resolver('_esp-verification.'+d),'DNS TXT proof not found')
    with tx(path) as db:
        now=int(time.time())
        if op=='unsubscribe':
            token=p['token']; need(isinstance(token,str) and len(token)==43,'Invalid token')
            row=db.execute('SELECT * FROM v18_optout WHERE digest=?',(digest(token),)).fetchone()
            need(row is not None,'Invalid token')
            if row['used_at'] is not None:
                return {'status':'unsubscribed'}
            t=row['tenant']; r=row['recipient']
            db.execute('UPDATE v18_optout SET used_at=COALESCE(used_at,?) WHERE digest=?',(now,digest(token)))
            db.execute('INSERT OR IGNORE INTO suppressions(tenant,recipient) VALUES(?,?)',(t,r))
            db.execute("UPDATE v18_consent SET status='withdrawn',source='unsubscribe',updated_at=? WHERE tenant=? AND recipient=?",(now,t,r))
            # The standalone transport database has no customer mailing lists.
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='customer_list_members'").fetchone():
                db.execute('DELETE FROM customer_list_members WHERE tenant=? AND recipient=?', (t,r))
            result={'status':'unsubscribed'}
        else:
            need(isinstance(t,str) and db.execute('SELECT 1 FROM v18_tenants WHERE id=?',(t,)).fetchone(),'Unknown tenant')
            if op=='domain-challenge':
                d=domain(p['domain']); proof='esp-verification='+secrets.token_urlsafe(32)
                db.execute('''INSERT INTO v18_domains(tenant,domain,verification_hash,verified_at,active) VALUES(?,?,?,NULL,0)
                    ON CONFLICT(tenant,domain) DO UPDATE SET verification_hash=excluded.verification_hash,verified_at=NULL,active=0''',(t,d,digest(proof)))
                expires_at=now+DOMAIN_CHALLENGE_TTL
                db.execute('''
                    INSERT INTO v18_domain_challenges (tenant,domain,expires_at) VALUES (?,?,?)
                    ON CONFLICT(tenant,domain) DO UPDATE SET expires_at=excluded.expires_at
                ''',(t,d,expires_at))
                result={'name':'_esp-verification.'+d,'type':'TXT','value':proof,'active':False,'expires_at':expires_at}
            elif op=='domain-verify':
                cur=db.execute('''
                    UPDATE v18_domains SET verified_at=?,active=1
                    WHERE tenant=? AND domain=? AND verification_hash=?
                    AND EXISTS (
                        SELECT 1 FROM v18_domain_challenges
                        WHERE tenant=v18_domains.tenant AND domain=v18_domains.domain AND expires_at>?
                    )
                ''',(now,t,d,digest(proof),now))
                need(cur.rowcount==1,'Challenge mismatch, expired or used')
                db.execute('DELETE FROM v18_domain_challenges WHERE tenant=? AND domain=?',(t,d))
                result={'verified':True,'domain':d}
            elif op=='domain-disable':
                d=domain(p['domain'])
                cur=db.execute('UPDATE v18_domains SET active=0 WHERE tenant=? AND domain=?',(t,d))
                need(cur.rowcount==1,'Unknown domain')
                db.execute('DELETE FROM v18_domain_challenges WHERE tenant=? AND domain=?',(t,d))
                result={'active':False}
            elif op=='tenant-activate':
                need(db.execute('SELECT 1 FROM v18_domains WHERE tenant=? AND active=1 AND verified_at IS NOT NULL',(t,)).fetchone(),'Verified domain required')
                db.execute('UPDATE v18_tenants SET active=1 WHERE id=?',(t,)); result={'active':True}
            elif op in ('credential-activate','credential-revoke','credential-rotate'):
                cid=p['credential']; row=db.execute('SELECT * FROM v18_credentials WHERE tenant=? AND id=? AND revoked_at IS NULL',(t,cid)).fetchone()
                need(row is not None,'Unknown or revoked credential')
                if op=='credential-activate':
                    need(db.execute('SELECT active FROM v18_tenants WHERE id=?',(t,)).fetchone()[0]==1,'Tenant disabled')
                    db.execute('UPDATE v18_credentials SET active=1 WHERE id=?',(cid,)); result={'active':True}
                else:
                    db.execute('UPDATE v18_credentials SET active=0,revoked_at=? WHERE id=?',(now,cid)); result={'revoked':True}
                    if op=='credential-rotate':
                        new=secrets.token_hex(16); secret='esp_'+secrets.token_urlsafe(48)
                        db.execute('INSERT INTO v18_credentials(id,tenant,channel,keyhash,active,created_at) VALUES(?,?,?,?,0,?)',(new,t,row['channel'],digest(secret),now))
                        result.update(credential_id=new,secret=secret,active=False)
            elif op in ('consent-grant','consent-withdraw'):
                r=recipient(p['recipient']); source=p['source']; need(isinstance(source,str) and 0<len(source)<=200,'Consent evidence reference required')
                if op=='consent-grant':
                    need(not db.execute('SELECT 1 FROM suppressions WHERE tenant=? AND recipient=?',(t,r)).fetchone(),'Recipient suppressed; separate reviewed process required')
                    status='granted'
                else:
                    status='withdrawn'; db.execute('INSERT OR IGNORE INTO suppressions(tenant,recipient) VALUES(?,?)',(t,r))
                db.execute('''INSERT INTO v18_consent VALUES(?,?,?,?,?) ON CONFLICT(tenant,recipient) DO UPDATE SET status=excluded.status,source=excluded.source,updated_at=excluded.updated_at''',(t,r,status,source,now)); result={'status':status}
            elif op=='optout-issue':
                result={'token':issue_optout_token(db,t,p['recipient'],now)}
            else: raise ValueError('Unknown operation')
        db.execute('INSERT INTO v18_audit(tenant,action,result,ts) VALUES(?,?,?,?)',(t,op,'success',now))
        return result
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_POST(self):
        self.connection.settimeout(20)
        try:
            lengths=self.headers.get_all('Content-Length',[])
            need(len(lengths)==1 and lengths[0].isdigit() and 0<int(lengths[0])<=8192 and not self.headers.get('Transfer-Encoding'),'Invalid length')
            need(self.path.startswith('/v1/') and re.fullmatch(r'/v1/[a-z-]+',self.path),'Invalid route')
            payload=json.loads(self.rfile.read(int(lengths[0])))
            result=run(DB,self.path[4:],payload); code=200
        except (ValueError,KeyError,TypeError,sqlite3.IntegrityError): result={'error':'Request rejected'}; code=400
        except Exception: result={'error':'Unavailable'}; code=503
        body=json.dumps(result).encode(); self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
def serve():
    server_class = getattr(socketserver, 'UnixStreamServer', None)
    need(server_class is not None and hasattr(os, 'geteuid'), 'Unix administration service unavailable')
    need(os.geteuid()==0,'Root required')
    if os.path.lexists(SOCK):
        import stat
        need(stat.S_ISSOCK(os.lstat(SOCK).st_mode),'Invalid socket path'); os.unlink(SOCK)
    with server_class(SOCK,Handler) as server:
        os.chmod(SOCK,0o600); server.serve_forever()
if __name__=='__main__':
    if sys.argv[1:]==['serve']: serve()
    elif sys.argv[1:]==['migrate']: migrate(DB)
    else: print(json.dumps(run(DB,sys.argv[1],json.load(sys.stdin))))
