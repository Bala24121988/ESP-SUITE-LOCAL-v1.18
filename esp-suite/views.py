"""Server-rendered views for the local Super Admin console."""

from datetime import datetime, timezone
from html import escape
from urllib.parse import quote, urlencode

from billing import plan_display_name
from model import QUEUE_STATES


NAVIGATION = (('/', 'Overview'), ('/tenants', 'Tenants'), ('/queue', 'Queue'), ('/abuse', 'Suppression'),
              ('/billing', 'Billing'), ('/audit', 'Audit'))
NAV_ICONS = {
    '/': '⊞', '/tenants': '▤', '/pilot': '✉', '/contacts': '◎', '/forms': '▤', '/team': '◎',
    '/templates': '▧', '/campaigns': '◈', '/automation': '⑂', '/sending': '↗',
    '/messages': '✉', '/channels': '◇', '/queue': '≡', '/abuse': '⊘', '/analytics': '▥',
    '/billing': '▱', '/client-plans': '▱', '/audit': '◷', '/developers': '‹›',
    '/account': '⚙', '/access': '⊕',
}
AUTHENTICATOR_SCRIPT = '/static/authenticator-qr.js'
EVENTS = {'suite_segment_save': 'Audience segment saved', 'suite_campaign_policy': 'Campaign approval policy changed',
          'suite_campaign_review_requested': 'Campaign review requested', 'suite_campaign_review_decided': 'Campaign review recorded',
          'suite_contact_tag': 'Contact tag updated', 'suite_campaign_revised': 'Campaign draft revised',
          'suite_contact_profile': 'Contact profile updated', 'suite_block_library': 'Saved template block changed',
          'suite_signup_form': 'Signup form updated', 'suite_signup_confirmed': 'Signup consent confirmed',
          'tenant_create': 'Tenant created', 'tenant_suspend': 'Tenant suspended',
          'tenant-activate': 'Tenant activated', 'tenant_approve': 'Tenant approved', 'tenant_limits': 'Limits updated',
          'queue_cancel': 'Held job cancelled', 'workspace_provision': 'Customer owner provisioned',
          'workspace_access_reset': 'Customer owner access reset', 'workspace_requested': 'Workspace requested', 'suite_message_held': 'Message held',
          'suite_schedule_blocked': 'Scheduled campaign blocked',
          'suite_lab_attempt': 'Local delivery rehearsal', 'postal_delivery': 'Delivery confirmed',
          'preview-campaign-scheduled': 'Campaign scheduled', 'preview-campaign-paused': 'Campaign paused',
          'preview-campaign-cancelled': 'Campaign cancelled', 'customer-campaign-processed': 'Campaign processed', 'recipient_suppression': 'Recipient suppressed',
          'demo_subscription_assign': 'Plan assigned', 'demo_subscription_cancel': 'Subscription cancelled',
          'demo_invoice_issue': 'Invoice issued', 'demo_payment_record': 'Test payment recorded',
          'suite_checkout_started': 'Sandbox checkout opened', 'suite_checkout_confirmed': 'Sandbox checkout confirmed',
          'domain-challenge': 'Domain challenge created',
          'domain-verify': 'Domain verified', 'domain-disable': 'Domain disabled',
          'credential_create': 'Credential issued', 'credential-activate': 'Credential activated',
          'credential-revoke': 'Credential revoked', 'credential-rotate': 'Credential rotated'}


def esc(value):
    return escape(str(value), quote=True)


def metric_cards(items):
    return ''.join(f'''<div class="metric panel"><span class="metric-icon" aria-hidden="true">{symbol}</span>
<span class="metric-label">{esc(label)}</span><strong>{value:,}</strong></div>'''
                   for (label, value), symbol in zip(items, ('⊞', '◎', '◷', '↗')))


def shell(title, content, *, active=None, session=None, menu=None, product="Super Admin", roles=("Admin", "Auditor"),
          script=None, compact_navigation=False):
    paths = NAVIGATION + (('/account', 'Account'),)
    if session and session.can_manage:
        paths += (('/access', 'Access'),)
    if menu is not None:
        paths = menu
    if session and session.enrollment_only:
        paths = (('/account', 'Account'),)
    groups = (
        ('Workspace', {'/', '/tenants', '/pilot', '/contacts', '/forms', '/team'}),
        ('Communications', {'/templates', '/campaigns', '/automation', '/sending', '/messages', '/channels', '/queue', '/abuse'}),
        ('Management', {'/analytics', '/billing', '/client-plans', '/audit', '/developers', '/account', '/access'}),
    )
    navigation = []
    if active is not None:
        for group, members in groups:
            links = ''.join(f'<a href="{path}"{(" aria-current=page" if path == active else "")}>'
                            f'<span class="nav-icon" aria-hidden="true">{NAV_ICONS.get(path, "·")}</span>{esc(label)}</a>'
                            for path, label in paths if path in members)
            if links:
                navigation.append(f'<div class="nav-group"><p>{group}</p>{links}</div>')
    role = roles[0] if session and session.role == 'admin' else roles[1]
    sign_out = (f'<form class="account" method="post" action="/logout">{token(session.csrf)}'
                f'<span>{esc(role)}</span><button class="quiet">Sign out</button></form>') if session else ''
    application = ' workspace-shell' if navigation else ' public-shell'
    if compact_navigation and navigation:
        application += ' editor-workspace navigation-compact'
    javascript = f'<script src="{esc(script)}" defer></script>' if script else ''
    nav_links = ''.join(navigation)
    desktop_nav = f'<nav id="desktop-navigation" class="desktop-nav" aria-label="Main navigation">{nav_links}</nav>' if nav_links else ''
    navigation_toggle = ('''<button type="button" class="quiet editor-nav-toggle" id="editor-nav-toggle"
aria-controls="desktop-navigation" aria-expanded="false" aria-label="Expand main menu">
<span class="editor-menu-icon" aria-hidden="true"></span><span class="editor-menu-label">Menu</span></button>'''
                         if compact_navigation and navigation else '')
    mobile_nav = (f'<details class="mobile-nav"><summary>Menu <span>{esc(title)}</span></summary>'
                  f'<nav aria-label="Main navigation">{nav_links}</nav></details>') if nav_links else ''
    topbar = ''
    if nav_links and not compact_navigation:
        topbar = f'''<div class="workspace-topbar"><div class="workspace-topbar-inner">
<div class="workspace-location"><a href="/">{esc(product)}</a><span aria-hidden="true">/</span><span>{esc(title)}</span></div>
<span class="delivery-state">Delivery held</span></div></div>'''
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} · MS Sketch {esc(product)}</title><link rel="stylesheet" href="/static/admin.css">{javascript}</head>
<body class="{application.strip()}"><a class="skip" href="#main">Skip to content</a>
<header class="bar"><div class="bar-inner">
<a class="wordmark" href="/" aria-label="MS Sketch {esc(product)}"><span class="brand-mark" aria-hidden="true">M</span><span class="workspace-name">MS Sketch<small>{esc(product)}</small></span></a>
{navigation_toggle}{desktop_nav}{mobile_nav}
{sign_out}</div></header>
<div class="workspace-content">{topbar}<main id="main">{content}</main></div>
</body></html>'''


def token(value):
    return f'<input type="hidden" name="csrf" value="{esc(value)}">'


def notice(value):
    return f'<p class="notice" role="status">{esc(value)}</p>' if value else ''


def sign_in_panel(content):
    return f'''<div class="sign-in-layout"><section class="login panel sign-in-form">{content}</section>
<div class="sign-in-art" aria-hidden="true"><div class="mail-illustration">
<i></i><i></i><i></i><span class="mail-envelope"></span><span class="mail-spark">✦</span>
</div></div></div>'''


def login_step(attempt, *, factor=False, error='', layout=shell):
    if factor:
        title, action, button = 'Verify your sign-in', '/login/authenticator', 'Verify and sign in'
        field = '''<label for="factor">Authenticator or recovery code</label>
<input id="factor" name="factor" type="text" autocomplete="one-time-code" maxlength="24" required autofocus>
<p class="muted">Enter the current code from your authenticator app or a one-time recovery code.</p>'''
    else:
        title, action, button = 'Enter your password', '/login/password', 'Sign in'
        field = f'''<input class="sr-only" type="email" name="username" value="{esc(attempt.email)}"
autocomplete="username" tabindex="-1" readonly>
<label for="password">Password</label>
<input id="password" name="password" type="password" autocomplete="current-password" maxlength="128" required autofocus>'''
    return layout(title, sign_in_panel(f'''<h1>{title}</h1><p class="muted">{esc(attempt.email)}</p>
{notice(error)}<form method="post" action="{action}">{token(attempt.csrf)}{field}
<button class="primary">{button}</button></form><p><a href="/login">Use a different email</a></p>'''))


def login(error='', *, layout=shell, signup=False, pilot=False, password_auth=False, commercial=False):
    if pilot:
        invitation = 'Have an invitation?' if commercial else 'Have a pilot invitation?'
        link = (f'<p class="pilot-signup-link">{invitation} <a href="/request-workspace">Register your organization</a></p>'
                '<p><a href="/plans">Compare plans</a></p>')
        help_text = 'Enter the access code you saved when registering.'
    else:
        link = '<p><a href="/request-workspace">Request a workspace</a></p>' if signup else ''
        help_text = 'Enter the access code issued for this workspace.'
    fields = ('''<label for="code">Access code</label>
<input id="code" name="code" type="password" required autocomplete="off" maxlength="128">''')
    if password_auth:
        return layout('Sign in', sign_in_panel(f'''<h1>Sign in</h1>
<p class="muted">Enter the email address associated with your workspace account.</p>{notice(error)}
<form method="post" action="/login"><label for="email">Email address</label>
<input id="email" name="email" type="email" required autocomplete="username" maxlength="254" autofocus>
<button class="primary">Continue</button></form>{link}'''))
    return layout('Sign in', sign_in_panel(f'''<h1>Sign in</h1>
<p class="muted">{help_text}</p>{notice(error)}
<form method="post" action="/login">{fields}
<label for="factor">Authenticator or recovery code</label>
<input id="factor" name="factor" type="password" autocomplete="one-time-code" maxlength="24"
       aria-describedby="factor-help"><small id="factor-help">Leave blank if you have yet to enroll.</small>
<button class="primary">Open workspace</button></form>{link}'''))


def date(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime('%d %b, %H:%M UTC')


def activity_rows(activity):
    return ''.join(f'''<tr><td>{esc(EVENTS.get(row['action'], row['action']))}</td>
<td>{esc(row['name'])}</td><td>{date(row['ts'])}</td></tr>''' for row in activity) or '<tr><td colspan="3">No activity recorded.</td></tr>'


def tenant_rows(tenants):
    items = []
    for row in tenants:
        tenant = quote(row['id'], safe='')
        state = 'Active' if row['active'] else 'Inactive'
        tone = 'good' if row['active'] else 'neutral'
        domain = esc(row['domain']) if row['domain'] else 'No domain'
        check = 'Verified' if row['verified'] else 'Unverified'
        items.append(f'''<tr><th scope="row"><a href="/tenants/{tenant}">{esc(row['name'])}</a></th>
<td><span class="badge {tone}">{state}</span></td>
<td>{domain}<small>{check if row['domain'] else ''}</small></td><td>{row['used']:,} / {row['daily']:,}</td></tr>''')
    return ''.join(items) or '<tr><td colspan="4">No matching tenants.</td></tr>'


def tenant_table(tenants):
    return f'''<div class="table-scroll"><table><thead><tr><th scope="col">Tenant</th><th scope="col">Status</th>
<th scope="col">Sending domain</th><th scope="col">Recipients / day</th></tr></thead>
<tbody>{tenant_rows(tenants)}</tbody></table></div>'''


def audit_table(activity):
    return f'''<div class="table-scroll"><table><thead><tr><th scope="col">Action</th><th scope="col">Tenant</th>
<th scope="col">Recorded</th></tr></thead><tbody>{activity_rows(activity)}</tbody></table></div>'''


def overview(data, session, *, menu=None, pilot=False, commercial=False):
    stats, tenants, activity, queue = data
    numbers = (('Tenants', stats['tenants']), ('Active tenants', stats['active']),
               ('Delivered', stats['delivered']), ('Held', stats['held']))
    cards = metric_cards(numbers)
    add = '<a class="button primary" href="/tenants#new">Create tenant</a>' if session.can_manage else ''
    if pilot:
        label = 'Organization registrations' if commercial else 'Pilot registrations'
        add = f'<a class="button primary" href="/pilot">{label}</a>'
    return shell('Overview', f'''<div class="page-title dashboard-hero"><div><h1>Platform overview</h1>
<p class="muted">Monitor tenants, review activity, and manage the held delivery queue.</p></div>{add}</div>
<section class="metrics" aria-label="Workspace totals">{cards}</section>
<section class="panel"><div class="panel-head"><h2>Tenants</h2><a href="/tenants">View all</a></div>{tenant_table(tenants[:5])}</section>
<div class="lower"><section class="panel"><div class="panel-head"><h2>Recent audit activity</h2><a href="/audit">View audit</a></div>{audit_table(activity[:5])}</section>
<section class="panel"><div class="panel-head"><h2>Queue health</h2><a href="/queue">View queue</a></div><dl class="queue-list">
<div><dt>Held messages</dt><dd>{stats['held']}</dd></div>
<div><dt>Unknown outcomes</dt><dd>{queue['unknown_delivery_jobs']}</dd></div>
<div><dt>Missing dispatch jobs</dt><dd>{queue['missing_dispatch_jobs']}</dd></div>
</dl></section></div>''', active='/', session=session, menu=menu)


def tenants(rows, search, session, message=''):
    add = '<a class="button primary" href="#new">Create tenant</a>' if session.can_manage else ''
    form = f'''
<section class="panel form-panel" id="new"><h2>Create tenant</h2><p class="muted">New tenants begin inactive. Activation requires a verified sending domain.</p>
<form method="post" action="/tenants">{token(session.csrf)}<div class="form-grid">
<label>Tenant name<input name="name" required maxlength="120"></label>
<label>Per minute<input name="rpm" required type="number" min="1" max="10000000" value="60"></label>
<label>Per hour<input name="hourly" required type="number" min="1" max="10000000" value="1000"></label>
<label>Per day<input name="daily" required type="number" min="1" max="10000000" value="5000"></label>
<label>Per 30 days<input name="monthly" required type="number" min="1" max="10000000" value="100000"></label></div>
<button class="primary">Create inactive tenant</button></form></section>''' if session.can_manage else ''
    return shell('Tenants', f'''<div class="page-title"><h1>Tenants</h1>{add}</div>
{notice(message)}<section class="panel"><div class="panel-head"><form class="search" method="get" action="/tenants">
<label class="sr-only" for="q">Search tenants</label><input id="q" name="q" type="search" placeholder="Search tenant or domain" value="{esc(search)}" maxlength="100">
<button class="quiet">Search</button></form></div>{tenant_table(rows)}</section>
{form}''', active='/tenants', session=session)


def operation_form(tenant, session, body, action_url=None):
    action = action_url or '/tenants/' + quote(tenant, safe='')
    return f'<form method="post" action="{esc(action)}" class="operation">{token(session.csrf)}{body}</form>'


def operation_button(action, label, tone='quiet'):
    return f'<button class="{tone}" name="operation" value="{action}">{label}</button>'


def domain_panel(tenant, domains, session, action_url=None, *, commercial=False):
    proof_label = 'Published TXT value' if commercial else 'TXT value'
    verify_label = 'Verify DNS' if commercial else 'Verify locally'
    placeholder = 'mail.example.com' if commercial else 'mail.example.test'
    items = []
    for row in domains:
        verified = row['active'] and row['verified_at']
        name = esc(row['domain'])
        action = ''
        if session.can_manage:
            hidden = f'<input type="hidden" name="domain" value="{name}">'
            if verified:
                action = operation_form(tenant, session, hidden + operation_button('domain-disable', 'Disable domain'), action_url)
            else:
                action = operation_form(tenant, session, hidden + f'<label>{proof_label}<input name="proof" required maxlength="100"></label>'
                                         + operation_button('domain-verify', verify_label), action_url)
        state = 'Verified' if verified else 'Inactive' if row['verified_at'] else 'Unverified'
        items.append(f'<li><div><strong>{name}</strong><small>{state}</small></div>{action}</li>')
    form = ''
    if session.can_manage:
        form = operation_form(tenant, session, f'<label>New domain<input name="domain" placeholder="{placeholder}" required maxlength="253"></label>'
                              + operation_button('domain-challenge', 'Create TXT challenge'), action_url)
    return f'<section class="panel form-panel"><h2>Sending domains</h2><ul class="configuration-list">{"".join(items) or "<li>No sending domain</li>"}</ul>{form}</section>'


def credential_panel(tenant, credentials, session, action_url=None):
    items = []
    for row in credentials:
        state = 'Revoked' if row['revoked_at'] else 'Active' if row['active'] else 'Inactive'
        action = ''
        if session.can_manage and not row['revoked_at']:
            body = f'<input type="hidden" name="credential" value="{esc(row["id"])}">'
            if not row['active']:
                body += operation_button('credential-activate', 'Activate key')
            body += operation_button('credential-rotate', 'Rotate key') + operation_button('credential-revoke', 'Revoke key')
            action = operation_form(tenant, session, body, action_url)
        items.append(f'<li><div><strong>{esc(row["channel"].upper())} · {state}</strong><small>{esc(row["id"])}</small></div>{action}</li>')
    form = ''
    if session.can_manage:
        form = operation_form(tenant, session, '<label>Channel<select name="channel"><option value="api">API</option><option value="smtp">SMTP</option></select></label>'
                              + operation_button('credential-issue', 'Create key'), action_url)
    return f'<section class="panel form-panel"><h2>Credentials</h2><ul class="configuration-list">{"".join(items) or "<li>No credentials</li>"}</ul>{form}</section>'


def result_panel(result, *, commercial=False):
    if not result:
        return ''
    if 'secret' in result:
        return f'<section class="notice" role="status"><strong>Key shown once</strong><code>{esc(result["secret"])}</code></section>'
    instruction = ('Publish this TXT record in your DNS, then enter the same value in the verification form.'
                   if commercial else 'Copy this TXT value into the local verification form.')
    return f'''<section class="notice" role="status"><strong>DNS TXT challenge</strong><code>{esc(result['name'])}</code>
<code>{esc(result['value'])}</code><p>{instruction}</p></section>'''


def detail(data, session, message='', result=None, *, workspace='', commercial=False):
    row, domains, usage, credentials = data
    tenant = quote(row['id'], safe='')
    operation = 'suspend' if row['active'] else 'activate' if row['approved'] else 'approve'
    verified = any(domain['verified_at'] and domain['active'] for domain in domains)
    control = operation_form(tenant, session, operation_button(operation, operation.capitalize() + ' tenant')) if session.can_manage and (row['active'] or verified) else ''
    limits = ''.join(f'<div><dt>{label}</dt><dd>{usage["windows"][key]["used"]:,} / {usage["windows"][key]["limit"]:,}</dd></div>'
                     for key, label in (('rpm', 'Minute'), ('hourly', 'Hour'), ('daily', 'Day'), ('monthly', '30 days')))
    limit_inputs = ''.join(f'<label>{label}<input name="{key}" type="number" min="1" max="10000000" value="{row[key]}" required></label>'
                           for key, label in (('rpm', 'Per minute'), ('hourly', 'Per hour'), ('daily', 'Per day'), ('monthly', 'Per 30 days')))
    edit = operation_form(tenant, session, limit_inputs + operation_button('update-limits', 'Save limits')) if session.can_manage else ''
    state = 'Active' if row['active'] else 'Inactive'
    approval = 'Approved' if row['approved'] else 'Approval pending'
    return shell(row['name'], f'''<a class="breadcrumb" href="/tenants">All tenants</a>
<div class="page-title"><div><h1>{esc(row['name'])}</h1><p class="muted">{state} · {approval}</p></div>{control}</div>
{notice(message)}{result_panel(result, commercial=commercial)}<div class="lower"><div>{domain_panel(tenant, domains, session, commercial=commercial)}{credential_panel(tenant, credentials, session)}</div>
<section class="panel form-panel"><h2>Usage by limit</h2><dl class="queue-list">{limits}</dl>{edit}</section></div>{workspace}''', active='/tenants', session=session)


def audit(rows, staff_events, session):
    labels = {
        'staff-sign-in': 'Signed in', 'staff-create': 'Account created',
        'staff-role': 'Access role changed', 'staff-suspend': 'Account suspended',
        'staff-restore': 'Account restored', 'staff-reset': 'Access reset',
        'staff-mfa-enrolled': 'Authenticator enrolled', 'staff-recovery-used': 'Recovery code used',
        'staff-password-initialized': 'Initial password issued', 'staff-password-changed': 'Password changed',
    }
    entries = ''.join(f"""<tr><td>{esc(labels.get(row['action'], row['action']))}</td><td>{esc(row['actor'])}</td>
<td>{esc(row['target'])}</td><td>{date(row['ts'])}</td></tr>""" for row in staff_events)
    entries = entries or '<tr><td colspan="4">No staff activity recorded.</td></tr>'
    return shell('Audit', f'''<div class="page-title"><h1>Audit</h1></div>
<section class="panel"><h2>Tenant activity</h2>{audit_table(rows)}</section>
<section class="panel"><h2>Staff access</h2><div class="table-scroll"><table><thead><tr>
<th scope="col">Action</th><th scope="col">Actor</th><th scope="col">Account</th><th scope="col">Recorded</th>
</tr></thead><tbody>{entries}</tbody></table></div></section>''', active='/audit', session=session)


def account(staff, session, message='', *, secret=None, recovery=None, layout=shell,
            password_auth=False, authenticator_host=''):
    content = ''
    if recovery:
        items = ''.join(f'<li><code>{esc(value)}</code></li>' for value in recovery)
        content = f'<div class="notice"><strong>Save your one-time recovery codes</strong><ul>{items}</ul></div>'
    elif secret:
        issuer = 'MS Sketch ESP'
        account_label = f"{staff['id']} ({authenticator_host})" if authenticator_host else staff['id']
        label = quote(issuer, safe='') + ':' + quote(account_label, safe='')
        options = urlencode({'secret': secret, 'issuer': issuer, 'digits': 6, 'period': 30})
        uri = f'otpauth://totp/{label}?{options}'
        content = f'''<div id="mfa-qr" hidden>
<p>Scan this QR code using your authenticator app.</p>
<canvas id="mfa-qr-image" data-uri="{esc(uri)}" role="img" aria-label="Authenticator setup QR code"></canvas></div>
<p>For manual setup, add a time-based account with this setup key.</p>
<code id="mfa-setup-key">{esc(secret)}</code>
<form class="operation" method="post" action="/account">{token(session.csrf)}
<input type="hidden" name="operation" value="mfa-confirm">
<label>Authenticator code<input name="factor" required inputmode="numeric" maxlength="6" autocomplete="one-time-code"></label>
<button class="primary">Confirm authenticator</button></form>'''
    elif not staff['mfa']:
        content = f'''<form method="post" action="/account">{token(session.csrf)}
<input type="hidden" name="operation" value="mfa-start"><button class="primary">Set up authenticator</button></form>'''
    state = 'Enabled' if staff['mfa'] else 'Setup available'
    if session.enrollment_only:
        state = 'Set up your authenticator to open the workspace.'
    password_form = ''
    if password_auth and not session.enrollment_only:
        password_form = f'''<section class="panel form-panel"><h2>Change password</h2>
<form class="operation" method="post" action="/account">{token(session.csrf)}
<input type="hidden" name="operation" value="password-change">
<label>Current password<input name="current" type="password" autocomplete="current-password" maxlength="128" required></label>
{password_inputs(confirm=True)}<button class="primary">Change password</button></form></section>'''
    return layout('Account', f'''<div class="page-title"><div><h1>Account</h1>
<p class="muted">{esc(staff['name'])} · {esc(staff['id'])}</p></div></div>
<section class="panel form-panel"><h2>Authenticator</h2><p>{state}</p>{notice(message)}{content}</section>{password_form}''',
                 active='/account', session=session, script=AUTHENTICATOR_SCRIPT if secret else None)


def role_options(selected='auditor'):
    return ''.join(f'<option value="{role}"{" selected" if selected == role else ""}>{label}</option>'
                   for role, label in (('auditor', 'Auditor'), ('admin', 'Administrator')))


def password_inputs(*, email=False, confirm=False, required=True):
    fields = []
    required_attr = ' required' if required else ''
    if email:
        fields.append(f'<label>Email address<input name="email" type="email" maxlength="254" autocomplete="off"{required_attr}></label>')
    fields.append(f'<label>New password<input name="password" type="password" minlength="15" maxlength="128" autocomplete="new-password"{required_attr}></label>')
    if confirm:
        fields.append('<label>Confirm password<input name="confirm" type="password" minlength="15" maxlength="128" autocomplete="new-password" required></label>')
    return ''.join(fields)


def access(accounts, session, message='', *, issued=None, password_auth=False):
    entries = []
    for row in accounts:
        state = 'Active' if row['active'] else 'Suspended'
        mfa = 'Enrolled' if row['mfa'] else 'Available'
        controls = 'Current account'
        if row['id'] != session.account:
            reset_fields = password_inputs(email=True, required=False) if password_auth else ''
            reset_label = 'Set password and reset MFA' if password_auth else 'Reset access code and MFA'
            toggle = 'staff-suspend' if row['active'] else 'staff-restore'
            toggle_label = 'Suspend' if row['active'] else 'Restore'
            controls = f'''<form class="operation" method="post" action="/access">{token(session.csrf)}
<input type="hidden" name="account" value="{esc(row['id'])}">
<label>Role<select name="role">{role_options(row['role'])}</select></label>
<button class="quiet" name="operation" value="staff-role">Change role</button>
<button class="quiet" name="operation" value="{toggle}">{toggle_label}</button>
{reset_fields}<button class="quiet" name="operation" value="staff-reset">{reset_label}</button></form>'''
        entries.append(f'''<tr><th scope="row">{esc(row['name'])}<small>{esc(row['id'])}</small></th>
<td>{esc(row['role'].capitalize())}</td><td>{state}</td><td>{mfa}</td><td>{controls}</td></tr>''')
    issued_panel = ''
    if issued:
        issued_panel = f'<div class="notice"><strong>Access code for {esc(issued[0])} · shown once</strong><code id="issued-access-code">{esc(issued[1])}</code></div>'
    return shell('Access', f'''<div class="page-title"><h1>Staff access</h1></div>{notice(message)}{issued_panel}
<section class="panel"><h2>Accounts</h2><div class="table-scroll"><table><thead><tr>
<th scope="col">Account</th><th scope="col">Role</th><th scope="col">Status</th>
<th scope="col">MFA</th><th scope="col">Actions</th></tr></thead><tbody>{''.join(entries)}</tbody></table></div></section>
<section class="panel form-panel"><h2>Create staff account</h2>
<form class="operation" method="post" action="/access">{token(session.csrf)}
<input type="hidden" name="operation" value="staff-create">
<label>Display name<input name="name" required maxlength="80"></label>
{password_inputs(email=True) if password_auth else ''}
<label>Role<select name="role">{role_options()}</select></label><button class="primary">Create account</button></form></section>''',
                 active='/access', session=session)


def queue(rows, current, session, message='', *, rehearsals=None, reports=False):
    items = []
    for row in rows:
        actions = ''
        submission = row['submission']
        available = rehearsals is not None and submission in rehearsals
        scenario = rehearsals.get(submission) if available else None
        if session.can_manage and row['state'] == 'held' and row['attempts'] == 0:
            actions = operation_button('cancel', 'Cancel held job')
            if available:
                actions += operation_button('rehearse-delivery', 'Simulate delivery')
                actions += operation_button('rehearse-bounce', 'Simulate permanent failure')
        if session.can_manage and scenario and row['delivery'] == 'accepted':
            actions = operation_button('rehearse-' + scenario, 'Retry simulated feedback')
        control = ''
        if actions:
            control = f'''<form class="operation" method="post" action="/queue">{token(session.csrf)}
<input type="hidden" name="submission" value="{esc(submission)}">{actions}</form>'''
        outcome = row['delivery'].capitalize()
        if row['delivery'] != row['state']:
            outcome += f' · {row["state"]}'
        if scenario:
            outcome = 'Simulation · ' + outcome
        items.append(f'''<tr><th scope="row"><code>{esc(row['submission'])}</code></th>
<td><a href="/tenants/{quote(row['tenant'], safe='')}">{esc(row['name'])}</a></td><td>{esc(outcome)}</td>
<td>{row['attempts']}</td><td>{date(row['updated_at'])}</td><td>{control}</td></tr>''')
    options = ''.join(f'<option value="{item}"{(" selected" if item == current else "")}>{item.capitalize()}</option>' for item in QUEUE_STATES)
    summary = 'Local delivery lab. Simulations use a test provider.' if rehearsals is not None else 'Unknown delivery outcomes require reconciliation.'
    link = '<a class="button quiet" href="/reports">Delivery report</a>' if reports else ''
    return shell('Queue', f'''<div class="page-title"><div><h1>Queue</h1>
<p class="muted">{summary}</p></div>{link}</div>{notice(message)}
<section class="panel"><div class="panel-head"><form class="operation" action="/queue" method="get">
<label>Dispatch state<select name="state"><option value="">All jobs</option>{options}</select></label>
<button class="quiet">Filter</button></form></div><div class="table-scroll"><table><thead><tr>
<th>Submission</th><th>Tenant</th><th>Outcome</th><th>Attempts</th><th>Updated</th><th>Action</th>
</tr></thead><tbody>{''.join(items) or '<tr><td colspan="6">No matching jobs.</td></tr>'}</tbody></table></div></section>''', active='/queue', session=session)


def abuse(data, session, message=''):
    tenants, entries = data
    rows = ''.join(f'<tr><th scope="row">{esc(row["recipient"])}</th><td>{esc(row["name"])}</td><td>{date(row["ts"]) if row["ts"] else "—"}</td></tr>'
                   for row in entries) or '<tr><td colspan="3">No suppressions recorded.</td></tr>'
    form = ''
    if session.can_manage:
        options = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])}</option>' for row in tenants)
        form = f'''<section class="panel form-panel"><h2>Add manual suppression</h2><form class="operation" method="post" action="/abuse">
{token(session.csrf)}<label>Tenant<select name="tenant" required>{options}</select></label>
<label>Recipient email<input type="email" name="recipient" placeholder="receiver@example.test" required maxlength="254"></label>
<button class="primary">Suppress recipient</button></form></section>'''
    return shell('Suppression', f'''<div class="page-title"><h1>Suppression</h1></div>{notice(message)}
<section class="panel"><div class="table-scroll"><table><thead><tr><th>Recipient</th><th>Tenant</th><th>Recorded</th></tr>
</thead><tbody>{rows}</tbody></table></div></section>{form}''', active='/abuse', session=session)


def dollars(cents):
    return f'${cents // 100:,}.{cents % 100:02d}'


def billing_form(session, inputs, buttons):
    return f'<form class="operation" action="/billing" method="post">{token(session.csrf)}{inputs}{buttons}</form>'


def billing(data, session, message=''):
    plans, tenants, subscriptions, invoices, totals = data
    plan_rows = ''.join(f'<tr><th scope="row">{esc(plan_display_name(p["name"]))}</th><td>{dollars(p["monthly_cents"])}</td><td>{dollars(p["annual_cents"])}</td></tr>'
                        for p in plans)
    subscription_rows = []
    for row in subscriptions:
        action = ''
        if session.can_manage and row['active']:
            buttons = operation_button('invoice-issue', 'Issue invoice') + operation_button('subscription-cancel', 'Cancel subscription')
            action = billing_form(session, f'<input type="hidden" name="tenant" value="{esc(row["tenant"])}">', buttons)
        state = 'Active' if row['active'] else 'Cancelled'
        subscription_rows.append(f'''<tr><th scope="row">{esc(row['name'])}</th><td>{esc(plan_display_name(row['plan']))}</td>
<td>{esc(row['cadence'].capitalize())}</td><td>{state}</td><td>{action}</td></tr>''')
    invoice_rows = []
    for row in invoices:
        action = ''
        if session.can_manage and row['status'] == 'open':
            action = billing_form(session, f'<input type="hidden" name="invoice" value="{esc(row["id"])}">',
                                  operation_button('payment-simulate', 'Record test payment'))
        invoice_rows.append(f'''<tr><th scope="row">{esc(row['name'])}<small>{esc(row['period'])}</small></th>
<td>{esc(plan_display_name(row['plan_name']))}</td><td>{dollars(row['cents'])}</td><td>{esc(row['status'].capitalize())}</td><td>{action}</td></tr>''')
    create = assign = ''
    if session.can_manage:
        create = billing_form(session, '''<label>Plan name<input name="name" maxlength="80" required></label>
<label>Monthly price in USD<input name="monthly_price" inputmode="decimal" required></label>
<label>Annual price in USD<input name="annual_price" inputmode="decimal" required></label>''', operation_button('plan-create', 'Create plan'))
        plan_options = ''.join(f'<option value="{esc(p["id"])}">{esc(plan_display_name(p["name"]))}</option>' for p in plans)
        tenant_options = ''.join(f'<option value="{esc(t["id"])}">{esc(t["name"])}</option>' for t in tenants)
        assign = billing_form(session, f'''<label>Tenant<select name="tenant">{tenant_options}</select></label>
<label>Plan<select name="plan">{plan_options}</select></label><label>Interval<select name="cadence"><option value="monthly">Monthly</option><option value="annual">Annual</option></select></label>''',
                              operation_button('plan-assign', 'Assign plan'))
    create_panel = f'<div class="form-panel">{create}</div>' if create else ''
    assign_panel = f'<div class="form-panel">{assign}</div>' if assign else ''
    return shell('Billing', f'''<div class="page-title"><div><h1>Billing</h1><p class="muted">Manage plans and invoices in USD. Payments are simulated in this workspace.</p></div></div>{notice(message)}
<section class="metrics" aria-label="Billing totals"><div class="metric panel"><span>Open invoices</span><strong>{dollars(totals['due'])}</strong></div>
<div class="metric panel"><span>Simulated payments</span><strong>{dollars(totals['received'])}</strong></div></section>
<section class="panel"><div class="panel-head"><h2>Plans</h2></div><div class="table-scroll"><table>
<thead><tr><th>Plan</th><th>Monthly</th><th>Annual</th></tr></thead><tbody>{plan_rows}</tbody></table></div>{create_panel}</section>
<section class="panel stacked"><div class="panel-head"><h2>Subscriptions</h2></div><div class="table-scroll"><table>
<thead><tr><th>Tenant</th><th>Plan</th><th>Interval</th><th>Status</th><th>Action</th></tr></thead>
<tbody>{''.join(subscription_rows) or '<tr><td colspan="5">No subscriptions assigned.</td></tr>'}</tbody></table></div>{assign_panel}</section>
<section class="panel stacked"><div class="panel-head"><h2>Invoices</h2></div><div class="table-scroll"><table>
<thead><tr><th>Tenant</th><th>Plan</th><th>Amount</th><th>Status</th><th>Action</th></tr></thead>
<tbody>{''.join(invoice_rows) or '<tr><td colspan="5">No invoices issued.</td></tr>'}</tbody></table></div></section>''', active='/billing', session=session)
