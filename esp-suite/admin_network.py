"""Admin-managed IP and client certificate approvals for the private admin domain."""
from contextlib import closing
from datetime import timezone
from ipaddress import ip_address
import re
import time

import identity
import model
import views

SCHEMA = """CREATE TABLE IF NOT EXISTS admin_network_approvals (
    kind TEXT NOT NULL CHECK(kind IN ('ip','pc')), value TEXT NOT NULL,
    label TEXT NOT NULL, inventory TEXT NOT NULL, valid_from INTEGER NOT NULL,
    valid_until INTEGER NOT NULL, PRIMARY KEY(kind,value))"""


def public_ip(value):
    try:
        address = ip_address(value.strip())
        if address.is_global and not address.is_multicast and '%' not in value:
            return str(address)
    except ValueError:
        pass
    raise ValueError('Enter one public IPv4 or IPv6 address.')


def certificate(value):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.x509.oid import ExtendedKeyUsageOID
    pem = value.strip()
    if not re.fullmatch(r'-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----', pem):
        raise ValueError('Paste one public PEM certificate.')
    try:
        cert = x509.load_pem_x509_certificate(pem.encode('ascii'))
        usage = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
        if ExtendedKeyUsageOID.CLIENT_AUTH not in usage:
            raise ValueError
        start = int(cert.not_valid_before.replace(tzinfo=timezone.utc).timestamp())
        end = int(cert.not_valid_after.replace(tzinfo=timezone.utc).timestamp())
        if not start <= time.time() < end:
            raise ValueError
    except (ValueError, x509.ExtensionNotFound) as exc:
        raise ValueError('Use a currently valid client authentication certificate.') from exc
    return cert.fingerprint(hashes.SHA256()).hex(), start, end


def change(db, actor, form):
    kind, value = form.get('kind'), form.get('value','')
    if kind not in ('pc','ip'):
        raise ValueError('Choose a PC or IP address.')
    if form.get('operation') == 'revoke':
        if db.execute('DELETE FROM admin_network_approvals WHERE kind=? AND value=?',
                      (kind,value)).rowcount != 1:
            raise ValueError('Approval no longer exists.')
        if kind == 'ip':
            db.execute('DELETE FROM admin_browser_grants WHERE peer=?',(value,))
        identity.audit(db,actor,value,'revoke-admin-'+kind)
        return
    if form.get('operation') != 'approve':
        raise ValueError('Unknown approval action.')
    label, inventory = (form.get(k,'').strip() for k in ('label','inventory'))
    if not label or len(label)>80 or len(inventory)>120:
        raise ValueError('Enter a label of up to 80 characters and an inventory ID of up to 120.')
    if kind == 'pc':
        value, start, end = certificate(value)
    else:
        value, start, end = public_ip(value), 0, 0
    db.execute('INSERT INTO admin_network_approvals VALUES(?,?,?,?,?,?)',
               (kind,value,label,inventory,start,end))
    identity.audit(db,actor,value,'approve-admin-'+kind)


def admitted(path, peer, fingerprint):
    if not re.fullmatch('[a-f0-9]{64}',fingerprint):
        return False
    try:
        address = public_ip(peer)
    except ValueError:
        return False
    with closing(model.admin.connect(path)) as db:
        return bool(db.execute("""SELECT EXISTS(SELECT 1 FROM admin_network_approvals
            WHERE kind='ip' AND value=?) AND EXISTS(SELECT 1 FROM admin_network_approvals
            WHERE kind='pc' AND value=? AND valid_from<=? AND valid_until>?)""",
            (address,fingerprint,*([int(time.time())]*2))).fetchone()[0])


def page(path, session, message):
    token = views.token(session.csrf)
    with closing(model.admin.connect(path)) as db:
        rows = db.execute('SELECT * FROM admin_network_approvals ORDER BY kind,label').fetchall()
    content = ['<div class="access-workspace">', views.access_header('/access/network', True),
               views.notice(message), '<p class="access-help">Staff need both an approved PC and an approved public IP address to sign in.</p><p><a class="button quiet" href="/access/network/enrollment.exe">Download Windows enrollment app</a></p><div class="approval-grid">']
    for kind, title, action, glyph, field in (
        ('pc','Approve a PC','Approve PC','layout','<label>Public certificate (PEM)<textarea name="value" rows="3" required></textarea></label><label>Hardware ID or MAC address (optional)<input name="inventory" maxlength="120"></label>'),
        ('ip','Approve an IP address','Approve IP address','key','<label>Public IPv4 or IPv6 address<input name="value" required></label>')):
        content.append(f'<section class="access-card"><header>{views.icon(glyph)}<h2>{title}</h2></header><form class="access-form" method="post">{token}<input type="hidden" name="kind" value="{kind}"><input type="hidden" name="operation" value="approve"><label>Display name<input name="label" maxlength="80" required></label>{field}<button class="primary">{action}</button></form></section>')
    content.append(f'</div><section class="access-card"><header><h2>Current approvals</h2><span class="access-count">{len(rows)}</span></header>')
    for r in rows:
        label,value,inventory = (views.esc(r[k]) for k in ('label','value','inventory'))
        kind_label = 'PC' if r['kind'] == 'pc' else 'IP address'
        content.append(f'<form class="approval-row" method="post">{token}<input type="hidden" name="kind" value="{r["kind"]}"><input type="hidden" name="operation" value="revoke"><input type="hidden" name="value" value="{value}"><div><strong>{label}</strong><small>{kind_label} {inventory}</small><code>{value}</code></div><button class="quiet">Revoke <span class="sr-only">{label}</span></button></form>')
    if not rows:
        content.append('<p class="access-help">No PCs or IP addresses approved yet.</p>')
    return ''.join(content)+'</section></div>'
