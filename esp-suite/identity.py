"""Staff identity for a disposable Super Admin workspace."""

import base64
from contextlib import closing
from hashlib import scrypt, sha256
import hmac
import re
import secrets
import time

from model import admin
import admission


ROLES = ('admin', 'auditor')
ACCOUNT_ID = re.compile(r'[a-z][a-z0-9-]{2,31}')
SCHEMA = """
CREATE TABLE staff (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL, active INTEGER NOT NULL,
    surface TEXT NOT NULL DEFAULT 'platform' CHECK(surface IN ('platform','customer')),
    code_hash TEXT UNIQUE NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
    secret TEXT, pending TEXT, pending_until INTEGER, last_step INTEGER NOT NULL DEFAULT -1
);
CREATE TABLE staff_recovery (
    account TEXT NOT NULL REFERENCES staff(id), code_hash TEXT NOT NULL,
    PRIMARY KEY(account, code_hash)
);
CREATE TABLE staff_audit (
    id INTEGER PRIMARY KEY, actor TEXT NOT NULL, target TEXT NOT NULL,
    action TEXT NOT NULL, ts INTEGER NOT NULL
);
"""


PASSWORD_SCHEMA = """
CREATE TABLE staff_passwords (
    account TEXT PRIMARY KEY REFERENCES staff(id), surface TEXT NOT NULL,
    email TEXT NOT NULL, salt BLOB NOT NULL, verifier BLOB NOT NULL,
    UNIQUE(surface,email)
)
"""


def password_email(value):
    try:
        return admission.mailbox(value.strip())
    except admission.Rejected as error:
        raise ValueError('Enter a valid email address.') from error


def password_verifier(password, salt):
    return scrypt(password.encode('utf-8'), salt=salt, n=32768, r=8, p=3,
                  dklen=32, maxmem=64*1024*1024)


def password_config(email, password):
    if not 15 <= len(password) <= 128:
        raise ValueError('Choose a password from 15 to 128 characters.')
    email = password_email(email)
    salt = secrets.token_bytes(16)
    return email, salt, password_verifier(password, salt)


def set_password(db, account, credential):
    staff = db.execute('SELECT surface,active FROM staff WHERE id=?', (account,)).fetchone()
    if staff is None or not staff['active']:
        raise ValueError('An active account is required.')
    db.execute("""INSERT INTO staff_passwords (account,surface,email,salt,verifier) VALUES (?,?,?,?,?)
                  ON CONFLICT(account) DO UPDATE SET email=excluded.email,salt=excluded.salt,verifier=excluded.verifier""",
               (account, staff['surface'], *credential))
    db.execute('UPDATE staff SET revision=revision+1,code_hash=? WHERE id=?',
               (digest(secrets.token_urlsafe(32)), account))


def change_password(path, account, current, new):
    if not 0 < len(current) <= 128:
        raise ValueError('The current password did not match.')
    with closing(admin.connect(path)) as db:
        row = db.execute('SELECT email,salt,verifier FROM staff_passwords WHERE account=?', (account,)).fetchone()
        if row is None or not hmac.compare_digest(row['verifier'], password_verifier(current, row['salt'])):
            raise ValueError('The current password did not match.')
        credential = password_config(row['email'], new)
        with db:
            db.execute('BEGIN IMMEDIATE')
            latest = db.execute('SELECT email,salt,verifier FROM staff_passwords WHERE account=?', (account,)).fetchone()
            if latest != row:
                raise ValueError('Sign in again to change your password.')
            set_password(db, account, credential)
            audit(db, account, account, 'staff-password-changed')


def digest(value):
    return sha256(value.encode('utf-8')).hexdigest()


def initialize(path, admin_code, auditor_code, *, surface='platform'):
    with closing(admin.connect(path)) as db, db:
        db.executescript(SCHEMA)
        db.executemany('INSERT INTO staff (id,name,role,surface,active,code_hash) VALUES (?,?,?,?,1,?)', (
            ('workspace-admin', 'Workspace administrator', 'admin', surface, digest(admin_code)),
            ('workspace-auditor', 'Workspace auditor', 'auditor', surface, digest(auditor_code)),
        ))


def staff_list(path):
    with closing(admin.connect(path)) as db:
        return db.execute("SELECT id,name,role,active,secret IS NOT NULL AS mfa FROM staff WHERE surface='platform' ORDER BY id").fetchall()


def lookup(path, account, *, surface='platform'):
    with closing(admin.connect(path)) as db:
        return db.execute('SELECT id,name,role,active,revision,secret IS NOT NULL AS mfa FROM staff WHERE id=? AND surface=?',
                          (account, surface)).fetchone()


def audit(db, actor, target, action):
    db.execute('INSERT INTO staff_audit (actor,target,action,ts) VALUES(?,?,?,?)',
               (actor, target, action, int(time.time())))


def activity(path):
    with closing(admin.connect(path)) as db:
        return db.execute('SELECT actor,target,action,ts FROM staff_audit ORDER BY id DESC LIMIT 100').fetchall()


def create_account(db, account, name, role, *, surface, credential=None):
    if not ACCOUNT_ID.fullmatch(account):
        raise ValueError('Enter an account ID with 3–32 lowercase letters, digits or hyphens, starting with a letter.')
    if role not in ROLES or not 1 <= len(name) <= 80:
        raise ValueError('Enter a display name and select an access role.')
    code = secrets.token_urlsafe(24)
    db.execute('INSERT INTO staff (id,name,role,surface,active,code_hash) VALUES (?,?,?,?,1,?)',
               (account, name, role, surface, digest(code)))
    if credential is not None:
        set_password(db, account, credential)
        return None
    return code


def reset_account(db, account):
    code = secrets.token_urlsafe(24)
    db.execute('''UPDATE staff SET code_hash=?,secret=NULL,pending=NULL,pending_until=NULL,last_step=-1,
                  revision=revision+1 WHERE id=?''', (digest(code), account))
    db.execute('DELETE FROM staff_recovery WHERE account=?', (account,))
    return code


def manage(path, actor, account, operation, *, role='', name='', surface='platform', credential=None):
    if not ACCOUNT_ID.fullmatch(account):
        raise ValueError('Enter an account ID with 3–32 lowercase letters, digits or hyphens, starting with a letter.')
    if account == actor:
        raise ValueError('Ask a second administrator to manage your account.')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if operation == 'staff-create':
            code = create_account(db, account, name, role, surface=surface, credential=credential)
        else:
            row = db.execute('SELECT active FROM staff WHERE id=? AND surface=?', (account, surface)).fetchone()
            if row is None:
                raise ValueError('Staff account unavailable.')
            code = None
            if operation == 'staff-role' and role in ROLES:
                db.execute('UPDATE staff SET role=?,revision=revision+1 WHERE id=?', (role, account))
            elif operation in ('staff-suspend', 'staff-restore'):
                db.execute('UPDATE staff SET active=?,revision=revision+1,pending=NULL,pending_until=NULL WHERE id=?',
                           (int(operation == 'staff-restore'), account))
            elif operation == 'staff-reset':
                code = reset_account(db, account)
                if credential is not None:
                    set_password(db, account, credential)
                    code = None
            else:
                raise ValueError('Unknown staff operation.')
        audit(db, actor, account, operation)
        return code


def otp(secret, step):
    key = base64.b32decode(secret)
    value = hmac.digest(key, step.to_bytes(8, 'big'), 'sha1')
    offset = value[-1] & 15
    number = int.from_bytes(value[offset:offset + 4], 'big') & 0x7fffffff
    return f'{number % 1000000:06}'


def matching_step(secret, code, timestamp, last_step=-1):
    if not re.fullmatch(r'[0-9]{6}', code):
        return None
    now = timestamp // 30
    for step in (now, now - 1, now + 1):
        if step > last_step and hmac.compare_digest(otp(secret, step), code):
            return step
    return None


def authenticate(path, code, factor, *, surface='platform'):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        staff = db.execute('SELECT *,secret IS NOT NULL AS mfa FROM staff WHERE active=1 AND code_hash=? AND surface=?', (digest(code), surface)).fetchone()
        return finish_authentication(db, staff, factor)


def verify_password(path, email, password, *, surface):
    if not 0 < len(password) <= 128:
        return None
    email = email.strip().lower()
    query = """SELECT s.*,s.secret IS NOT NULL AS mfa,p.salt,p.verifier FROM staff s
               JOIN staff_passwords p ON s.id=p.account AND s.surface=p.surface
               WHERE s.active=1 AND p.email=? AND p.surface=?"""
    with closing(admin.connect(path)) as db:
        staff = db.execute(query, (email, surface)).fetchone()
        salt = staff['salt'] if staff is not None else bytes(16)
        calculated = password_verifier(password, salt)
        if staff is None or not hmac.compare_digest(staff['verifier'], calculated):
            return None
        return staff['id'], staff['revision'], bool(staff['mfa'])


def complete_password_login(path, account, revision, factor, *, surface):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        current = db.execute('''SELECT *,secret IS NOT NULL AS mfa FROM staff
                              WHERE id=? AND revision=? AND active=1 AND surface=?''',
                             (account, revision, surface)).fetchone()
        return finish_authentication(db, current, factor)


def authenticate_password(path, email, password, factor, *, surface):
    verified = verify_password(path, email, password, surface=surface)
    if verified is None:
        return None
    account, revision, _ = verified
    return complete_password_login(path, account, revision, factor, surface=surface)


BROWSER_LIFETIME = 30 * 24 * 60 * 60
BROWSER_SCHEMA = """CREATE TABLE IF NOT EXISTS customer_mfa_browsers (
    token_hash TEXT PRIMARY KEY, account TEXT NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL, expires INTEGER NOT NULL)"""


def remember_customer_browser(path, staff):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with closing(admin.connect(path)) as db, db:
        db.execute('DELETE FROM customer_mfa_browsers WHERE expires<=?', (now,))
        added = db.execute("""INSERT INTO customer_mfa_browsers
            SELECT ?,id,revision,? FROM staff WHERE id=? AND revision=? AND surface='customer'
            AND active=1 AND secret IS NOT NULL""",
            (digest(token), now+BROWSER_LIFETIME, staff['id'], staff['revision']))
        return token if added.rowcount == 1 else None


def remembered_customer(path, account, revision, token):
    if not token:
        return None
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        staff = db.execute("""SELECT s.*,1 AS mfa FROM staff s JOIN customer_mfa_browsers b
            ON b.account=s.id AND b.revision=s.revision WHERE s.id=? AND s.revision=? AND s.active=1
            AND s.surface='customer' AND s.secret IS NOT NULL AND b.token_hash=? AND b.expires>?""",
            (account, revision, digest(token), int(time.time()))).fetchone()
        if staff:
            audit(db, account, account, 'staff-sign-in')
        return staff


def finish_authentication(db, staff, factor):
    if staff is None:
        return None
    account = staff['id']
    if staff['secret']:
        step = matching_step(staff['secret'], factor, int(time.time()), staff['last_step'])
        if step is not None:
            db.execute('UPDATE staff SET last_step=? WHERE id=?', (step, account))
        elif db.execute('DELETE FROM staff_recovery WHERE account=? AND code_hash=?',
                        (account, digest(factor))).rowcount == 1:
            audit(db, account, account, 'staff-recovery-used')
        else:
            return None
    audit(db, account, account, 'staff-sign-in')
    return staff


def start_mfa(path, account):
    secret = base64.b32encode(secrets.token_bytes(20)).decode('ascii')
    with closing(admin.connect(path)) as db, db:
        updated = db.execute('UPDATE staff SET pending=?,pending_until=? WHERE id=? AND secret IS NULL AND active=1',
                             (secret, int(time.time()) + 600, account))
        if not updated.rowcount:
            raise ValueError('Authenticator already enrolled.')
    return secret


def pending_mfa(path, account):
    with closing(admin.connect(path)) as db:
        row = db.execute('''SELECT pending FROM staff
                            WHERE id=? AND active=1 AND secret IS NULL AND pending_until>?''',
                         (account, int(time.time()))).fetchone()
        return row['pending'] if row else None


def confirm_mfa(path, account, factor):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT pending,pending_until FROM staff WHERE id=? AND secret IS NULL AND active=1',
                         (account,)).fetchone()
        now = int(time.time())
        if row is None or not row['pending'] or row['pending_until'] <= now:
            raise ValueError('Start a new authenticator setup.')
        step = matching_step(row['pending'], factor, now)
        if step is None:
            raise ValueError('Enter the current code from your authenticator.')
        db.execute('''UPDATE staff SET secret=pending,pending=NULL,pending_until=NULL,last_step=?,revision=revision+1
                      WHERE id=?''', (step, account))
        codes = [secrets.token_hex(10) for _ in range(8)]
        db.executemany('INSERT INTO staff_recovery VALUES (?,?)', ((account, digest(code)) for code in codes))
        audit(db, account, account, 'staff-mfa-enrolled')
        return codes
