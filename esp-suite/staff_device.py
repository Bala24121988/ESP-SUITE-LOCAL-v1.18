"""Single-use staff invitations and device-bound WebAuthn admission."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import secrets
import sys
import time

import admin_network
import identity
import model
import views

# Pinned Yubico distribution, included in the release source manifest.
sys.path.insert(0, str(Path(__file__).resolve().parent / 'vendor' / 'yubico'))
from fido2.server import Fido2Server, reject_cross_origin
from fido2.webauthn import (AttestedCredentialData, AuthenticationResponse, RegistrationResponse,
                            PublicKeyCredentialRpEntity, PublicKeyCredentialUserEntity)

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS admin_browser_devices(
       id TEXT PRIMARY KEY, staff TEXT NOT NULL REFERENCES staff(id), label TEXT NOT NULL,
       invitation TEXT UNIQUE, expires INTEGER NOT NULL, revision INTEGER NOT NULL,
       credential BLOB, credential_id BLOB UNIQUE, peer TEXT, approved INTEGER NOT NULL DEFAULT 0,
       counter INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS admin_browser_grants(
       token TEXT PRIMARY KEY, device TEXT NOT NULL REFERENCES admin_browser_devices(id) ON DELETE CASCADE,
       peer TEXT NOT NULL, expires INTEGER NOT NULL)""",
)
ROUTES = ('/device','/device/enroll','/device/begin','/device/finish','/device/client.js')


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def has_ip(db, peer):
    return db.execute("SELECT 1 FROM admin_network_approvals WHERE kind='ip' AND value=?", (peer,)).fetchone()


def grant_account(db, token, peer):
    if not token or not has_ip(db, peer):
        return None
    row = db.execute("""SELECT d.staff FROM admin_browser_grants g JOIN admin_browser_devices d ON d.id=g.device
        JOIN staff s ON s.id=d.staff WHERE g.token=? AND g.peer=? AND g.expires>? AND d.approved=1
        AND s.active=1 AND s.surface='platform' AND s.revision=d.revision""",
        (digest(token),peer,time.time())).fetchone()
    return row[0] if row else None


def manage(db, actor, form):
    action = form.get('operation')
    if action == 'browser-invite':
        account = form.get('staff','')
        label = form.get('label','').strip()
        staff = db.execute("SELECT revision FROM staff WHERE id=? AND active=1 AND surface='platform'",(account,)).fetchone()
        if not staff or not 1 <= len(label) <= 80:
            raise ValueError('Choose an active staff account and enter a device name.')
        invitation = secrets.token_urlsafe(32)
        db.execute("DELETE FROM admin_browser_devices WHERE invitation IS NOT NULL AND expires<=?",(time.time(),))
        db.execute("""INSERT INTO admin_browser_devices(id,staff,label,invitation,expires,revision)
                    VALUES(?,?,?,?,?,?)""",(secrets.token_urlsafe(18),account,label,digest(invitation),
                                           int(time.time())+900,staff[0]))
        identity.audit(db,actor,account,action)
        return invitation
    device = db.execute("SELECT * FROM admin_browser_devices WHERE id=?",(form.get('device',''),)).fetchone()
    if not device:
        raise ValueError('Device request no longer exists.')
    if action == 'browser-approve' and device['credential'] and not device['approved']:
        if not has_ip(db,device['peer']):
            raise ValueError('Approve the observed public IP first.')
        db.execute('UPDATE admin_browser_devices SET approved=1 WHERE id=?',(device['id'],))
    elif action == 'browser-revoke':
        db.execute('DELETE FROM admin_browser_devices WHERE id=?',(device['id'],))
    else:
        raise ValueError('Choose an available device action.')
    identity.audit(db,actor,device['id'],action)


def manager(db, session, host, invitation=None):
    token = views.token(session.csrf)
    options = ''.join(f'<option value="{views.esc(r[0])}">{views.esc(r[1])}</option>' for r in
        db.execute("SELECT id,name FROM staff WHERE active=1 AND surface='platform' ORDER BY name"))
    body = [f'<section class="access-card"><header><h2>Browser enrollment</h2></header><form method="post" class="access-form">{token}<input type="hidden" name="operation" value="browser-invite"><label>Staff account<select name="staff">{options}</select></label><label>PC name<input required maxlength="80" name="label"></label><button class="primary">Create enrollment link</button></form>']
    if invitation:
        url = f'https://{host}/device/enroll#{invitation}'
        body.append(f'<label class="access-form">Copy this single-use link (expires in 15 minutes)<input readonly value="{views.esc(url)}"></label>')
    for row in db.execute("SELECT * FROM admin_browser_devices WHERE credential IS NOT NULL OR expires>? ORDER BY label",(time.time(),)):
        status = 'Approved' if row['approved'] else 'Pending approval' if row['credential'] else 'Link issued'
        body.append(f'<form method="post" class="approval-row">{token}<input type="hidden" name="device" value="{views.esc(row["id"])}"><div><strong>{views.esc(row["label"])}</strong><small>{views.esc(row["staff"])} &middot; {status}</small><code>{views.esc(row["peer"] or "")}</code></div>')
        if row['credential'] and not row['approved']:
            body.append('<button name="operation" value="browser-approve">Approve PC</button>')
        body.append('<button name="operation" value="browser-revoke">Revoke</button></form>')
    return ''.join(body)+'</section>'


def verifier(host):
    return Fido2Server(PublicKeyCredentialRpEntity(id=host,name='MS Sketch ESP'),
                       verify_origin=lambda origin: origin == 'https://'+host,verify_top_origin=reject_cross_origin)


def invitation_row(db, invitation):
    row = db.execute("""SELECT d.* FROM admin_browser_devices d JOIN staff s ON s.id=d.staff
        WHERE invitation=? AND expires>? AND credential IS NULL AND s.active=1 AND s.surface='platform'
        AND s.revision=d.revision""",(digest(invitation),time.time())).fetchone()
    if not row:
        raise ValueError('This enrollment link is expired or has been used.')
    return row


def begin(db, host, peer, invitation):
    server = verifier(host)
    if invitation:
        row = invitation_row(db,invitation)
        user = PublicKeyCredentialUserEntity(id=row['id'].encode(),name=row['staff'],display_name=row['label'])
        options,state = server.register_begin(user,resident_key_requirement='required',
            user_verification='required',authenticator_attachment='platform')
    else:
        if not has_ip(db,peer):
            raise ValueError('This network has not been approved.')
        options,state = server.authenticate_begin(user_verification='required')
    return dict(options),state


def finish(db, host, peer, invitation, state, response):
    server = verifier(host)
    if invitation:
        row = invitation_row(db,invitation)
        registration = RegistrationResponse.from_dict(response)
        auth = server.register_complete(state,registration)
        if registration.authenticator_attachment != 'platform' or auth.is_backup_eligible() or auth.is_backed_up():
            raise ValueError('Select a device-bound credential on this PC.')
        credential = auth.credential_data
        if credential.credential_id != registration.raw_id:
            raise ValueError('Invalid device credential.')
        db.execute("""UPDATE admin_browser_devices SET invitation=NULL,credential=?,credential_id=?,peer=?,
                    counter=? WHERE id=?""",(bytes(credential),credential.credential_id,peer,auth.counter,row['id']))
        identity.audit(db,row['staff'],row['id'],'browser-device-registered')
        return None
    assertion = AuthenticationResponse.from_dict(response)
    row = db.execute("""SELECT d.* FROM admin_browser_devices d JOIN staff s ON s.id=d.staff WHERE
        credential_id=? AND approved=1 AND s.active=1 AND s.revision=d.revision AND s.surface='platform'""",(assertion.raw_id,)).fetchone()
    if not row or not has_ip(db,peer) or assertion.response.user_handle != row['id'].encode():
        raise ValueError('This PC or network has not been approved.')
    server.authenticate_complete(state,[AttestedCredentialData(row['credential'])],assertion)
    auth = assertion.response.authenticator_data
    if auth.is_backup_eligible() or auth.is_backed_up() or ((row['counter'] or auth.counter) and auth.counter <= row['counter']):
        raise ValueError('Device verification failed.')
    db.execute("UPDATE admin_browser_devices SET counter=? WHERE id=?",(auth.counter,row['id']))
    token = secrets.token_urlsafe(32)
    db.execute('DELETE FROM admin_browser_grants WHERE expires<=? OR device=?',(time.time(),row['id']))
    db.execute("INSERT INTO admin_browser_grants VALUES(?,?,?,?)",(digest(token),row['id'],peer,int(time.time())+3600))
    return token


def handle(handler):
    path = handler.path
    if handler.command == 'GET' and path in ('/device','/device/enroll'):
        title = 'Enroll this PC' if path.endswith('enroll') else 'Verify your PC'
        content = f'<section class="panel login"><h1>{title}</h1><p>Use Windows Hello on this computer.</p><button type="button" class="primary" id="device-action">{title}</button><p id="device-status" role="status"></p></section>'
        return handler.reply(200,views.shell(title,content,script='/device/client.js'),script=True)
    if handler.command == 'GET' and path == '/device/client.js':
        return handler.reply(200,Path(__file__).with_name('static').joinpath('staff-device.js').read_bytes(),media='text/javascript')
    if handler.command != 'POST' or path not in ('/device/begin','/device/finish') or not handler.allowed_post_origin():
        return handler.reply(403)
    host,peer = handler.server.public_admin_host,handler.device_peer
    pending = handler.server.device_challenges
    try:
        form = handler.read_form(limit=65536)
        with closing(model.admin.connect(handler.server.database)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if path.endswith('begin'):
                invite = form.get('invitation','')
                now = time.monotonic()
                for key in [k for k,v in pending.items() if v[0]<=now]:
                    del pending[key]
                if len(pending)>=512 or sum(v[1]==peer for v in pending.values())>=40:
                    return handler.reply(429,'Please retry after five minutes.')
                options,state = begin(db,host,peer,invite)
                key = secrets.token_urlsafe(32)
                pending[key] = (now+300,peer,invite,state)
                return handler.reply(200,json.dumps(options),media='application/json',device_challenge=key)
            attempt = pending.pop(handler.auth_cookie('__Host-esp_device_challenge'),None)
            if not attempt or attempt[0]<=time.monotonic() or attempt[1]!=peer:
                raise ValueError('Start verification again.')
            grant = finish(db,host,peer,attempt[2],attempt[3],json.loads(form.get('response','')))
        return handler.reply(200,json.dumps({'registered':grant is None}),media='application/json',device_grant=grant,device_challenge='')
    except Exception:
        # Invalid authenticator responses or unavailable verification must never issue a grant.
        return handler.reply(400,'Device verification failed. Check the link, device and network approvals.')
