"""Customer preview pages over synthetic, tenant-scoped records."""

import views
import hashlib
import json
import re
import time
from functools import lru_cache
from zoneinfo import available_timezones
from pathlib import Path
from urllib.parse import quote, urlencode

import suite_onboarding
import suite_reports
import suite_share
from billing import plan_display_name
from model import new_id
from views import date, dollars, esc, notice, operation_button, token


MENU = (
    ('/', 'Overview'), ('/contacts', 'Contacts'), ('/templates', 'Templates'), ('/campaigns', 'Campaigns'),
    ('/sending', 'Sending'), ('/team', 'Team'), ('/billing', 'Billing'), ('/developers', 'Developers'),
    ('/automation', 'Automation'), ('/analytics', 'Analytics'), ('/account', 'Account'),
)


def layout(title, content, **kwargs):
    return views.shell(title, content, menu=MENU, product='Workspace', roles=('Owner', 'Viewer'), **kwargs)


def login(error=''):
    return views.login(error, layout=layout)


def account(staff, session, *args, **kwargs):
    return views.account(staff, session, *args, **kwargs, layout=layout)


def form(path, session, fields, buttons):
    return f'<form class="operation" method="post" action="{path}">{token(session.csrf)}{fields}{buttons}</form>'


def table(columns, rows, empty, *, stack=True, inline_actions=False):
    header = ''.join(f'<th scope="col">{esc(value)}</th>' for value in columns)
    # data-label lets narrow screens stack each row as label/value pairs instead of scrolling sideways.
    cell = (lambda label, value: f'<td data-label="{esc(label)}">{value}</td>') if stack else (lambda label, value: f'<td>{value}</td>')
    def render_row(values):
        cells = ''.join(cell(label, value) for label, value in zip(columns, values))
        if inline_actions and values[-1]:
            return (f'<tr>{cells}</tr><tr class="campaign-controls"><td data-label="" '
                    f'colspan="{len(columns)}">{values[-1]}</td></tr>')
        return f'<tr>{cells}</tr>'
    body = ''.join(render_row(values) for values in rows)
    if not body:
        body = f'<tr><td class="table-empty" colspan="{len(columns)}">{esc(empty)}</td></tr>'
    return f'{views.table_region(", ".join(columns) + " table", stack=stack)}<table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>'


def controls(title, content):
    return f'<section class="panel form-panel"><h2>{title}</h2>{content}</section>'


def sending_dns_guide():
    return '''<details class="panel form-panel dns-guide"><summary>How to connect your sending domain</summary>
<ol>
<li><strong>Choose your domain.</strong> For an address like hello@example.com, enter example.com under Sending domains and select <strong>Create TXT challenge</strong>.</li>
<li><strong>Open the DNS provider that hosts your domain’s nameservers.</strong> It may be different from the company where you bought the domain. Keep this workspace open while you edit DNS.</li>
<li><strong>Verify ownership.</strong> Add a TXT record using the displayed _esp-verification name and value. Leave TTL at its default, save, then paste the value into <strong>Published TXT value</strong> here and select <strong>Verify DNS</strong>. Keep this record.</li>
<li><strong>Set up email authentication.</strong> After ownership is verified, find your exact sending domain under <strong>Email authentication records</strong>. Use its own Postal ownership value and DKIM host and key. SPF uses the shared ESP include shown in the SPF row.</li>
</ol>
<details><summary>How to enter the Name / Host field</summary>
<p>If the editor asks for a full DNS name, copy the whole name shown. If it automatically appends your zone, remove that suffix once. For the zone itself, use @ or the provider’s root-domain setting.</p>
<p>For example, in the example.com zone, _esp-verification.example.com becomes <code>_esp-verification</code>. For a sender at news.example.com, the same zone uses <code>_esp-verification.news</code>.</p></details>
<p><strong>DNS provider guides</strong></p>
<ul>
<li><a href="https://www.godaddy.com/help/add-a-txt-record-19232" target="_blank" rel="noopener noreferrer">GoDaddy — add a TXT record</a></li>
<li><a href="https://www.hostinger.com/support/1583664-how-to-manage-txt-records-at-hostinger/" target="_blank" rel="noopener noreferrer">Hostinger — manage TXT records in hPanel</a></li>
<li><a href="https://www.namecheap.com/support/knowledgebase/article.aspx/317/2237/how-do-i-add-txtspfdkimdmarc-records-for-my-domain/" target="_blank" rel="noopener noreferrer">Namecheap — add TXT, SPF and DKIM records</a></li>
<li><a href="https://developers.cloudflare.com/dns/manage-dns-records/how-to/create-dns-records/" target="_blank" rel="noopener noreferrer">Cloudflare — create a DNS record</a></li>
</ul></details>'''


INBOX_TIPS = (
    ('check-circle', 'Authenticate your domain', 'SPF, DKIM and DMARC should all pass. Add every record shown on this page to your DNS.'),
    ('mail', 'Send from your own domain', 'Use one consistent address such as hello@yourdomain.com. Never send as a Gmail, Yahoo or Outlook address.'),
    ('users', 'Email people who asked', 'Only send to contacts who opted in. Never buy or rent lists, and remove addresses that bounce.'),
    ('activity', 'Warm up slowly', 'Start with your most engaged contacts and grow volume step by step over two to four weeks.'),
    ('edit', 'Write like a person', 'Clear subject lines, no ALL CAPS or “FREE!!!”, a healthy mix of text and images, and no link shorteners.'),
    ('ban', 'Make leaving easy', 'Every campaign includes a one-click unsubscribe. A missing exit gets you reported as spam instead.'),
    ('building', 'Be easy to recognise', 'Keep your brand name in the From name and a real postal address and reply address in the footer.'),
    ('chart', 'Watch your numbers', 'Keep spam complaints under 0.1% and bounces under 2%. Pause and clean the list if they climb.'),
)


def dns_status(tenant, domain, directory=Path('/run/esp-sending-dns')):
    """Record statuses from the sending DNS snapshot, or an empty dict when no check has run yet."""
    key = hashlib.sha256((tenant + '\0' + domain).encode()).hexdigest()
    try:
        snapshot = json.loads((directory / key).read_text(encoding='utf-8'))
        if snapshot['domain'] != domain:
            return {}
        return {purpose: status for purpose, _, _, status in snapshot['records']}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def inbox_guide(tenant, domains, directory=Path('/run/esp-sending-dns')):
    """Deliverability poster for the Sending page: authentication status, a DMARC starter record and sending habits."""
    verified = [row['domain'] for row in domains if row['active'] and row['verified_at']]
    domain = verified[0] if verified else 'yourdomain.com'
    status = dns_status(tenant, domain, directory) if verified else {}

    def state(purpose, done_text):
        if status.get(purpose) == 'OK':
            return done_text, 'is-done', 'check'
        if not verified:
            return 'Verify a sending domain first', 'is-todo', 'alert'
        return 'Not passing yet. Add the record shown above', 'is-todo', 'alert'
    record = (suite_share.copy_field('Name / Host', '_dmarc', 'dmarc-name')
              + suite_share.copy_field('Value', 'v=DMARC1; p=none; adkim=r; aspf=r;', 'dmarc-value'))
    checks = ''.join(f'<li class="ig-auth-item {css}"><span class="ig-auth-dot">{views.icon(symbol)}</span>'
                     f'<strong>{name}</strong><span>{text}</span></li>' for name, (text, css, symbol) in (
                         ('SPF', state('SPF', 'Passing. Our servers may send for your domain')),
                         ('DKIM', state('DKIM', 'Passing. Each email is signed with your domain key')),
                         ('DMARC', ('Recommended. Add the TXT record below', 'is-todo', 'alert'))))
    tips = ''.join(f'<li class="ig-tip"><span class="ig-num">{index:02d}</span><span class="ig-icon">{views.icon(symbol)}</span>'
                   f'<strong>{esc(title)}</strong><p>{esc(text)}</p></li>' for index, (symbol, title, text) in enumerate(INBOX_TIPS, 1))
    return (f'<section class="inbox-guide" id="inbox-guide" aria-labelledby="inbox-guide-title">'
            f'<div class="ig-hero"><div class="ig-hero-copy"><p class="ig-eyebrow">{views.icon("sparkle")}Deliverability guide</p>'
            '<h2 id="inbox-guide-title">Land in the inbox, <span>not in spam</span></h2>'
            '<p>Mailbox providers like Gmail and Outlook decide where your email lands. Follow these steps and your '
            'campaigns reach the inbox far more often.</p></div>'
            f'<div class="ig-auth"><p class="ig-auth-title">Email authentication · {esc(domain)}</p><ul>{checks}</ul></div></div>'
            '<div class="ig-dmarc"><div class="ig-dmarc-copy"><span class="ig-step">Step 1</span><h3>Add your DMARC record</h3>'
            f'<p>In the DNS settings for <strong>{esc(domain)}</strong>, add a TXT record with these details. '
            'Start with <code>p=none</code>; once reports look clean you can tighten it to <code>p=quarantine</code>.</p></div>'
            f'<div class="ig-dmarc-fields">{record}</div></div>'
            f'<div class="ig-tips-head"><span class="ig-step">Step 2</span><h3>Habits that keep you out of spam</h3></div>'
            f'<ol class="ig-tips">{tips}</ol>'
            '<div class="ig-foot"><p><strong>Before every send:</strong> test it to yourself, check the subject and links, '
            'confirm the audience opted in, then send.</p>'
            '<a class="button quiet" href="https://postmaster.google.com/" target="_blank" rel="noopener noreferrer">'
            f'{views.icon("chart")}Gmail Postmaster Tools</a></div></section>')


def sending_dns_panel(tenant, domains, directory=Path('/run/esp-sending-dns')):
    sections = []
    for domain in domains:
        if not domain['active'] or not domain['verified_at']:
            continue
        name = domain['domain']
        key = hashlib.sha256((tenant + '\0' + name).encode()).hexdigest()
        try:
            snapshot = json.loads((directory / key).read_text(encoding='utf-8'))
            if snapshot['domain'] != name:
                raise ValueError('Domain mismatch')
            records = []
            for index, (purpose, host, value, status) in enumerate(snapshot['records']):
                status = 'Verified' if status == 'OK' else status
                badge = views.badge(esc(status), 'good' if status == 'Verified' else 'warning')
                ident = f'dns-{len(sections)}-{index}'
                host_field = suite_share.copy_field('Full DNS name', host, ident + '-name')
                value_field = suite_share.copy_field('TXT value', value, ident + '-value', multiline=purpose == 'DKIM')
                records.append(f'<section class="dns-record"><div class="dns-purpose"><h4>{esc(purpose)}</h4>'
                               f'{badge}</div>{host_field}{value_field}</section>')
            checked = snapshot['checked']
            stamp = 'Last checked ' + date(checked)
            if time.time() - checked > 900:
                stamp += ' ? Refresh delayed'
            details = ''.join(records)
        except (OSError, ValueError, KeyError, TypeError):
            stamp = 'Waiting for the first DNS check'
            details = '<p>Preparing DNS instructions. Refresh in a few minutes.</p>'
        sections.append(f'<section class="dns-domain"><header><h3>{esc(name)}</h3>'
                        f'<small>{stamp}</small></header>{details}</section>')
    if not sections:
        return ''
    return ('''<section class="panel form-panel dns-records">
<div class="section-head"><h2>Email authentication records</h2>
<a class="button quiet" href="/sending">Refresh DNS results</a></div>
<p>Add Postal ownership and DKIM as separate TXT records. Copy the full DKIM key into one record.</p>
<p>If SPF already exists, add the <code>include:</code> entry before the final <code>all</code> mechanism.
Otherwise, add the SPF value below as a new TXT record.</p>'''
            + ''.join(sections) + '<p>ESP checks DNS about every two minutes.</p></section>')


def pilot_registration(message='', *, fields=None, code=None, registered=False, password_auth=False, commercial=False):
    if registered and code is None:
        return '''<section class="login panel pilot-registration"><h1>Organization registered</h1>
<p>Sign in with your email address and password to see your workspace status.</p>
<a class="button primary" href="/login">Go to sign in</a></section>'''
    if code is not None:
        return '''<section class="login panel pilot-registration"><h1>Organization registered</h1>
<p>Sign in to check your workspace status.</p>''' + f'''
<div class="notice warning"><strong>Save your access code</strong><p>This code is shown once. Store it in your password manager.</p>
<code id="pilot-owner-code">{esc(code)}</code></div><a class="button primary" href="/login">Go to sign in</a></section>'''
    fields = fields or {}
    instruction = ('Use the invitation sent to your work email.' if commercial
                   else 'Use the invitation sent by your pilot coordinator. The pilot uses sample data and holds all delivery.')
    sample_confirmation = '' if commercial else ('<label class="check-field"><input type="checkbox" '
                            'name="pilot_held" value="yes" required> I’ll use sample data in the pilot.</label>')
    return f'''<section class="login panel pilot-registration"><h1>Register your organization</h1>
<p>{instruction}</p>{notice(message)}
<form method="post" action="/request-workspace" class="pilot-registration-form">
<label>Organization name<input name="name" maxlength="120" required autocomplete="organization" value="{esc(fields.get('name', ''))}"></label>
<label>Your name<input name="owner" maxlength="80" required autocomplete="name" value="{esc(fields.get('owner', ''))}"></label>
<label>Work email<input type="email" name="email" maxlength="254" required autocomplete="email" value="{esc(fields.get('email', ''))}"></label>
<label>Invitation code<input type="password" name="invite" maxlength="32" required autocomplete="off"></label>
{views.password_inputs(confirm=True) if password_auth else ''}
{sample_confirmation}
<button class="primary">Register organization</button></form><p><a href="/login">Back to sign in</a></p></section>'''


REGISTRATION_STATES = {'invited': ('Invited', 'neutral'), 'registered': ('Exploring · not submitted', 'warning'),
                       'pending': ('Awaiting review', 'info'), 'approved': ('Approved', 'good'),
                       'declined': ('Declined', 'danger'), 'revoked': ('Revoked', 'neutral')}


def signup_form(message='', fields=None, *, commercial=False, done=False, verify_email=False):
    """Public sign-up for a personal or organization workspace that is reviewed before it can send."""
    if done:
        return '''<section class="login panel pilot-registration"><h1>Your workspace is ready to explore</h1>
<p>Sign in with your email and password to explore your workspace. Open Billing when you are ready to subscribe. You can request sending approval from your overview.</p>
<a class="button primary" href="/login">Sign in</a></section>'''
    fields = fields or {}
    sample_confirmation = '' if commercial else ('<label class="check-field"><input type="checkbox" '
                            'name="pilot_held" value="yes" required> I’ll use sample data in the pilot.</label>')
    request_code = code_input = ''
    if verify_email:
        request_code = ('<form method="post" action="/signup/code"><label>Email for verification'
                        '<input type="email" name="email" maxlength="254" autocomplete="email" required></label>'
                        '<button>Send verification code</button></form>')
        code_input = ('<label>Verification code<input name="verification_code" maxlength="32" required '
                      'autocomplete="one-time-code" spellcheck="false"></label>')
    return f'''<section class="login panel pilot-registration"><h1>Create your workspace</h1>
<p>Sign up for yourself or your organization. After signing in, choose a plan in Billing. Sending requires workspace approval.</p>{notice(message)}{request_code}
<form method="post" action="/signup" class="pilot-registration-form">
<label>Organization name (optional)<input name="name" maxlength="120" autocomplete="organization" value="{esc(fields.get('name', ''))}"></label>
<label>Your name<input name="owner" maxlength="80" required autocomplete="name" value="{esc(fields.get('owner', ''))}"></label>
<label>Email address<input type="email" name="email" maxlength="254" required autocomplete="email" value="{esc(fields.get('email', ''))}"></label>
{code_input}{views.password_inputs(confirm=True)}
{sample_confirmation}
<button class="primary">Create workspace</button></form>
<p>Already have an account? <a href="/login">Sign in</a> · <a href="/plans">Compare plans</a></p></section>'''


def review_card(row, session, volumes):
    """A submitted sign-up with everything the reviewer needs and the review actions."""
    website = (f'<a href="{esc(row["website"])}" rel="noreferrer noopener">{esc(row["website"])}</a>'
               if row['website'] else 'Not provided')
    items = (('Contact', f'{esc(row["owner"] or "")}<br>{esc(row["email"])}'), ('Submitted', date(row['requested_at'])),
             ('Plan at submission', esc(row['plan_name'] or row['preferred_plan'])),
             ('Expected volume', esc(volumes.get(row['volume'], row['volume']))), ('Website', website))
    details = ''.join(f'<div><dt>{label}</dt><dd>{value}</dd></div>' for label, value in items)
    details += f'<div class="wide-field"><dt>What they will send</dt><dd class="prose">{esc(row["purpose"])}</dd></div>'
    actions = ''
    if session.can_manage:
        buttons = operation_button('approve', 'Approve workspace', 'primary') + operation_button('decline', 'Decline')
        actions = f'<div class="action-row">{form("/pilot", session, hidden("request", row["id"]), buttons)}</div>'
    organization = f'<a href="/tenants/{esc(row["tenant"])}">{esc(row["name"])}</a>'
    return (f'<article class="panel form-panel" id="request-{esc(row["id"])}"><div class="section-head">'
            f'<h3>{organization}</h3>{views.badge("Awaiting review", "info")}</div>'
            f'<dl class="detail-list">{details}</dl>{actions}</article>')


def pilot_admin(records, session, *, message='', invite=None, origin='', commercial=False, volumes=None):
    title = 'Organization registrations' if commercial else 'Pilot registrations'
    content = f'<div class="page-title"><h1>{title}</h1></div>' + notice(message)
    if invite:
        content += f'''<div class="notice info"><strong>Share this invitation privately</strong>
<p>Send the link and code to the invited work email. The code expires in seven days and can be used once.</p>
<p><a href="{esc(origin)}/request-workspace">{esc(origin)}/request-workspace</a></p><code id="pilot-invite">{esc(invite)}</code></div>'''
    if session.can_manage:
        content += controls('Invite an organization', form('/pilot', session,
            input_field('Invited work email', 'email', 254, field_type='email') +
            '<label>Reviewed sending purpose (required for preapproval; '
            'the public request must match)<input name="purpose" maxlength="1000"></label>'
            '<label class="consent-check wide-field"><input type="checkbox" name="preapprove" value="yes">I reviewed this organization and its '
            'sending purpose. Preapprove this email for eligible verified signups under 10,000 messages/month.'
            '</label>',
            operation_button('invite', 'Create invitation', 'primary')))
    submitted = [row for row in records if row['state'] == 'pending' and row['source'] == 'signup']
    if submitted:
        content += (f'<section class="stacked" aria-labelledby="review-heading"><h2 id="review-heading">Awaiting review '
                    f'<span class="muted">({len(submitted)})</span></h2><div class="review-list">'
                    + ''.join(review_card(row, session, volumes or {}) for row in submitted) + '</div></section>')
    rows = []
    for row in records:
        state, signup = row['state'], row['source'] == 'signup'
        buttons = ''
        if state == 'invited':
            buttons = operation_button('revoke', 'Revoke')
        elif state == 'pending' and signup:
            buttons = f'<a class="button quiet" href="#request-{esc(row["id"])}">Review</a>'
        elif state == 'pending':
            buttons = operation_button('approve', 'Approve workspace', 'primary') + operation_button('decline', 'Decline')
        elif state == 'registered':
            buttons = operation_button('decline', 'Decline')
        if buttons.startswith('<a '):
            actions = buttons
        else:
            actions = form('/pilot', session, hidden('request', row['id']), buttons) if session.can_manage and buttons else ''
        organization = esc(row['name'] or 'Awaiting registration')
        if row['tenant']:
            organization = f'<a href="/tenants/{esc(row["tenant"])}">{organization}</a>'
        organization += f'<br><span class="muted">{"Self sign-up" if signup else "Invitation"}</span>'
        contact = esc(row['email']) + (f'<br><span class="muted">{esc(row["owner"])}</span>' if row['owner'] else '')
        label, tone = REGISTRATION_STATES[state]
        when = ''
        if state == 'invited':
            when = 'Expires ' + date(row['expires_at'])
            if row['reviewed_by']:
                when += '<br>Preauthorized for ' + esc(row['purpose'])
        elif signup and row['requested_at']:
            when = 'Submitted ' + date(row['requested_at'])
        elif signup:
            when = 'Signed up ' + date(row['created_at'])
        rows.append((organization, contact, views.badge(label, tone), when, actions))
    return content + controls('All registrations', table(('Organization', 'Contact', 'Status', 'Date', 'Actions'),
                                                                 rows, 'No registrations yet.'))


def pilot_waiting(organization, state, *, commercial=False, billing=False):
    coordinator = 'workspace administrator' if commercial else 'pilot coordinator'
    if state == 'declined':
        title = 'Registration declined' if commercial else 'Pilot request declined'
        detail = f'Contact your {coordinator} if you have questions about this request.'
    elif state == 'approved':
        title, detail = 'Workspace paused', f'Contact your {coordinator} about restoring access.'
    else:
        title, detail = 'Awaiting platform approval', f'Your organization is registered. Check back after your {coordinator} reviews your request.'
    action = '<a href="/billing">View billing</a>' if billing else '<a href="/">Check status</a>'
    return f'''<section class="login panel"><h1>{title}</h1><p><strong>{esc(organization)}</strong></p>
<p>{detail}</p>{action}</section>'''


def pilot_welcome(session, held, domain):
    content = '<p>Try the workflow with your sample sender and contact. The pilot queues messages on hold.</p>'
    content += f'<p>Sample sender <code>welcome@{esc(domain)}</code> · Sample contact <code>reader@{esc(domain)}</code></p>'
    if held:
        content += '<p><a href="/messages">View the sample in Messages</a></p>'
    elif session.can_manage:
        content += form('/pilot-sample', session, '', '<button class="primary">Queue sample email</button>')
    content += '<p><a href="/templates/edit">Design an email</a> · <a href="/campaigns">Build a campaign</a></p>'
    return controls('Start your pilot', content)


def input_field(label, name, size, *, field_type='text'):
    return f'<label>{label}<input name="{name}" maxlength="{size}" type="{field_type}" required></label>'


def hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{esc(value)}">'


def team(rows, session, result, *, password_auth=False):
    items = []
    for row in rows:
        action = ''
        if session.can_manage and row['role'] == 'auditor':
            verb = 'Suspend' if row['active'] else 'Restore'
            action = form('/team', session, hidden('account', row['id']), operation_button(verb.lower(), verb))
        role = 'Owner' if row['role'] == 'admin' else 'Viewer'
        items.append((esc(row['name']), role, 'Active' if row['active'] else 'Suspended', action))
    results = table(('Name', 'Role', 'Status', 'Actions'), items, 'No team members.')
    content = f'<section class="panel">{results}</section>'
    if session.can_manage:
        fields = input_field('Display name', 'name', 80)
        if password_auth:
            fields += views.password_inputs(email=True)
        content += controls('Add a viewer', form('/team', session, fields, operation_button('create', 'Create viewer', 'primary')))
    if result:
        content = f'<div class="notice warning"><strong>Access code shown once</strong><code id="member-code">{esc(result)}</code></div>' + content
    return content


def consent_source_label(source):
    if source == 'demo seed':
        return 'Sample contact'
    if source.startswith('Demo signup '):
        return 'Signup form ' + source.removeprefix('Demo signup ')
    return source


def contacts(data, session, *, commercial=False):
    rows, lists, *segment_data = data
    if segment_data:
        return audience(rows, lists, *segment_data, session, commercial=commercial)
    columns = ('Email address', 'Consent', 'Source', 'Recorded')
    details = [(esc(row['recipient']), 'Suppressed' if row['suppressed'] else esc(row['status'].capitalize()),
                esc(consent_source_label(row['source'])), date(row['updated_at'])) for row in rows]
    filters = ''
    if segment_data:
        columns += ('First name', 'Tags')
        details = [entry + (esc(row['first_name'] or ''), esc(row['tags'] or '')) for entry, row in zip(details, rows)]
        filters = contact_filters(segment_data[1])
    listing = table(columns, details, 'No contacts.')
    content = f'<section class="panel">{filters}{listing}</section>'
    intake = ''
    if session.can_manage:
        fields = input_field('Email address', 'recipient', 254, field_type='email')
        fields += '<label>Consent<select name="status"><option value="granted">Granted</option><option value="withdrawn">Withdrawn</option></select></label>'
        fields += input_field('Consent source', 'source', 100)
        intake += controls('Record consent', form('/contacts', session, fields, operation_button('save', 'Save consent', 'primary')))
    list_names = {row['id']: row['name'] for row in lists}
    list_table = table(('List', 'Contacts'), [(esc(row['name']), row['total']) for row in lists],
                       'No contact lists.')
    lists_panel = f'<section class="panel stacked"><div class="panel-head"><h2>Contact lists</h2></div>{list_table}</section>'
    if session.can_manage:
        if lists:
            options = ''.join(f'<option value="{esc(ident)}">{esc(name)}</option>' for ident, name in list_names.items())
            fields = f'''<label>Import into<select name="existing_list">
<option value="">Create a new list</option>{options}</select></label>
<label>New list name<input name="name" maxlength="80"></label>'''
        else:
            fields = input_field('New list name', 'name', 80)
        fields += '<label class="wide-field">CSV contacts<textarea name="csv" rows="5" maxlength="4000" required>email,status,source</textarea></label>'
        intake += controls('Import consent records', form('/contacts', session, fields, operation_button('import', 'Import CSV into list', 'primary')))
    content += (f'<div class="tool-grid">{intake}</div>' if intake else '') + lists_panel
    if segment_data:
        segments = segment_data[0]
        rules = table(('Segment', 'Contact list', 'Recipient domain', 'Tag', 'Eligible'),
                      [(esc(row['name']), esc(list_names.get(row['list'], 'Any')),
                        esc(row['domain'] or 'Any'), esc(row['tag'] or 'Any'), row['eligible']) for row in segments], 'No saved segments.')
        content += f'<section class="panel stacked"><div class="panel-head"><h2>Segments</h2></div>{rules}</section>'
        if session.can_manage:
            selector = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])}</option>' for row in lists)
            fields = input_field('Segment name', 'name', 80)
            fields += f'<label>Base list<select name="list"><option value="">Any list</option>{selector}</select></label>'
            placeholder = 'example.com' if commercial else 'Any .test domain'
            fields += f'<label>Recipient domain<input name="domain" maxlength="253" placeholder="{placeholder}"></label>'
            fields += '<label>Required tag<input name="tag" maxlength="48" placeholder="Any tag"></label>'
            tools = controls('Save audience segment', form('/contacts', session, fields,
                                                            operation_button('segment-save', 'Save segment', 'primary')))
            fields = input_field('Contact email for tagging', 'recipient', 254, field_type='email')
            fields += input_field('Contact tag', 'tag', 48)
            buttons = operation_button('tag-add', 'Add contact tag') + operation_button('tag-remove', 'Remove contact tag')
            tools += controls('Contact tags', form('/contacts', session, fields, buttons))
            fields = input_field('Contact email for profile', 'recipient', 254, field_type='email')
            fields += '<label>Contact first name<input name="first_name" maxlength="80"></label>'
            tools += controls('Contact profile', form('/contacts', session, fields, operation_button('profile-save', 'Save contact profile')))
            content += f'<div class="tool-grid">{tools}</div>'
    return content


def empty_state(icon, title, text, action=''):
    """Friendly placeholder shown instead of an empty table."""
    return (f'<div class="empty-state"><span class="empty-icon">{views.icon(icon)}</span>'
            f'<p class="empty-title">{esc(title)}</p><p class="muted">{text}</p>{action}</div>')


def modal_form(ident, title, path, session, fields, buttons, *, note='', wide=False):
    """A create form shown in a #ident dialog."""
    body = (f'<form class="operation modal-form" method="post" action="{path}">{token(session.csrf)}'
            f'<div class="modal-body"><div class="modal-grid">{fields}</div></div>'
            f'<footer class="modal-foot"><span class="muted modal-note">{note}</span>{buttons}</footer></form>')
    return modal(ident, title, body, wide=wide)


def open_button(ident, label, tone='primary', icon='plus'):
    return f'<a class="button {tone}" href="#{ident}">{views.icon(icon)}{esc(label)}</a>'


def modal(ident, title, body, *, wide=False):
    """A dialog opened by linking to #ident. It works without scripts through the CSS :target state."""
    size = ' modal-wide' if wide else ''
    return (f'<div class="modal-sheet" id="{ident}"><a class="modal-backdrop" href="#audience" tabindex="-1" aria-hidden="true"></a>'
            f'<section class="modal-card{size}" role="dialog" aria-labelledby="{ident}-title">'
            f'<header class="modal-head"><h2 id="{ident}-title">{esc(title)}</h2>'
            f'<a class="modal-close" href="#audience" aria-label="Close {esc(title.lower())}">{views.icon("x")}</a></header>'
            f'{body}</section></div>')


def consent_check(text):
    return (f'<label class="consent-check"><input type="checkbox" name="consent" value="yes" required> '
            f'<span>{esc(text)}</span></label>')


def add_contact_dialog(session, lists=()):
    if lists:
        picks = ''.join(f'<label class="list-pick"><input type="checkbox" name="in-list-{esc(row["id"])}" value="yes">'
                        f'<span>{views.icon("check")}{esc(row["name"])}<small>{row["total"]:,}</small></span></label>' for row in lists)
        choose = (f'<fieldset class="list-picks"><legend>Add to audience lists <span class="muted">(optional, up to 5)</span></legend>'
                  f'<div class="list-pick-grid">{picks}</div></fieldset>')
    else:
        choose = ('<p class="field-hint list-none">No audience lists yet. <a href="#create-list">Create a list</a> '
                  'to group contacts for campaigns.</p>')
    body = f'''<form class="operation modal-form" method="post" action="/contacts">{token(session.csrf)}
<div class="modal-body"><div class="name-pair">
<label>First name<input name="first_name" maxlength="80" autocomplete="off"></label>
<label>Last name<input name="last_name" maxlength="80" autocomplete="off"></label></div>
<label class="email-field"><span><abbr class="required-mark" title="required">*</abbr>Email address</span>
<input type="email" name="recipient" maxlength="254" required autocomplete="off"></label>
<p class="field-hint">Already in your audience? Their name is updated, their consent is kept and they join the lists you tick.</p>
{choose}</div>
<footer class="modal-foot">{consent_check('This person agreed to receive email from us.')}
<button class="primary" name="operation" value="add">Add contact</button></footer></form>'''
    return modal('add-contact', 'Add a contact', body)


def create_list_dialog(session):
    body = (f'<form class="operation modal-form" method="post" action="/contacts">{token(session.csrf)}'
            '<div class="modal-body"><label>List name<input name="name" maxlength="80" required autocomplete="off" '
            'placeholder="e.g. Newsletter subscribers"></label>'
            '<p class="field-hint">Use lists to group contacts, for example customers, event guests or a region. '
            'Add people from <strong>Add contact</strong> or <strong>Import contacts</strong>.</p></div>'
            '<footer class="modal-foot"><a class="button quiet" href="#audience">Cancel</a>'
            '<button class="primary" name="operation" value="list-create">Create list</button></footer></form>')
    return modal('create-list', 'Create an audience list', body)


def tool_dialog(ident, title, intro, session, fields, buttons):
    body = (f'<form class="operation modal-form" method="post" action="/contacts">{token(session.csrf)}'
            f'<div class="modal-body"><p class="muted tool-intro">{intro}</p>{fields}</div>'
            f'<footer class="modal-foot"><a class="button quiet" href="#audience">Cancel</a>{buttons}</footer></form>')
    return modal(ident, title, body)


def import_dialog(session, lists):
    options = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])}</option>' for row in lists)
    placeholder = ('email,first_name,last_name&#10;emery.harris@example.com,Emery,Harris&#10;'
                   'morgan.nelson@example.com,Morgan,Nelson')
    body = f'''<form class="operation modal-form" method="post" action="/contacts">{token(session.csrf)}
<div class="modal-body import-body">
<p class="import-intro"><span>Paste your contacts from Excel or Google Sheets below. Include a header row if you have one.</span>
<a href="/contacts/template.csv" download>Download the CSV template</a></p>
<label class="paste-field"><span class="sr-only">Contacts to import</span>
<textarea name="csv" id="import-csv" rows="9" maxlength="400000" required spellcheck="false" placeholder="{placeholder}"></textarea></label>
<p class="file-pick" hidden><label class="button quiet">{views.icon("upload")}Upload a CSV file instead
<input type="file" id="import-file" accept=".csv,.tsv,.txt,text/csv,text/plain"></label>
<span class="muted" id="import-file-status" role="status"></span></p>
<p class="field-hint">Columns: email address, first name, last name. Up to 5,000 contacts at a time.</p>
<div class="name-pair"><label>Add to list<select name="existing_list"><option value="">Create a new list</option>{options}</select></label>
<label>New list name <span class="muted">(optional)</span><input name="name" maxlength="80" placeholder="Named after the import date"></label></div></div>
<footer class="modal-foot">{consent_check('These people agreed to receive email from us.')}
<button class="primary" name="operation" value="import">Import contacts</button></footer></form>'''
    return modal('import-contacts', 'Import contacts', body, wide=True)


STATUS_TONES = {'Subscribed': 'good', 'Unsubscribed': 'neutral', 'Suppressed': 'danger'}
STATUS_LABELS = {'granted': 'Subscribed', 'withdrawn': 'Unsubscribed'}


def audience(rows, lists, segments, pagination, session, *, commercial=False):
    """Simple audience page: add one person, paste or upload many, export everyone."""
    manage = session.can_manage
    filtered = bool(pagination['q'] or pagination['consent'] or pagination.get('list'))
    total = pagination['count']
    actions = ''
    if manage:
        actions = (f'<a class="button quiet" href="/contacts/export" download>{views.icon("download")}Export CSV</a>'
                   f'<a class="button quiet" href="#import-contacts">{views.icon("upload")}Import contacts</a>'
                   f'<a class="button quiet" href="#create-list">{views.icon("list")}Create audience list</a>'
                   f'<a class="button primary" href="#add-contact">{views.icon("plus")}Add contact</a>')
    stats = pagination.get('stats') or {'total': total, 'granted': 0, 'withdrawn': 0, 'suppressed': 0}
    everyone = stats['total']
    tiles = []
    for key, label, symbol, value in (('', 'All contacts', 'users', everyone), ('granted', 'Subscribed', 'check-circle', stats['granted']),
                                      ('withdrawn', 'Unsubscribed', 'ban', stats['withdrawn']),
                                      ('suppressed', 'Suppressed', 'shield', stats['suppressed'])):
        share = round(100 * value / everyone) if everyone else 0
        href = '/contacts?' + urlencode({'consent': key}) + '#audience' if key else '/contacts#audience'
        current = ' is-current' if key == pagination['consent'] and not pagination['q'] and not pagination.get('list') else ''
        tiles.append(f'<a class="aud-stat aud-stat-{key or "all"}{current}" href="{esc(href)}">'
                     f'<span class="aud-stat-head">{views.icon(symbol)}{label}</span><strong>{value:,}</strong>'
                     f'<span class="aud-stat-bar" aria-hidden="true"><i class="w-{min(10, (share + 9) // 10)}"></i></span>'
                     f'<small>{share}% of audience</small></a>')
    head = (f'<section class="aud-hero" id="audience"><div class="aud-hero-top"><div><p class="aud-eyebrow">Audience</p>'
            f'<h2>{everyone:,} {"contact" if everyone == 1 else "contacts"}</h2>'
            f'<p class="muted">{len(lists):,} {"list" if len(lists) == 1 else "lists"} · {len(segments):,} '
            f'{"segment" if len(segments) == 1 else "segments"}</p></div>'
            f'<div class="audience-actions">{actions}</div></div><nav class="aud-stats" aria-label="Contacts by status">{"".join(tiles)}</nav></section>')
    if not rows and not filtered:
        buttons = ''
        if manage:
            buttons = ('<div class="empty-actions"><a class="button primary" href="#import-contacts">Paste contacts</a>'
                       f'<a class="button quiet" href="#import-contacts">{views.icon("plus")}Add file</a>'
                       '<a class="button quiet" href="#add-contact">Add one contact</a></div>')
        listing = ('<section class="audience-empty"><div class="import-art" aria-hidden="true">'
                   '<span class="art-sheet">' + '<i></i>' * 12 + '</span>'
                   f'<span class="art-file">{views.icon("upload")}</span></div>'
                   '<h2>Paste in contacts or upload your file</h2>'
                   '<p class="muted">We match existing contacts by email address. Need help getting started? '
                   '<a href="/contacts/template.csv" download>Download the CSV template.</a></p>' + buttons + '</section>')
    else:
        details = []
        requests = pagination.get('requests') or {}
        resubscribe_dialogs = []
        for row in rows:
            name = ' '.join(part for part in (row['first_name'] or '', row['last_name'] or '') if part)
            status = 'Suppressed' if row['suppressed'] else STATUS_LABELS.get(row['status'], row['status'].capitalize())
            state_note = ''
            if status != 'Subscribed':
                request = requests.get(row['recipient'])
                if request and request['state'] == 'pending':
                    state_note = f'<small class="resub-note is-pending">{views.icon("clock")}Re-subscribe in review</small>'
                else:
                    if request and request['state'] == 'declined':
                        state_note = (f'<small class="resub-note is-declined" title="{esc(request["reason"] or "")}">'
                                      f'{views.icon("alert")}Re-subscribe declined</small>')
                    if manage:
                        ident = 'resub-' + hashlib.sha256(row['recipient'].encode()).hexdigest()[:12]
                        state_note += (f'<a class="resub-link" href="#{ident}">{views.icon("redo")}Re-subscribe'
                                       f'<span class="sr-only"> {esc(row["recipient"])}</span></a>')
                        resubscribe_dialogs.append(resubscribe_dialog(ident, session, row['recipient'], bool(row['suppressed'])))
            tags = ''.join(f'<span class="tag-chip">{esc(tag)}</span>' for tag in (row['tags'] or '').split())
            member = json.loads(row['lists']) if row['lists'] else []
            member_of = ''.join(f'<span class="list-chip">{esc(name)}</span>' for name in member)
            initials = ''.join(part[0] for part in name.split()[:2]).upper() if name else row['recipient'][0].upper()
            tone = int(hashlib.sha256(row['recipient'].encode()).hexdigest()[:2], 16) % 6
            person = (f'<span class="contact-cell"><span class="contact-avatar av-{tone}" aria-hidden="true">{esc(initials)}</span>'
                      f'<span><strong>{esc(name) if name else "No name"}</strong>'
                      f'<span class="contact-email">{esc(row["recipient"])}</span></span></span>')
            details.append((person,
                            f'<span class="status-stack">{views.badge(status, STATUS_TONES.get(status, "neutral"))}{state_note}</span>',
                            f'<span class="chip-row">{member_of}</span>' if member_of else '<span class="muted">—</span>',
                            esc(consent_source_label(row['source'])), date(row['updated_at']),
                            f'<span class="chip-row">{tags}</span>' if tags else '<span class="muted">—</span>'))
        listing = (f'<section class="panel audience-table">{contact_filters(pagination, lists)}'
                   + table(('Contact', 'Status', 'Lists', 'Source', 'Added', 'Tags'), details,
                           'No contacts match this search.') + '</section>' + ''.join(resubscribe_dialogs))
    content = head + listing
    list_names = {row['id']: row['name'] for row in lists}
    def list_card(row):
        share = round(100 * row['total'] / everyone) if everyone else 0
        return (f'<a class="list-card" href="/contacts?{esc(urlencode({"list": row["id"]}))}#audience">'
                f'<span class="list-card-top"><span class="list-card-icon">{views.icon("users")}</span>'
                f'<span class="list-card-share">{share}%</span></span><strong>{esc(row["name"])}</strong>'
                f'<span class="muted">{row["total"]:,} {"contact" if row["total"] == 1 else "contacts"}</span>'
                f'<span class="aud-stat-bar" aria-hidden="true"><i class="w-{min(10, (share + 9) // 10)}"></i></span>'
                f'<span class="list-card-go">View contacts{views.icon("chevron-right")}</span></a>')
    cards = ''.join(list_card(row) for row in lists)
    if manage:
        cards += (f'<a class="list-card list-card-new" href="#create-list"><span class="list-card-icon">{views.icon("plus")}</span>'
                  '<strong>Create audience list</strong><span class="muted">Group contacts for campaigns</span></a>')
    if not cards:
        cards = '<p class="muted">No audience lists yet.</p>'
    rules = table(('Segment', 'Contact list', 'Recipient domain', 'Tag', 'Eligible'),
                  [(esc(row['name']), esc(list_names.get(row['list'], 'Any')),
                    esc(row['domain'] or 'Any'), esc(row['tag'] or 'Any'), row['eligible']) for row in segments],
                  'No saved segments yet. A segment picks contacts by list, email domain or tag.')
    segment_action = (f'<a class="button quiet" href="#create-segment">{views.icon("plus")}Create segment</a>' if manage else '')
    content += ('<section class="audience-block" id="audience-lists"><div class="audience-section"><div><h2>Audience lists</h2>'
                f'<p class="muted">Choose a list to see its contacts, or send a campaign to it.</p></div></div>'
                f'<div class="list-cards">{cards}</div></section>'
                '<section class="audience-block"><div class="audience-section"><div><h2>Segments</h2>'
                f'<p class="muted">Saved rules that pick contacts automatically.</p></div>{segment_action}</div>'
                f'<section class="panel stacked">{rules}</section></section>')
    if manage:
        tiles = ''.join(f'<a class="tool-tile" href="#{ident}"><span class="tool-tile-icon">{views.icon(symbol)}</span>'
                        f'<span><strong>{title}</strong><small>{text}</small></span>{views.icon("chevron-right")}</a>'
                        for ident, symbol, title, text in (
                            ('create-segment', 'filter', 'Create a segment', 'Target contacts by list, email domain or tag.'),
                            ('tag-contact', 'tag', 'Tag a contact', 'Label people, for example “VIP” or “event-2026”.'),
                            ('update-consent', 'shield', 'Update consent', 'Record a subscribe or unsubscribe request.')))
        content += ('<section class="audience-block"><div class="audience-section"><div><h2>Audience tools</h2>'
                    '<p class="muted">Everyday changes to your contacts.</p></div></div>'
                    f'<div class="tool-tiles">{tiles}</div></section>')
        selector = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])}</option>' for row in lists)
        placeholder = 'example.com' if commercial else 'Any .test domain'
        fields = ('<label>Segment name<input name="name" maxlength="80" required placeholder="e.g. Gmail readers in Newsletter"></label>'
                  f'<label>Contacts from<select name="list"><option value="">All contacts</option>{selector}</select></label>'
                  '<div class="name-pair">'
                  f'<label>Email domain <span class="muted">(optional)</span><input name="domain" maxlength="253" placeholder="{placeholder}"></label>'
                  '<label>Has tag <span class="muted">(optional)</span><input name="tag" maxlength="48" placeholder="e.g. vip"></label></div>')
        content += tool_dialog('create-segment', 'Create a segment', 'Only contacts who match every rule you fill in are included.',
                               session, fields, operation_button('segment-save', 'Save segment', 'primary'))
        fields = ('<label>Contact email<input name="recipient" type="email" maxlength="254" required autocomplete="off"></label>'
                  '<label>Tag<input name="tag" maxlength="48" required placeholder="e.g. vip"></label>')
        content += tool_dialog('tag-contact', 'Tag a contact', 'Tags help you build segments. Use short words without spaces.',
                               session, fields, operation_button('tag-remove', 'Remove tag') + operation_button('tag-add', 'Add tag', 'primary'))
        fields = ('<label>Contact email<input name="recipient" type="email" maxlength="254" required autocomplete="off"></label>'
                  '<fieldset class="consent-choice"><legend>New status</legend>'
                  f'<label><input type="radio" name="status" value="granted" checked><span>{views.icon("check-circle")}<strong>Subscribed</strong>'
                  '<small>They asked to receive email</small></span></label>'
                  f'<label><input type="radio" name="status" value="withdrawn"><span>{views.icon("ban")}<strong>Unsubscribed</strong>'
                  '<small>Stop all email to them</small></span></label></fieldset>'
                  '<label>Where the request came from<input name="source" maxlength="100" required '
                  'placeholder="e.g. Email reply on 24 Dec"></label>')
        content += tool_dialog('update-consent', 'Update consent', 'Keep a record of every permission change. '
                               'Suppressed addresses (bounces, complaints, unsubscribe links) need a reviewed request: '
                               'use Re-subscribe next to the contact.',
                               session, fields, operation_button('save', 'Save consent', 'primary'))
        content += add_contact_dialog(session, lists) + import_dialog(session, lists) + create_list_dialog(session)
    return content


def resubscribe_dialog(ident, session, recipient, suppressed):
    """Ask to email someone again. Suppressed addresses go to platform review; plain unsubscribes are restored at once."""
    if suppressed:
        intro = ('This address is suppressed after an unsubscribe link, a bounce or a spam complaint. To protect your sender '
                 'reputation, our team reviews the evidence before it can receive email again. Most reviews finish within one working day.')
        button = 'Request review'
    else:
        intro = 'This contact unsubscribed manually. Record how they agreed again and they are subscribed straight away.'
        button = 'Re-subscribe'
    body = (f'<div class="modal-body"><p class="resub-who">{views.icon("user")}<strong>{esc(recipient)}</strong></p>'
            f'<p class="muted">{intro}</p>{hidden("recipient", recipient)}'
            '<label>How and when did they agree again?<textarea name="evidence" rows="3" minlength="20" maxlength="500" required '
            'placeholder="e.g. Signed up again on our website form on 24 Dec 2026 and confirmed by email."></textarea></label>'
            + consent_check('This person asked to receive our emails again. I can show proof if asked.')
            + '</div><footer class="modal-foot"><a class="button quiet" href="#audience">Cancel</a>'
            f'<button class="primary" name="operation" value="resubscribe">{views.icon("redo")}{button}</button></footer>')
    return modal(ident, 'Re-subscribe contact', f'<form class="modal-form" method="post" action="/contacts">{token(session.csrf)}{body}</form>')


def contact_filters(pagination, lists=()):
    choices = ''.join(f'<option value="{status}"{" selected" if status == pagination["consent"] else ""}>{label}</option>'
                      for status, label in (('', 'Any status'), ('granted', 'Subscribed'),
                                            ('withdrawn', 'Unsubscribed'), ('suppressed', 'Suppressed')))
    chosen = pagination.get('list', '')
    list_choices = ''.join(f'<option value="{esc(row["id"])}"{" selected" if row["id"] == chosen else ""}>'
                           f'{esc(row["name"])} ({row["total"]:,})</option>' for row in lists)
    list_filter = (f'<label>Audience list<select name="list"><option value="">All lists</option>{list_choices}</select></label>'
                   if lists else '')
    current, pages = pagination['page'], pagination['pages']
    links = []
    for label, target in (('Previous', current - 1), ('Next', current + 1)):
        if 1 <= target <= pages:
            query = urlencode({'page': target, 'q': pagination['q'], 'consent': pagination['consent'], 'list': chosen})
            links.append(f'<a class="button quiet" href="/contacts?{esc(query)}">{label}</a>')
    clear = ('<a class="button quiet" href="/contacts">Clear</a>' if pagination['q'] or pagination['consent'] or chosen else '')
    return f'''<div class="panel-toolbar"><form class="operation contact-filter" method="get" action="/contacts" role="search">
<label class="contact-search"><span class="sr-only">Search address</span>{views.icon("search")}<input name="q" type="search" maxlength="100"
placeholder="Search by email address" value="{esc(pagination['q'])}"></label>{list_filter}
<label>Status<select name="consent">{choices}</select></label><button class="quiet">{views.icon("filter")}Filter contacts</button>{clear}</form>
<div class="pagination"><span class="muted">{pagination['count']:,} contacts · Page {current} of {pages}</span>{''.join(links)}</div></div>'''


def template_preview(row):
    if isinstance(row, dict) and 'sample' in row:
        subject, plain, markup = row['sample']
        body = f'<article class="email-preview" inert>{markup}</article>' if markup else f'<pre>{esc(plain)}</pre>'
        return f'<details><summary>Preview email</summary><p>{esc(subject)}</p>{body}</details>'
    heading = f'<h3>{esc(row["heading"])}</h3>' if row['heading'] else ''
    button = f'<span class="button primary">{esc(row["button"])}</span>' if row['button'] else ''
    return f'<details><summary>Preview blocks</summary><article class="email-preview">{heading}<p>{esc(row["body"])}</p>{button}</article></details>'


# Starter designs: one catalog feeds the template gallery, its thumbnails and the visual editor.
# Every block uses editor block types and fills each required field, so a design saves once images are chosen.
def _img(alt):
    return {'type': 'image', 'image': '', 'alt': alt}


def _header(title, text):
    return {'type': 'header', 'title': title, 'text': text}


def _callout(title, text):
    return {'type': 'callout', 'title': title, 'text': text}


def _article(title, text):
    return {'type': 'article', 'title': title, 'text': text, 'url': ''}


def _footer():
    return {'type': 'footer', 'title': 'Your organization', 'text': 'Add your mailing address and contact details.'}


def _h(text):
    return {'type': 'heading', 'text': text}


def _p(text):
    return {'type': 'text', 'text': text}


def _btn(text):
    return {'type': 'button', 'text': text, 'url': ''}


DIVIDER = {'type': 'divider'}
STARTER_GROUPS = (
    ('basic', 'Basic layouts', 'Clean structures you can fill in quickly.', (
        ('minimal', 'Minimal', 'indigo', 'A quick update', 'One message, one image and one action.', [
            _h('It’s time to design your email'), _p('Introduce your message in a sentence or two. Keep it short and clear.'),
            _img('Featured image'), _btn('Add button text'), DIVIDER, _footer()]),
        ('bold', 'Bold', 'berry', 'Big news inside', 'A strong header with a full-width image.', [
            _header('It’s time to design your email', 'Lead with your biggest message.'), _img('Hero image'),
            _p('Explain what is new and why it matters to your readers.'), _btn('Add button text'), _footer()]),
        ('natural', 'Natural', 'forest', 'Fresh from our team', 'Soft and friendly, with room for a story.', [
            _img('Header image'), _h('It’s time to design your email'),
            _p('Share a short story or update with your readers.'), _btn('Add button text'), _footer()]),
        ('simple-text', 'Simple text', 'ink', 'A note from our team', 'A personal letter with no images.', [
            _h('It’s time to design your email'),
            _p('Write to your readers the way you would write to a friend. Plain, personal emails often feel the most genuine.'),
            _btn('Add button text'), _footer()]),
        ('gallery', 'Gallery', 'indigo', 'See what’s new', 'Show several pictures together.', [
            _h('A closer look'), _img('Main image'),
            {'type': 'image-pair', 'image': '', 'alt': 'First image', 'image2': '', 'alt2': 'Second image'},
            _btn('See the collection'), _footer()]),
        ('survey', 'Survey', 'forest', 'We’d love your feedback', 'Invite readers to answer a short survey.', [
            _h('We’d love your feedback'),
            _p('Please take a minute to tell us how we are doing. Your answers help us improve.'),
            _btn('Take the survey'), _footer()]),
        ('sell', 'Sell products', 'ink', 'Showcase your products', 'Feature a product with a clear call to action.', [
            _header('Showcase your products', 'Feature the star of your collection first.'), _img('Product photo'),
            _p('Describe what makes your product unique, useful or gift-worthy.'), _btn('Start shopping'), _footer()]),
        ('columns', '1:2:1 Column', 'berry', 'Inside this edition', 'An image, two columns and a closing image.', [
            _h('It’s time to design your email'), _img('Banner image'),
            {'type': 'columns', 'text': 'Use the left column for one idea.', 'text2': 'Use the right column for another.'},
            {'type': 'image-pair', 'image': '', 'alt': 'Left image', 'image2': '', 'alt2': 'Right image'},
            _btn('Add button text'), _footer()]),
    )),
    ('newsletter', 'Newsletter', 'Regular editions that keep readers informed.', (
        ('weekly', 'Weekly newsletter', 'ink', 'This week in focus', 'Lead story, two features and a sign-off.', [
            _header('This week in focus', 'The stories our readers loved most.'), _img('Lead story image'),
            _article('Lead story', 'Summarize your most important story in two sentences.'),
            _article('Also this week', 'Add a second story worth reading.'), _btn('Read the full edition'), _footer()]),
        ('editorial', 'Editorial newsletter', 'forest', 'The latest edition', 'Long-form stories with a pull quote.', [
            _header('The latest edition', 'Ideas, interviews and stories from our team.'),
            {'type': 'quote', 'text': 'Share a memorable line from this edition.'},
            {'type': 'image-text', 'image': '', 'alt': 'Story image', 'text': 'Introduce the main feature in a few sentences.'},
            _article('From the archive', 'Point readers to a favourite past story.'), _footer()]),
        ('whats-new', 'What’s new', 'indigo', 'What’s new this month', 'A highlight box and a list of updates.', [
            _header('What’s new this month', 'Everything we shipped and shared.'),
            _callout('Highlight', 'Feature the single update readers should not miss.'),
            {'type': 'list', 'text': 'First update\nSecond update\nThird update'}, _img('Update image'),
            _btn('See all updates'), _footer()]),
        ('how-to', 'Educational how-to', 'berry', 'A simple guide', 'Step-by-step tips with an illustration.', [
            _h('How to get more from your day'), _p('A short guide in three easy steps.'),
            {'type': 'numbered', 'text': 'Start with the first step\nContinue with the second\nFinish with the third'},
            {'type': 'image-text', 'image': '', 'alt': 'Guide illustration', 'text': 'Add a tip or example for readers to try.'},
            _btn('Read the full guide'), _footer()]),
    )),
    ('announce', 'Announce', 'Share news, launches and openings.', (
        ('launch', 'New product announcement', 'berry', 'Introducing our latest release', 'Reveal a launch with one bold image.', [
            _header('Introducing our latest release', 'Share what is new and who it helps.'), _img('Product image'),
            _callout('What you can do', 'Highlight the most useful improvement.'), _btn('Explore the release'), _footer()]),
        ('opening', 'Grand opening', 'indigo', 'You’re invited to our opening', 'Celebrate a new place or service.', [
            _header('Let’s celebrate', 'Join us for our grand opening.'), _img('Venue photo'),
            _p('Tell guests what to expect, from offers to special guests.'),
            _callout('When and where', 'Add the date, time and address.'), _btn('Plan your visit'), _footer()]),
        ('update', 'Company update', 'ink', 'An update from our team', 'A short note on what changed and why.', [
            _h('An update from our team'), _img('Team photo'), _p('Explain what has changed and what it means for readers.'),
            {'type': 'list', 'text': 'What changes\nWhen it happens\nWhat you need to do'}, _btn('Learn more'), _footer()]),
    )),
    ('sell', 'Sell', 'Promote products, offers and collections.', (
        ('spotlight', 'Product spotlight', 'ink', 'Meet our bestseller', 'Feature one product with supporting images.', [
            _header('Meet our bestseller', 'Loved by customers and back in stock.'), _img('Product photo'),
            _p('Describe the details that make this product special.'), _btn('Shop now'),
            {'type': 'image-pair', 'image': '', 'alt': 'Detail photo', 'image2': '', 'alt2': 'Lifestyle photo'}, _footer()]),
        ('sale', 'Seasonal sale', 'berry', 'Our seasonal sale starts now', 'Lead with the offer, then the products.', [
            _header('The seasonal sale is here', 'Limited time, while stock lasts.'),
            _callout('Save on favourites', 'Add your offer and when it ends.'),
            {'type': 'image-pair', 'image': '', 'alt': 'First product', 'image2': '', 'alt2': 'Second product'},
            _btn('Shop the sale'), _footer()]),
        ('collection', 'New collection', 'forest', 'The new collection is here', 'Introduce a range with a story.', [
            _img('Collection photo'), _h('The new collection is here'), _p('Share the idea behind this collection.'),
            {'type': 'image-text', 'image': '', 'alt': 'Featured piece', 'text': 'Feature one piece from the range.'},
            _btn('Explore the collection'), _footer()]),
    )),
    ('event', 'Event', 'Invite people and share the details.', (
        ('invitation', 'Event invitation', 'forest', 'You are invited', 'Date, place and one clear way to register.', [
            _header('You are invited', 'Introduce the event and who should attend.'), _img('Event image'),
            _callout('When and where', 'Add the date, time and location.'), _btn('Register'), _footer()]),
        ('webinar', 'Webinar', 'indigo', 'Join our live session', 'Agenda and speakers for an online event.', [
            _header('Join our live session', 'Learn from our team in a free webinar.'),
            _callout('Date and time', 'Add the date, time and time zone.'),
            {'type': 'list', 'text': 'What you will learn\nWho is speaking\nHow to join'}, _btn('Save your seat'), _footer()]),
    )),
    ('welcome', 'Welcome', 'Greet new subscribers and customers.', (
        ('welcome', 'Welcome', 'forest', 'Welcome to our list', 'Say hello and set expectations.', [
            _header('Welcome aboard', 'Thanks for joining us.'), _img('Welcome image'),
            _p('Here is what you can look forward to in your inbox.'),
            {'type': 'list', 'text': 'Helpful tips\nEarly news\nMember offers'}, _btn('Get started'), _footer()]),
        ('onboarding', 'Getting started', 'indigo', 'Get started in three steps', 'Guide new customers through set-up.', [
            _h('Get started in three steps'),
            {'type': 'numbered', 'text': 'Create your profile\nExplore the features\nInvite your team'},
            _btn('Start now'), _p('Questions? Reply to this email and we will help.'), _footer()]),
    )),
    ('feedback', 'Feedback', 'Ask for opinions and run polls.', (
        ('feedback', 'Customer feedback', 'forest', 'How was your experience?', 'A friendly request for feedback.', [
            _h('How did we do?'), _p('What worked for you, and what should we improve? We read every response.'),
            _btn('Give feedback'), _footer()]),
        ('poll', 'Reader poll', 'berry', 'What should we cover next?', 'Let readers vote on what comes next.', [
            _h('Help choose our next topic'), _p('Vote for a topic or suggest an idea for a future edition.'),
            _btn('Open the poll'), _footer()]),
    )),
)
STARTERS = {key: {'label': label, 'theme': theme, 'subject': subject, 'description': description, 'blocks': blocks}
            for _, _, _, items in STARTER_GROUPS for key, label, theme, subject, description, blocks in items}


def paper_image(ident, css=''):
    if re.fullmatch(r'[0-9a-f]{64}', ident or ''):
        return f'<img class="pp-photo {css}" src="/templates/images/{ident}" alt="" loading="lazy">'
    return f'<span class="pp-img {css}"></span>'


def starter_paper(starter, *, size='thumb'):
    """Render a starter as a static, script-free email mock using only stylesheet classes."""
    parts = []
    for block in starter['blocks']:
        kind = block['type']
        if kind == 'heading':
            parts.append(f'<p class="pp-h">{esc(block["text"])}</p>')
        elif kind == 'text':
            parts.append(f'<p class="pp-t">{esc(block["text"])}</p>')
        elif kind == 'button':
            parts.append(f'<p class="pp-btn-row"><span class="pp-btn">{esc(block["text"])}</span></p>')
        elif kind == 'divider':
            parts.append('<hr class="pp-hr">')
        elif kind in ('image', 'linked-image'):
            parts.append(paper_image(block.get('image', '')))
        elif kind == 'image-pair':
            parts.append(f'<span class="pp-pair">{paper_image(block.get("image", ""))}{paper_image(block.get("image2", ""), "alt")}</span>')
        elif kind == 'image-text':
            parts.append(f'<span class="pp-split">{paper_image(block.get("image", ""))}<span class="pp-t">{esc(block["text"])}</span></span>')
        elif kind == 'link':
            parts.append(f'<p class="pp-t"><span class="pp-more">{esc(block["text"])}</span></p>')
        elif kind.startswith('columns-'):
            cells = ''.join(f'<span class="pp-t">{esc(block.get(key, ""))}</span>'
                            for key in ['text'] + [f'text{index}' for index in range(2, 5)] if key in block)
            parts.append(f'<span class="pp-cols">{cells}</span>')
        elif kind == 'columns':
            parts.append(f'<span class="pp-cols"><span class="pp-t">{esc(block["text"])}</span><span class="pp-t">{esc(block["text2"])}</span></span>')
        elif kind in ('list', 'numbered'):
            tag = 'ol' if kind == 'numbered' else 'ul'
            items = ''.join(f'<li>{esc(line)}</li>' for line in block['text'].splitlines())
            parts.append(f'<{tag} class="pp-list">{items}</{tag}>')
        elif kind == 'quote':
            parts.append(f'<blockquote class="pp-quote">{esc(block["text"])}</blockquote>')
        elif kind in ('header', 'callout', 'article', 'footer'):
            more = '<span class="pp-more">Read more</span>' if kind == 'article' else ''
            parts.append(f'<div class="pp-{kind}"><p class="pp-title">{esc(block["title"])}</p>'
                         f'<p class="pp-t">{esc(block["text"])}</p>{more}</div>')
    return (f'<div class="paper paper-{size} theme-{starter["theme"]}" aria-hidden="true">'
            f'<div class="paper-sheet">{"".join(parts)}</div></div>')


def starter_card(key, starter, session):
    apply = (f'<a class="button primary" href="/templates/edit?start={key}">Apply</a>' if session.can_manage else '')
    return (f'<article class="tpl-card theme-{starter["theme"]}"><div class="tpl-thumb">{starter_paper(starter)}'
            f'<div class="tpl-hover">{apply}<a class="button quiet" href="#preview-{key}">{views.icon("eye")}Preview</a></div></div>'
            f'<div class="tpl-meta"><h3>{esc(starter["label"])}</h3><p>{esc(starter["description"])}</p></div></article>')


def starter_preview(key, starter, session):
    apply = (f'<a class="button primary" href="/templates/edit?start={key}">{views.icon("check")}Use this design</a>'
             if session.can_manage else '')
    body = (f'<div class="modal-body tpl-preview-body"><div class="tpl-preview-stage">'
            f'<p class="tpl-preview-subject"><span>Subject</span>{esc(starter["subject"])}</p>'
            f'{starter_paper(starter, size="full")}</div></div>'
            f'<footer class="modal-foot"><span class="muted modal-note">{esc(starter["description"])} '
            'Images are placeholders until you choose your own.</span>'
            f'<a class="button quiet" href="#tpl-all">Close</a>{apply}</footer>')
    return modal('preview-' + key, starter['label'], body, wide=True)


def templates(rows, session, integrated=False):
    def preview(row):
        content = template_preview(row)
        if integrated and session.can_manage:
            query = urlencode({'template': row['id'], 'revision': row['revision']})
            content += f'<a class="template-edit" href="/templates/edit?{esc(query)}">Edit layout</a>'
        return content

    if rows and integrated:
        latest = {}
        for row in rows:
            latest.setdefault(row['id'], row)
        saved = '<div class="tpl-grid">' + ''.join(saved_card(row, session) for row in latest.values()) + '</div>'
    elif rows:
        listing = table(('Template', 'Revision', 'Subject', 'Preview'),
                        [(f'<strong>{esc(row["name"])}</strong>', row['revision'], esc(row['subject']), preview(row))
                         for row in rows], 'No templates.')
        saved = f'<section class="panel stacked"><div class="panel-head"><h2>Saved emails</h2></div>{listing}</section>'
    else:
        saved = ('<section class="panel stacked"><div class="panel-head"><h2>Saved emails</h2></div>'
                 + empty_state('layout', 'No templates yet', 'Pick a design above or start from a blank canvas. '
                               'Saved emails appear here, ready for campaigns.') + '</section>')
    content = saved
    actions = ''
    if integrated:
        content = template_gallery(rows, saved, session)
    if session.can_manage:
        if integrated:
            actions = (open_button('plain-template', 'Plain-text email', 'quiet', 'file')
                       + f'<a class="button primary" href="/templates/edit">{views.icon("plus")}Create email</a>')
        else:
            actions = open_button('plain-template', 'Create template')
        fields = template_select(rows, 'Save to', field='id', new_option='New template') if rows else ''
        fields += input_field('Template name', 'name', 80)
        fields += input_field('Subject', 'subject', 120)
        fields += '<label>Heading block<input name="heading" maxlength="90"></label>'
        fields += '<label>Action label<input name="button" maxlength="40"></label>'
        fields += '<label class="wide-field">Plain-text body<textarea name="body" rows="5" maxlength="1200" required></textarea></label>'
        if integrated:
            fields += '<label>Message format<select name="format"><option value="plain">Plain text</option><option value="html">HTML with plain-text alternative</option></select></label>'
            fields += '<label>Action URL<input name="action_url" type="url" maxlength="500" placeholder="https://example.com/"></label>'
            fields += '<label>Personalize this revision<select name="personalize"><option value="no">Off</option><option value="yes">Use {{first_name}} and {{email}}</option></select></label>'
        content += modal_form('plain-template', 'Save a template', '/templates', session, fields,
                              operation_button('save', 'Save template', 'primary'),
                              note='For designed emails, use the visual editor.', wide=True)
        if integrated:
            content += import_html_dialog(session, rows)
    return content, actions


def import_html_dialog(session, rows):
    """Paste a coded email. It is cleaned on save; scripts, forms and unsafe links are removed."""
    target = template_select(rows, 'Save to', field='id', new_option='New template') if rows else ''
    body = (f'<div class="modal-body ih-body"><div class="ih-fields">{target}'
            '<label>Template name<input name="name" maxlength="80" required placeholder="e.g. Holiday sale"></label>'
            '<label>Subject line<input name="subject" maxlength="120" required placeholder="e.g. Our holiday sale starts today"></label></div>'
            '<label class="ih-code">HTML code<textarea name="html" rows="14" required spellcheck="false" '
            'placeholder="&lt;html&gt;…&lt;/html&gt;"></textarea></label>'
            '<ul class="ih-rules">'
            f'<li>{views.icon("check-circle")}Tables, inline styles, &lt;style&gt; blocks and https images are kept.</li>'
            f'<li>{views.icon("shield")}Scripts, forms, frames, event handlers and unsafe links are removed.</li>'
            f'<li>{views.icon("info")}Use {{{{first_name}}}} and {{{{email}}}} to personalise. '
            'The unsubscribe link is added automatically.</li></ul></div>'
            '<footer class="modal-foot"><span class="muted modal-note">Up to 100 KB. A plain-text version is created for you.</span>'
            '<a class="button quiet" href="#tpl-code">Cancel</a>'
            f'<button class="primary" type="submit">{views.icon("code")}Import HTML</button></footer>')
    return modal('import-html', 'Paste in code',
                 f'<form class="modal-form" method="post" action="/templates/import">{token(session.csrf)}{body}</form>', wide=True)


def saved_card(row, session):
    paper = row.get('paper') or {'theme': 'indigo', 'blocks': [{'type': 'text', 'text': row.get('body', '')}]}
    subject = row['sample'][0] if row.get('sample') else row['subject']  # personalised with the example contact
    query = urlencode({'template': row['id'], 'revision': row['revision']})
    edit_link = ('#import-html', 'Replace HTML', 'code') if paper.get('html') else (
        f'/templates/edit?{esc(query)}', 'Edit design', 'edit')
    edit = (f'<a class="button primary" href="{edit_link[0]}">{views.icon(edit_link[2])}{edit_link[1]}</a>'
            f'<a class="button quiet" href="/campaigns#new-email">{views.icon("megaphone")}Use in campaign</a>'
            if session.can_manage else '')
    ident = 'saved-' + re.sub(r'[^A-Za-z0-9_-]', '-', row['id'])
    hover = f'<div class="tpl-hover">{edit}<a class="button quiet" href="#{ident}">{views.icon("eye")}Preview</a></div>'
    tag = '<span class="badge info tpl-html-tag">HTML</span>' if paper.get('html') else ''
    return (f'<article class="tpl-card theme-{paper["theme"]}"><div class="tpl-thumb">{starter_paper(paper)}{hover}{tag}</div>'
            f'<div class="tpl-meta"><h3>{esc(row["name"])}</h3><p>{esc(subject)} · Revision {row["revision"]}</p></div></article>'
            + saved_preview(ident, row, subject))


def saved_preview(ident, row, subject):
    """The rendered email for a saved template. Inline styles are dropped: the page CSP blocks them and the stylesheet styles the preview."""
    if not row.get('sample'):
        return ''
    _, plain, markup = row['sample']
    if (row.get('paper') or {}).get('html'):
        content = html_frame(row['id'], row['revision'], 'Email preview: ' + row['name'])
    else:
        content = (f'<article class="email-preview" inert>{re.sub(r' style="[^"]*"', '', markup)}</article>' if markup
                   else f'<pre class="email-plain">{esc(plain)}</pre>')
    body = (f'<div class="modal-body tpl-preview-body"><div class="tpl-preview-stage"><p class="tpl-preview-subject"><span>Subject</span>'
            f'{esc(subject)}</p><div class="saved-email">{content}</div></div></div>'
            f'<footer class="modal-foot"><span class="muted modal-note">Shown with an example contact.</span>'
            f'<a class="button quiet" href="#tpl-saved">Close</a></footer>')
    return modal(ident, row['name'], body, wide=True)


def template_gallery(rows, saved, session):
    """Template home: design choices, a section menu and the starter catalog. Works without scripts via :target."""
    menu = (('tpl-all', 'All templates', 'grid'), ('tpl-basic', 'Basic layouts', 'layout'),
            ('tpl-designed', 'Fully designed', 'sparkle'), ('tpl-saved', 'Saved templates', 'file'),
            ('tpl-code', 'Code your own', 'code'))
    links = ''.join(f'<a class="tpl-nav-{ident}" href="#{ident}">{views.icon(symbol)}<span>{label}</span>'
                    + (f'<em>{len({row["id"] for row in rows})}</em>' if ident == 'tpl-saved' else '') + '</a>'
                    for ident, label, symbol in menu)
    scratch = (f'<a class="button quiet tpl-scratch" href="/templates/edit">{views.icon("plus")}Start from scratch</a>'
               if session.can_manage else '')
    choices = (('/templates/edit', 'From scratch', 'Begin with a blank canvas and build your email block by block.', 'blank'),
               ('#tpl-basic', 'Basic layout', 'Start with simple sections and shape your message quickly.', 'basic'),
               ('#tpl-designed', 'Fully designed template', 'Pick a finished design and adjust it to your brand.', 'designed'))
    hero_cards = ''.join(f'<a class="design-way way-{kind}" href="{href}"><span class="way-art" aria-hidden="true">'
                         f'<i></i><i></i><i></i></span><span class="way-copy"><strong>{title}</strong>'
                         f'<span>{text}</span></span></a>'
                         for href, title, text, kind in choices if session.can_manage or href.startswith('#'))
    hero = (f'<section class="tpl-hero" id="tpl-all"><p class="tpl-eyebrow">{views.icon("sparkle")}Email studio</p>'
            '<h2>How do you want to design your email?</h2>'
            '<p class="tpl-lede">Choose a starting point below, or reuse a <a href="#tpl-saved">saved template</a>.</p>'
            f'<div class="design-ways">{hero_cards}</div>'
            '<p class="tpl-code-link"><a href="#tpl-code">' + views.icon('code') + 'Use HTML to code my own</a></p></section>')
    basic_key, basic_title, basic_text, basic_items = STARTER_GROUPS[0]
    basic = (f'<section class="tpl-section" id="tpl-basic"><div class="tpl-section-head"><h2>{basic_title}</h2>'
             f'<p>{basic_text}</p></div><div class="tpl-grid">'
             + ''.join(starter_card(key, STARTERS[key], session) for key, *_ in basic_items) + '</div></section>')
    groups = ''.join(f'<div class="tpl-group" id="tpl-group-{group}"><div class="tpl-group-head"><h3>{title}</h3>'
                     f'<p>{text}</p><span class="badge neutral">{len(items)} designs</span></div><div class="tpl-grid">'
                     + ''.join(starter_card(key, STARTERS[key], session) for key, *_ in items) + '</div></div>'
                     for group, title, text, items in STARTER_GROUPS[1:])
    total = sum(len(items) for *_, items in STARTER_GROUPS[1:])
    designed = (f'<section class="tpl-section" id="tpl-designed"><div class="tpl-section-head"><h2>Fully designed</h2>'
                f'<p>{total} finished emails grouped by purpose. Apply one, then add your own words and pictures.</p>'
                '<nav class="tpl-chips" aria-label="Email purpose">'
                + ''.join(f'<a href="#tpl-group-{group}">{title}</a>' for group, title, *_ in STARTER_GROUPS[1:])
                + f'</nav></div>{groups}</section>')
    plain = ('<a class="code-way" href="#plain-template"><span class="code-icon">' + views.icon('file') + '</span>'
             '<strong>Plain-text email</strong><span>Write a simple text email with an optional button.</span></a>'
             if session.can_manage else '')
    plain += ('<a class="code-way" href="#import-html"><span class="code-icon">' + views.icon('code') + '</span>'
              '<strong>Paste in code</strong><span>Create an email by pasting your own coded design.</span></a>'
              if session.can_manage else '')
    soon = ''.join(f'<div class="code-way is-soon" aria-disabled="true"><span class="code-icon">{views.icon(symbol)}</span>'
                   f'<strong>{title}<span class="badge neutral">Coming soon</span></strong><span>{text}</span></div>'
                   for symbol, title, text in (
                       ('cloud-upload', 'Import zip', 'Upload a zip file with your template code and images.'),
                       ('link', 'Import from URL', 'Import the HTML of an email hosted on your website.')))
    code = ('<section class="tpl-section" id="tpl-code"><div class="tpl-section-head"><h2>Code your own</h2>'
            '<p>Bring an email you have already built.</p></div>'
            f'<div class="code-ways">{plain}{soon}</div>'
            '<p class="tpl-note">' + views.icon('info') + 'Custom HTML is checked for unsafe code when you save it. '
            'Zip and URL imports will arrive in a later release.</p></section>')
    saved_section = (f'<section class="tpl-section" id="tpl-saved"><div class="tpl-section-head"><h2>Saved templates</h2>'
                     f'<p>Emails your team has saved. Edit a layout or use it in a campaign.</p></div>{saved}</section>')
    previews = ''.join(starter_preview(key, starter, session) for key, starter in STARTERS.items())
    return (f'<div class="tpl-gallery"><aside class="tpl-nav" aria-label="Template sections"><nav>{links}</nav>{scratch}</aside>'
            f'<div class="tpl-main">{hero}{basic}{designed}{saved_section}{code}</div></div>{previews}')


def editor(design, session, library, message='', *, ai_mode='', credits=0):
    blocks = design.get('blocks', [])
    data = blocks if isinstance(blocks, str) else json.dumps(blocks)
    revision = design.get('revision')
    context = f'<span class="editor-revision">Revision {revision}</span>' if revision else ''
    checked = ' checked' if design.get('personalize') else ''
    fonts = ''.join(f'<option value="{key}" {"selected" if design.get("font","arial")==key else ""}>{key.title()}</option>'
                    for key in ('arial','georgia','verdana'))
    chosen_theme = design.get('theme', 'indigo')
    themes = ''.join(f'<option value="{name}"{" selected" if name == chosen_theme else ""}>{name.capitalize()}</option>'
                     for name in ('indigo', 'forest', 'berry', 'ink'))
    starters = ''.join(f'<p class="starter-group">{esc(title)}</p><div class="starter-grid">' + ''.join(
        f'<button type="button" class="starter-card" data-starter="{key}"><span class="layout-sample" aria-hidden="true"></span>'
        f'<strong>{esc(STARTERS[key]["label"])}</strong><span>{esc(STARTERS[key]["description"])}</span></button>'
        for key, *_ in items) + '</div>' for _, title, _, items in STARTER_GROUPS)
    starter_data = json.dumps({key: {name: value for name, value in item.items() if name != 'description'}
                               for key, item in STARTERS.items()})
    column_buttons = ''.join(f'<button type="button" class="quiet" data-add="{kind}" data-weights="{weights}">{label}</button>'
                             for kind,weights,label in (
        ('columns-3','1 1 1','Three text columns'),('columns-4','1 1 1 1','Four text columns'),
        ('columns-1-2','1 2','Columns 1:2'),('columns-2-1','2 1','Columns 2:1'),
        ('columns-1-3','1 3','Columns 1:3'),('columns-3-1','3 1','Columns 3:1')))
    ai_writer = ''
    if ai_mode:
        mode = ('The local writer generates sample copy.' if ai_mode == 'demo'
                else 'The writer sends your brief and tone to OpenAI. Keep contact and private information out of the brief.')
        ai_writer = f'''<details class="editor-drawer" id="ai-panel" data-mode="{esc(ai_mode)}"><summary>AI email writer</summary>
<p>{mode} Each draft costs one credit. <strong id="ai-credits">{credits}</strong> available.</p>
<label>Writing brief<textarea id="ai-brief" rows="3" maxlength="2000" placeholder="Tell the writer what to announce and who it is for"></textarea></label>
<label>Tone<select id="ai-tone"><option>Friendly</option><option>Professional</option><option>Concise</option></select></label>
<p><button type="button" class="quiet" id="ai-generate"{' disabled' if not credits else ''}>Generate draft</button></p>
<div id="ai-result" hidden><h3>Review generated copy</h3><p id="ai-result-subject"></p><p id="ai-result-body" class="preview-paragraph"></p>
<button type="button" class="quiet" id="ai-insert">Add draft to email</button></div><p role="status" id="ai-status"></p></details>'''
    return f'''{notice(message)}
<form id="email-editor" method="post" action="/templates/edit" data-draft="{'dirty' if message else 'clean'}">{token(session.csrf)}
{hidden('base_revision', design.get('base_revision', 0))}
{hidden('id', design.get('id', ''))}
<input type="hidden" id="editor-state" name="blocks" value="{esc(data)}">
<input type="hidden" id="editor-library" value="{esc(json.dumps(library))}">
<input type="hidden" id="editor-starters" value="{esc(starter_data)}">
<div class="editor-actions editor-toolbar" role="group" aria-label="Editor actions">
<div class="editor-title"><a class="breadcrumb" href="/templates">Templates</a><h1>Email editor</h1>{context}</div>
<div class="editor-history"><button class="quiet" type="button" id="editor-undo" disabled>{views.icon('undo')}Undo</button>
<button class="quiet" type="button" id="editor-redo" disabled>{views.icon('redo')}Redo</button></div>
<p id="editor-dirty" class="muted" role="status"></p><button type="submit" class="primary" id="editor-save" disabled>{views.icon('check')}Save design</button>
</div>
<nav class="editor-jump" aria-label="Editor sections"><a href="#editor-palette">Blocks</a><a href="#editor-design">Design</a><a href="#editor-live-preview">Preview</a></nav>
<div class="editor-columns">
<aside class="panel editor-panel editor-palette" id="editor-palette" aria-labelledby="palette-title" tabindex="-1">
<div class="panel-head"><h2 id="palette-title">Add to your email</h2></div>
<div class="editor-tabs" role="tablist" aria-label="Email content">
<button id="blocks-tab" type="button" role="tab" aria-controls="blocks-panel" aria-selected="true">Blocks</button>
<button id="layouts-tab" type="button" role="tab" aria-controls="layouts-panel" aria-selected="false" tabindex="-1">Layouts</button>
<button id="tools-tab" type="button" role="tab" aria-controls="tools-panel" aria-selected="false" tabindex="-1">Tools</button></div>
<div id="blocks-panel" role="tabpanel" aria-labelledby="blocks-tab">
<div class="block-palette" role="group" aria-label="Add content blocks">
<div class="palette-group"><div>
<button type="button" class="quiet" data-add="heading">Heading</button>
<button type="button" class="quiet" data-add="text">Text</button>
<button type="button" class="quiet" data-add="image">Image</button>
<button type="button" class="quiet" data-add="button">Button</button>
<button type="button" class="quiet" data-add="image-pair">Two images</button>
<button type="button" class="quiet" data-add="image-text">Image + text</button>
<button type="button" class="quiet" data-add="list">Bulleted list</button>
<button type="button" class="quiet" data-add="divider">Divider</button></div></div>
<details class="palette-more" id="more-blocks"><summary>More blocks</summary>
<div class="palette-group"><h3>Layouts and links</h3><div>
<button type="button" class="quiet" data-add="linked-image">Clickable image</button>
<button type="button" class="quiet" data-add="columns">Two text columns</button>{column_buttons}</div></div>
<div class="palette-group"><h3>Text and spacing</h3><div>
<button type="button" class="quiet" data-add="numbered">Numbered list</button>
<button type="button" class="quiet" data-add="quote">Quote</button>
<button type="button" class="quiet" data-add="spacer">Spacer</button>
<button type="button" class="quiet" data-add="link">Text link</button></div></div>
<div class="palette-group"><h3>Ready-made sections</h3><div>
<button type="button" class="quiet" data-add="header">Brand header</button>
<button type="button" class="quiet" data-add="callout">Callout</button>
<button type="button" class="quiet" data-add="article">Article</button>
<button type="button" class="quiet" data-add="social">Social links</button>
<button type="button" class="quiet" data-add="footer">Contact footer</button></div></div></details></div>
<details id="library-panel" class="editor-drawer"><summary>Saved blocks <span id="library-count" class="badge neutral">{len(library)}</span></summary>
<div id="saved-blocks" class="saved-blocks"></div></details>
</div>
<div id="layouts-panel" class="editor-palette-tools" role="tabpanel" aria-labelledby="layouts-tab" hidden>
{starters}</div>
<div id="tools-panel" class="editor-palette-tools" role="tabpanel" aria-labelledby="tools-tab" hidden>
{ai_writer}
<details class="editor-drawer" id="feed-panel"><summary>Import stories from RSS or Atom</summary>
<label>Feed file<input id="feed-file" type="file" accept=".xml,.rss,.atom,application/xml,text/xml"></label>
<p class="muted">Choose an exported feed, then select stories to add as article blocks.</p>
<div id="feed-results"></div><p id="feed-status" role="status"></p></details>
</div>
</aside>
<section class="panel editor-panel editor-design" id="editor-design" aria-labelledby="design-title" tabindex="-1">
<div class="panel-head"><h2 id="design-title">Email settings</h2></div>
<div class="editor-settings"><div class="form-grid">
<label>Template name<input name="name" maxlength="80" required value="{esc(design.get('name', ''))}"></label>
<label>Subject<input name="subject" maxlength="120" required value="{esc(design.get('subject', ''))}"></label></div>
<details class="editor-advanced"><summary>Settings</summary><div class="form-grid">
<label>Font<select name="font">{fonts}</select></label><label>Accent color<select name="theme">{themes}</select></label>
<label class="check-field"><input type="checkbox" name="personalize" value="yes"{checked}>
Use merge fields</label></div><p class="muted">Available fields <code>{{{{first_name}}}}</code> and <code>{{{{email}}}}</code></p></details></div>
<div class="design-content-bar"><button type="button" class="quiet" id="design-add">Add block</button></div>
<p id="editor-status" class="editor-feedback" role="status" aria-live="polite"></p>
</section>
<section class="panel editor-panel editor-live-preview" id="editor-live-preview" aria-labelledby="preview-title" tabindex="-1"><div class="panel-head"><h2 id="preview-title">Email canvas</h2>
<button type="button" class="quiet" id="canvas-mode" aria-pressed="false">Preview email</button><div class="preview-modes" role="group" aria-label="Preview width"><button class="quiet" type="button" data-width="desktop" aria-pressed="true">Desktop</button>
<button class="quiet" type="button" data-width="mobile" aria-pressed="false">Mobile</button></div></div>
<div class="preview-bed"><article id="editor-preview" class="editor-preview"><div class="inbox-header"><span class="inbox-avatar">{views.icon('mail')}</span>
<div class="inbox-lines"><span class="inbox-label">Subject</span><p id="preview-subject"></p></div></div><div id="editor-blocks" class="editor-blocks"></div><div id="editor-drop-end" class="editor-drop-end">
<div id="editor-empty"><strong>Start your email</strong><p>Drop a block here or start with a layout.</p>
<button type="button" class="quiet" id="choose-layout">Choose a layout</button></div>
<span id="editor-drop-label" hidden>Drop here to add at the end</span></div><div id="preview-blocks" hidden></div></article></div></section>
</div>
<noscript><p>The visual editor requires JavaScript. <a href="/templates">Use the template form</a> to save a revision.</p></noscript></form>
<dialog id="editor-dialog" class="panel editor-dialog" aria-labelledby="editor-dialog-title">
<form method="dialog" id="editor-dialog-form"><h2 id="editor-dialog-title"></h2><p id="editor-dialog-copy" class="muted"></p>
<label id="editor-dialog-name" hidden>Block name<input name="library_name" maxlength="80"></label>
<p id="editor-dialog-error" role="status" class="muted"></p><div class="dialog-actions">
<button class="quiet" type="button" id="editor-dialog-cancel">Cancel</button><button class="primary" type="submit" id="editor-dialog-confirm">Continue</button>
</div></form></dialog>
<dialog id="image-picker" class="panel editor-dialog" aria-labelledby="image-picker-title">
<h2 id="image-picker-title">Workspace images</h2><label>Find an image<input id="image-search" type="search"></label>
<div id="image-choices" class="image-choices"></div><p id="image-picker-status" role="status"></p>
<form method="dialog"><button class="quiet">Close images</button></form></dialog>'''


def phone_channels(records, session, message=''):
    consent, messages = records
    names = {'sms': 'SMS', 'whatsapp': 'WhatsApp'}
    states = {(row['channel'], row['phone']): row['status'] for row in consent}
    consent_table = table(('Channel', 'Number', 'Consent', 'Source'),
        [(names[row['channel']], esc(row['phone']), esc(row['status']), esc(row['source'])) for row in consent], 'No phone consent recorded.')
    rows = []
    for row in messages:
        state = row['state'].capitalize()
        if row['state'] == 'held' and states.get((row['channel'], row['phone'])) != 'granted':
            state += ' · consent withdrawn'
        actions = ''
        if session.can_manage and row['state'] != 'cancelled':
            target = {key: row[key] for key in ('channel', 'phone', 'id')}
            fields = ''.join(hidden(key, value) for key, value in target.items())
            actions = form('/channels', session, fields, operation_button('cancel', 'Cancel'))
            if row['state'] == 'draft':
                actions = form('/channels', session, fields, operation_button('queue-draft', 'Queue held message')) + actions
        rows.append((names[row['channel']], esc(row['name']), esc(row['phone']), esc(row['body']), esc(state), actions))
    message_table = table(('Channel', 'Message', 'Number', 'Body', 'Status', 'Actions'), rows, 'No channel messages drafted.')
    tools = ''
    if session.can_manage:
        target = ('<label>Channel<select name="channel"><option value="sms">SMS</option>'
                  '<option value="whatsapp">WhatsApp</option></select></label>'
                  '<label>Fictional number<input name="phone" type="tel" required placeholder="+12025550100"></label>')
        consent_fields = target + ('<label>Consent<select name="status"><option value="granted">Granted</option>'
                                   '<option value="withdrawn">Withdrawn</option></select></label>')
        consent_fields += input_field('Consent source', 'source', 100)
        draft = target + hidden('id', new_id('message')) + input_field('Message name', 'name', 80)
        draft += '<label class="wide-field">Message<textarea name="body" maxlength="1000" required rows="3"></textarea></label>'
        tools = controls('Channel consent', form('/channels', session, consent_fields, operation_button('consent', 'Record consent')))
        buttons = operation_button('save-draft', 'Save draft', 'primary') + operation_button('hold', 'Queue held message')
        tools += controls('Compose a message', form('/channels', session, draft, buttons))
    return ('<div class="page-title"><h1>SMS &amp; WhatsApp</h1></div>' + notice(message)
            + '<p class="muted">Rehearse both channels using fictional numbers. Record consent separately for each channel. Delivery is held.</p>'
            + tools + controls('Channel messages', message_table) + controls('Consent records', consent_table))


def template_select(revisions, label='Template', selected=None, *, field='template', new_option=None):
    names = {}
    for row in revisions:
        names.setdefault(row['id'], f'{row["name"]} · v{row["revision"]}')
    options = f'<option value="">{esc(new_option)}</option>' if new_option else ''
    options += ''.join(f'<option value="{esc(value)}"{" selected" if value == selected else ""}>{esc(name)}</option>'
                       for value, name in names.items())
    return f'<label>{esc(label)}<select name="{esc(field)}">{options}</select></label>'


@lru_cache(maxsize=1)
def campaign_zones():
    return sorted(zone for zone in available_timezones()
                  if '/' in zone and not zone.startswith(('right/', 'posix/')))


# A held campaign older than this is shown to the customer as delayed.
DELAYED_SECONDS = 15 * 60


def campaign_log(context, campaign):
    events = context.get('logs', {}).get(campaign, ())
    counts = context.get('delivery', {}).get(campaign, ())
    explanations = {
        'held': 'Waiting for the delivery service. These go out automatically; please don’t resend.',
        'accepted': 'Accepted by the mail provider. Delivery is unconfirmed.',
        'unknown': 'Delivery is unconfirmed. Check with support before retrying.',
        'failed': 'No additional failure details were recorded.',
    }
    summary = []
    for item in counts:
        status = item['outcome']
        detail = item['diagnostic'] or explanations.get(status, '')
        summary.append(f'<li><strong>{esc(status.capitalize())} ({item["total"]})</strong> '
                       f'&middot; {item["attempts"]} dispatch attempts. {esc(detail)}</li>')
    entries = ''.join(f'<li>{date(stamp)} <strong>{esc(action)}</strong> {esc(reason or "")}</li>'
                      for stamp, action, reason in events)
    content = '<h3>Current delivery status</h3><ul>' + ''.join(summary) + '</ul>' if summary else ''
    if entries:
        content += f'<h3>Recent activity</h3><ol>{entries}</ol>'
    if not content:
        content = '<p>No send attempts recorded.</p>'
    return (f'<details class="campaign-log cd-pop"><summary class="button quiet">{views.icon("history")}Campaign log</summary>'
            f'<div class="cd-panel cd-panel-wide"><p class="cd-panel-title">Campaign log</p>{content}</div></details>')


def campaign_more(row, session):
    """Rename changes only the internal campaign name."""
    fields = hidden('id', row['id'])
    rename = form('/campaigns', session, fields + f'<label>Campaign name<input name="name" maxlength="80" required '
                  f'value="{esc(row["name"])}"></label>', operation_button('rename', 'Save name', 'primary'))
    return (f'<details class="cd-pop cd-more"><summary class="button quiet">{views.icon("pencil-ruler")}Rename'
            f'<span class="sr-only"> {esc(row["name"])}</span></summary><div class="cd-panel">'
            f'<p class="cd-panel-title">Rename campaign</p>{rename}</div></details>')


def audience_picker(prefix, lists, segments):
    """One address, a contact list or a segment. Panels switch with CSS :has(); the server reads only the chosen one."""
    modes = [('person', 'Email address', 'user')]
    if lists:
        modes.append(('list', 'Contact list', 'list'))
    if segments:
        modes.append(('segment', 'Segment', 'tag'))
    tabs = ''.join(f'<label class="ap-mode"><input type="radio" name="audience_mode" value="{key}"{" checked" if not index else ""}>'
                   f'{views.icon(symbol)}<span>{label}</span></label>' for index, (key, label, symbol) in enumerate(modes))
    panels = (f'<label class="ap-panel ap-person">Recipient email<input name="recipient" type="email" maxlength="254" '
              f'placeholder="name@example.com" autocomplete="off" id="{prefix}-recipient"></label>')
    if lists:
        options = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])}</option>' for row in lists)
        panels += f'<label class="ap-panel ap-list">Contact list<select name="list"><option value="">Choose a list</option>{options}</select></label>'
    if segments:
        options = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])} · {row["eligible"]} eligible</option>' for row in segments)
        panels += f'<label class="ap-panel ap-segment">Segment<select name="segment"><option value="">Choose a segment</option>{options}</select></label>'
    return f'<div class="ap"><div class="ap-modes" role="radiogroup" aria-label="Send to">{tabs}</div>{panels}</div>'


TRACKING_LABELS = (('all', 'Track opens and clicks'), ('clicks', 'Track clicks only'), ('off', 'Do not track'))


def tracking_select(selected='all'):
    options = ''.join(f'<option value="{key}"{" selected" if key == selected else ""}>{label}</option>'
                      for key, label in TRACKING_LABELS)
    return f'<label>Tracking<select name="tracking">{options}</select></label>'


def option_choice(option):
    if not option:
        return 'all'
    if option['opens'] and option['clicks']:
        return 'all'
    return 'clicks' if option['clicks'] else 'off'


def percent(part, whole):
    return f'{round(100 * part / whole)}%' if whole else '—'


def engagement_line(row, context):
    """Compact opened and clicked rates under the campaign status."""
    stats = context.get('stats', {}).get(row['id'])
    if not stats or not (stats['tracked'] or stats['clicks']):
        return ''
    whole = stats['tracked'] or row['total']
    option = context.get('options', {}).get(row['id'])
    parts = []
    if not option or option['opens']:
        parts.append(f'{views.icon("eye")}{percent(stats["opens"], whole)} opened')
    parts.append(f'{views.icon("link")}{percent(stats["clicks"], whole)} clicked')
    return '<small class="cx-eng">' + '<span>' + '</span><span>'.join(parts) + '</span></small>'


def engagement_panel(row, context):
    """Opens, clicks and the most clicked links for the View dialog."""
    option = context.get('options', {}).get(row['id'])
    choice = option_choice(option)
    stats = context.get('stats', {}).get(row['id']) or {'opens': 0, 'clicks': 0, 'tracked': 0, 'total_clicks': 0, 'links': []}
    whole = stats['tracked'] or row['total']
    label = dict(TRACKING_LABELS)[choice]
    if choice == 'off':
        return (f'<section class="cx-panel"><h3>{views.icon("chart")}Engagement</h3>'
                '<p class="muted">Tracking is off for this campaign, so opens and clicks are not recorded.</p></section>')
    tiles = [('Recipients', f'{whole:,}', ''), ('Clicked', percent(stats['clicks'], whole), f'{stats["clicks"]:,} people')]
    if choice == 'all':
        tiles.insert(1, ('Opened', percent(stats['opens'], whole), f'{stats["opens"]:,} people'))
    cards = ''.join(f'<div class="cx-tile"><span>{name}</span><strong>{value}</strong><small>{note}</small></div>'
                    for name, value, note in tiles)
    links = ''.join(f'<li><span class="cx-url">{esc(link["url"])}</span><span class="badge neutral">{link["people"]:,}</span></li>'
                    for link in stats['links'])
    links = (f'<h4>Most clicked links</h4><ol class="cx-links">{links}</ol>' if links else
             '<p class="muted cx-empty">No clicks recorded yet.</p>')
    note = ('Opens are estimated: some mail apps load images automatically and others block them.' if choice == 'all'
            else 'Only link clicks are recorded.')
    return (f'<section class="cx-panel"><h3>{views.icon("chart")}Engagement <span class="badge neutral">{label}</span></h3>'
            f'<div class="cx-tiles">{cards}</div>{links}<p class="cx-note">{note}</p></section>')


def html_frame(template, revision, title):
    query = urlencode({'template': template, 'revision': revision})
    return (f'<iframe class="html-frame" src="/templates/html-preview?{esc(query)}" sandbox title="{esc(title)}" '
            'loading="lazy" referrerpolicy="no-referrer"></iframe>')


def campaign_actions(row, session, context, lists, revisions, *, editable, audience, status):
    """Right-hand row toolbar: Edit, View, Send again, Duplicate and Delete. Returns (toolbar, dialogs)."""
    ident = re.sub(r'[^A-Za-z0-9_-]', '-', row['id'])
    name = esc(row['name'])
    fields = hidden('id', row['id'])
    dialogs = []

    def tool(href, symbol, label, css=''):
        return (f'<a class="cq-btn{css}" href="#{href}" data-tip="{label}">{views.icon(symbol)}'
                f'<span class="sr-only">{label} {name}</span></a>')

    paper = context.get('revision_papers', {}).get((row['template'], row['revision']))
    if paper and paper.get('html'):
        email = html_frame(row['template'], row['revision'], 'Email preview: ' + row['name'])
    elif paper:
        email = f'<div class="cv-paper theme-{paper["theme"]}">{starter_paper(paper, size="full")}</div>'
    else:
        email = '<p class="muted">A preview is not available for this email.</p>'
    meta = ''.join(f'<div><dt>{label}</dt><dd>{value}</dd></div>' for label, value in (
        ('From', esc(row['sender'])), ('To', audience or '—'), ('Subject', esc(row['subject'])),
        ('Status', views.badge(status.capitalize(), CAMPAIGN_TONES.get(status, 'neutral')))))
    insight = engagement_panel(row, context) if row['state'] == 'queued' else ''
    dialogs.append(modal(f'view-{ident}', row['name'], f'<div class="modal-body cv-body"><dl class="cv-meta">{meta}</dl>{insight}{email}</div>'
                         f'<footer class="modal-foot"><span class="muted modal-note">{esc(row["template_name"])} · v{row["revision"]}</span>'
                         f'<a class="button quiet" href="#campaigns">Close</a></footer>', wide=True))
    bar = tool(f'view-{ident}', 'eye', 'View email')
    if not session.can_manage:
        return f'<div class="cq" role="group" aria-label="Actions for {name}">{bar}</div>', dialogs

    if editable:
        body = (f'<label>Campaign name<input name="name" maxlength="80" value="{name}" required></label>'
                f'<label>From<input name="sender" type="email" maxlength="254" list="sender-options" autocomplete="off" '
                f'value="{esc(row["sender"])}" required></label>' + template_select(revisions, 'Email', row['template']))
        option = context.get('options', {}).get(row['id']) or {}
        body += (f'<label>Subject line<input name="subject" maxlength="120" value="{esc(option.get("subject") or "")}" '
                 'placeholder="Leave empty to use the email’s own subject"></label>' + tracking_select(option_choice(option or None)))
        edit = (f'<form class="modal-form" method="post" action="/campaigns">{token(session.csrf)}{fields}'
                f'<div class="modal-body">{body}</div><footer class="modal-foot"><a class="button quiet" href="#campaigns">Cancel</a>'
                f'{operation_button("revise", "Save changes", "primary")}</footer></form>')
    else:
        reason = ('Pause the schedule to change it, or edit a copy.' if row['state'] == 'scheduled'
                  else 'This campaign has already been sent or cancelled, so it can no longer change. Edit a copy instead.')
        edit = (f'<form class="modal-form" method="post" action="/campaigns">{token(session.csrf)}{fields}'
                f'<div class="modal-body"><p class="cq-note">{views.icon("info")}<span>{reason}</span></p></div>'
                f'<footer class="modal-foot"><a class="button quiet" href="#campaigns">Cancel</a>'
                f'{operation_button("duplicate", "Edit a copy", "primary")}</footer></form>')
    dialogs.append(modal(f'edit-{ident}', 'Edit ' + row['name'], edit))

    resend = (f'<form class="modal-form" method="post" action="/campaigns">{token(session.csrf)}{fields}'
              f'<div class="modal-body"><p class="muted">Send <strong>{esc(row["subject"])}</strong> to a new audience. '
              'It goes out as a new campaign, and consent and suppression checks run again.</p>'
              f'{audience_picker("resend-" + ident, lists, context.get("segments", []))}</div>'
              f'<footer class="modal-foot"><a class="button quiet" href="#campaigns">Cancel</a>'
              f'<button class="primary" name="operation" value="resend">{views.icon("send")}Send now</button></footer></form>')
    dialogs.append(modal(f'resend-{ident}', 'Send again', resend))

    duplicate = form('/campaigns', session, fields, f'<button class="cq-btn" name="operation" value="duplicate" data-tip="Duplicate">'
                     f'{views.icon("copy")}<span class="sr-only">Duplicate {name}</span></button>')
    consequence = ('It is cancelled and will not be sent. ' if row['state'] in ('draft', 'paused', 'scheduled') else '')
    delete = (f'<details class="cq-del"><summary class="cq-btn cq-danger" data-tip="Delete">{views.icon("trash")}'
              f'<span class="sr-only">Delete {name}</span></summary><div class="cq-confirm" role="group" aria-label="Confirm delete">'
              f'<p><strong>Delete this campaign?</strong>{consequence}It leaves your campaign list; delivery records are kept.</p>'
              + form('/campaigns', session, fields, '<button class="primary danger" name="operation" value="delete">Delete campaign</button>')
              + '</div></details>')
    bar = (tool(f'edit-{ident}', 'edit', 'Edit') + bar + tool(f'resend-{ident}', 'send', 'Send again')
           + duplicate + '<span class="cq-sep" aria-hidden="true"></span>' + delete)
    return f'<div class="cq" role="group" aria-label="Actions for {name}">{bar}</div>', dialogs


def campaigns(data, session, integrated=False, *, commercial=False):
    rows, revisions, lists, *schedule_data = data
    schedules = schedule_data[0] if schedule_data else {}
    context = schedule_data[1] if len(schedule_data) > 1 else {}
    reviews = context.get('reviews', {})
    list_names = {row['id']: row['name'] for row in lists}
    items = []
    dialogs = []
    for row in rows:
        action = ''
        review = reviews.get(row['id'])
        zone_key = ''
        if commercial:
            scope = [session.account, row['tenant'], row['id']]
            zone_key = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
        approved = review['state'] == 'approved' if review else not context.get('required')
        review_labels = {'approved': 'Approved', 'pending': 'In review', 'changes': 'Rejected'}
        review_label = review_labels[review['state']] if review else 'Approval needed' if not approved else ''
        if review and review['state'] == 'changes' and not review['reason']:
            review_label = 'Approval needed'
        if commercial:
            approved = not (review and review['state'] == 'changes' and review['reason'])
            review_label = '' if approved else 'Rejected'
        # Actions are grouped by intent: send (main), routine tools, draft changes and the destructive cancel.
        main, tools, draft, danger = [], [], [], ''
        if session.can_manage and row['state'] in ('draft', 'scheduled', 'paused'):
            fields = hidden('id', row['id'])
            if approved and commercial:
                if row['state'] in ('draft', 'paused'):
                    send_fields = fields + (hidden('from_paused', '1') if row['state'] == 'paused' else '')
                    main.append(form('/campaigns', session, send_fields, operation_button('hold', 'Send now', 'primary')))
                timing = fields + input_field('Date and time', 'scheduled_at', 16, field_type='datetime-local')
                timing += (f'<label>Time zone<select name="time_zone" data-zone-key="{zone_key}" required>'
                           '<option value="UTC">UTC</option></select></label>')
                schedule = form('/campaigns', session, timing, operation_button('schedule', 'Schedule', 'primary'))
                later = 'Reschedule' if row['state'] == 'scheduled' else 'Send later'
                main.append(f'<details class="cd-pop"><summary class="button quiet">{views.icon("calendar")}{later}</summary>'
                            f'<div class="cd-panel"><p class="cd-panel-title">Schedule delivery</p>{schedule}</div></details>')
            elif approved:
                if row['state'] != 'paused' and not (row['state'] == 'scheduled' and row['id'] in schedules):
                    label = 'Queue held campaign' if integrated else 'Simulate campaign'
                    queue_fields = fields + input_field('API key', 'key', 128, field_type='password')
                    main.append(form('/campaigns', session, queue_fields,
                                     operation_button('hold' if integrated else 'simulate', label, 'primary')))
                schedule_fields = fields + input_field('Schedule in UTC', 'scheduled_at', 16, field_type='datetime-local')
                if integrated:
                    schedule_fields += input_field('Scheduling API key', 'key', 128, field_type='password')
                main.append(form('/campaigns', session, schedule_fields, operation_button('schedule', 'Set schedule')))
            if row['state'] == 'scheduled':
                tools.append(form('/campaigns', session, fields, operation_button('pause', 'Pause schedule')))
            danger = form('/campaigns', session, fields, operation_button('cancel', 'Cancel campaign', 'danger-text'))
            if integrated and row['state'] in ('draft', 'paused'):
                if not commercial and (not review or (review['state'] == 'changes' and not review['reason'])
                                       or (approved and review['reviewed_by'] is None)):
                    draft.append(form('/campaigns', session, fields, operation_button('request-review', 'Request approval')))
                revision = fields + f'''<label>Revised campaign name<input name="name" maxlength="80"
value="{esc(row['name'])}" required></label><label>Revised sender<input name="sender" type="email" maxlength="254"
list="sender-options" autocomplete="off" value="{esc(row['sender'])}" required></label>'''
                revision += template_select(revisions, 'Revised template', row['template'])
                editor = form('/campaigns', session, revision, operation_button('revise', 'Save revised draft', 'primary'))
                if not commercial:
                    draft.append(f'<details class="manage-disclosure"><summary>Revise draft'
                                 f'<span>Change the name, sender or template</span></summary>{editor}</details>')
        label = context.get('audiences', {}).get(row['id'], list_names.get(row['list']))
        audience = f'{esc(label)} · {row["total"]} contacts' if label else esc(row['recipient'])
        scheduled = date(row['scheduled_at']) if row['scheduled_at'] else ''
        if commercial and scheduled:
            scheduled = f'<div class="campaign-time" data-zone-key="{zone_key}">{scheduled}</div>'
        if row['state'] == 'paused' and schedules.get(row['id']):
            reason = schedules[row['id']]
            if commercial and reason == 'Sender domain not verified':
                domain = row['sender'].rsplit('@', 1)[-1]
                reason = f'{domain} is unverified. Use Edit to change the sender or verify the domain in Sending.'
            elif commercial and reason == 'Recipient consent missing':
                reason = 'Recipient consent missing. Check the audience in Contacts and record permission before sending.'
            scheduled += f'<small>{esc(reason)}</small>'
        elif integrated and row['state'] == 'scheduled':
            label = 'Automatic queueing armed' if row['id'] in schedules else 'Manual schedule'
            scheduled += f'<small>{label}</small>'
        if commercial:
            tools += draft
            tools.append(campaign_log(context, row['id']))
            if session.can_manage:
                tools.append(campaign_more(row, session))
            groups = ''.join(f'<div class="{css}">{"".join(items)}</div>' for css, items in
                             (('cd-main', main), ('cd-tools', tools), ('cd-danger', [danger])) if any(items))
            action = (f'<div class="campaign-delivery" role="group" '
                      f'aria-label="Actions for {esc(row["name"])}">{groups}</div>')
        elif main or tools or draft or danger:
            ident = 'campaign-' + re.sub(r'[^A-Za-z0-9_-]', '-', row['id'])
            when = date(row['scheduled_at']) if row['scheduled_at'] else 'Not scheduled'
            summary = (f'<dl class="manage-summary"><div><dt>Status</dt><dd>{views.badge(row["state"].capitalize(), CAMPAIGN_TONES.get(row["state"], "neutral"))}</dd></div>'
                       f'<div><dt>Audience</dt><dd>{audience}</dd></div><div><dt>Subject</dt><dd>{esc(row["subject"])}</dd></div>'
                       f'<div><dt>Schedule</dt><dd>{when}</dd></div></dl>')
            body = summary
            if main or tools:
                body += f'<section class="manage-section"><h3>Send</h3><div class="manage-stack">{"".join(main + tools)}</div></section>'
            if draft:
                body += f'<section class="manage-section"><h3>Draft</h3><div class="manage-stack">{"".join(draft)}</div></section>'
            if session.can_manage:
                more = hidden('id', row['id'])
                body += ('<section class="manage-section"><h3>Manage</h3><div class="manage-stack">'
                         + form('/campaigns', session, more + f'<label>Campaign name<input name="name" maxlength="80" required '
                                f'value="{esc(row["name"])}"></label>', operation_button('rename', 'Save name'))
                         + form('/campaigns', session, more, operation_button('duplicate', 'Duplicate campaign'))
                         + '</div></section>')
            if danger:
                body += ('<section class="manage-danger"><div><h3>Cancel campaign</h3>'
                         f'<p>The campaign stops and will not be sent. This cannot be undone.</p></div>{danger}</section>')
            dialogs.append(modal(ident, 'Manage ' + row['name'], f'<div class="modal-body manage-body">{body}</div>', wide=True))
            action = (f'<a class="button quiet" href="#{ident}">Manage<span class="sr-only"> {esc(row["name"])}</span></a>')
        else:
            action = ''
        review_details = f'<small>{esc(review_label)}</small>' if review_label else ''
        if review and review['reason'] and (not commercial or not approved):
            review_details += f'<small>{esc(review["reason"])}</small>'
        status = row['state']
        if commercial:
            status = campaign_status(row['state'], context.get('delivery', {}).get(row['id'], ()))
            failures = sum(item['total'] for item in context.get('delivery', {}).get(row['id'], ())
                           if item['outcome'] == 'failed')
            events = context.get('logs', {}).get(row['id'], ())
            waiting = sum(item['total'] for item in context.get('delivery', {}).get(row['id'], ()) if item['outcome'] == 'held')
            if waiting and status in ('queued', 'sending') and time.time() - row['recorded_at'] > DELAYED_SECONDS:
                review_details += (f'<small class="campaign-delayed">Delivery delayed · {waiting:,} waiting. '
                                   'Please don’t resend; it goes out automatically.</small>')
            if failures and status != 'failed':
                review_details += f'<small>{failures} failed</small>'
            elif events and events[0][1].endswith(' failed'):
                review_details += f'<small>{esc(events[0][1])}</small>'
        if commercial and row['state'] == 'queued':
            review_details += engagement_line(row, context)
        cells = (f'<strong>{esc(row["name"])}</strong>', audience, esc(row['subject']),
                 f'{esc(row["template_name"])} · v{row["revision"]}',
                 views.badge(status.capitalize(), CAMPAIGN_TONES.get(status, 'neutral')) + review_details, scheduled)
        if commercial:
            quick, extra = campaign_actions(row, session, context, lists, revisions, audience=audience, status=status,
                                            editable=integrated and row['state'] in ('draft', 'paused'))
            dialogs += extra
            cells += (quick,)
        items.append((*cells, action))
    can_create = session.can_manage and revisions
    if items:
        columns = ('Campaign', 'Audience', 'Subject', 'Revision', 'State', 'Schedule', 'Actions')
        listing = table(columns, items, 'No campaigns.', inline_actions=commercial)
        content = f'<section class="panel">{listing}</section>' + ''.join(dialogs)
    elif revisions:
        action = (open_button('new-email' if context.get('papers') is not None else 'create-campaign', 'Create campaign')
                  if can_create else '')
        content = empty_state('megaphone', 'Create your first campaign',
                              'Choose a saved email and an audience, then review and schedule it. No campaigns yet.', action)
    else:
        action = (f'<a class="button primary" href="/templates/edit">{views.icon("layout")}Design an email</a>'
                  if session.can_manage else '')
        content = empty_state('megaphone', 'Design an email first',
                              'Create a <a href="/templates">template</a> to start a campaign.', action)
    actions = ''
    papers = context.get('papers')
    if session.can_manage and papers is not None:
        content += create_chooser(bool(revisions))
        if can_create:
            content += campaign_builder(session, papers, lists, context.get('segments', []), context.get('senders'))
        actions = open_button('create', 'Create')
    elif can_create:
        fields = input_field('Campaign name', 'name', 80)
        fields += template_select(revisions)
        fields += input_field('Verified sender', 'sender', 254, field_type='email')
        options = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])}</option>' for row in lists)
        fields += '<label>Recipient<input name="recipient" maxlength="254" type="email"></label>'
        if options:
            fields += f'<label>Contact list<select name="list"><option value="">Choose a contact list</option>{options}</select></label>'
        options = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])} · {row["eligible"]} eligible</option>'
                          for row in context.get('segments', []))
        if options:
            fields += f'<label>Audience segment<select name="segment"><option value="">Choose a segment</option>{options}</select></label>'
        content += modal_form('create-campaign', 'Create a campaign', '/campaigns', session, fields,
                              operation_button('draft', 'Create draft', 'primary'),
                              note='Choose one recipient, a list or a segment.', wide=True)
        actions = open_button('create-campaign', 'Create campaign')
    elif session.can_manage and not revisions:
        actions = f'<a class="button primary" href="/templates/edit">{views.icon("layout")}Design an email</a>'
    if session.can_manage and context.get('senders'):
        content += ('<datalist id="sender-options">' + ''.join(f'<option value="{esc(address)}"></option>'
                    for address in context['senders']['suggestions']) + '</datalist>')
    if commercial and session.can_manage:
        content += f'<template id="campaign-zones">{esc(json.dumps(campaign_zones()))}</template>'
    return content, actions


BUILDER_PREVIEW_LIMIT = 24  # matches the :nth-child preview rules in admin.css section 26


def create_chooser(has_templates):
    """Create menu: the kinds of things a workspace can build, as large cards."""
    email_href = '#new-email' if has_templates else '/templates'
    email_cta = 'Design email' if has_templates else 'Design your first email'
    ways = (('email', email_href, 'Regular email', 'Choose a saved design, pick who receives it and send or schedule it.', email_cta),
            ('automation', '/automation', 'Automation', 'Send welcome and confirmation emails automatically when people sign up.', 'Create journey'),
            ('survey', '/surveys', 'Survey', 'Ask customers a few questions and collect the answers in one place.', 'Build survey'),
            ('template', '/templates', 'Email template', 'Start from a layout or a fully designed email in the email studio.', 'Browse templates'))
    cards = ''.join(f'<a class="create-way way-{kind}" href="{href}"><span class="create-art" aria-hidden="true"><i></i><i></i><i></i></span>'
                    f'<span class="create-copy"><strong>{title}</strong><span>{text}</span></span>'
                    f'<span class="create-cta">{cta}{views.icon("chevron-down", "icon cta-arrow")}</span></a>'
                    for kind, href, title, text, cta in ways)
    body = (f'<div class="modal-body create-body"><p class="tpl-eyebrow">{views.icon("sparkle")}Create</p>'
            '<h3 class="create-title">Create something that gets noticed</h3>'
            '<p class="create-lede">Pick what you want to build. You can save a draft and come back at any time.</p>'
            f'<div class="create-ways">{cards}</div></div>')
    return modal('create', 'Create', body, wide=True)


def campaign_builder(session, papers, lists, segments, senders=None):
    """Full-screen campaign builder. Progress, audience panels and the email preview are driven by CSS :has()."""
    shown = papers[:BUILDER_PREVIEW_LIMIT]
    modes = [('person', 'One person', 'user')]
    if lists:
        modes.append(('list', 'Contact list', 'list'))
    if segments:
        modes.append(('segment', 'Segment', 'tag'))
    mode_inputs = ''.join(f'<label class="bl-mode"><input type="radio" name="audience_mode" value="{key}"{" checked" if index == 0 else ""}>'
                          f'{views.icon(symbol)}<span>{label}</span></label>' for index, (key, label, symbol) in enumerate(modes))
    panels = ('<div class="bl-panel bl-panel-person"><label>Recipient email<input name="recipient" type="email" maxlength="254" '
              'placeholder="name@example.com" autocomplete="off"></label></div>')
    if lists:
        options = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])}</option>' for row in lists)
        panels += (f'<div class="bl-panel bl-panel-list"><label>Contact list<select name="list"><option value="">Choose a contact list</option>'
                   f'{options}</select></label></div>')
    if segments:
        options = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])} · {row["eligible"]} eligible</option>' for row in segments)
        panels += (f'<div class="bl-panel bl-panel-segment"><label>Audience segment<select name="segment"><option value="">Choose a segment</option>'
                   f'{options}</select></label></div>')
    tiles = ''.join(f'<label class="bl-tpl theme-{paper["theme"]}"><input type="radio" name="template" value="{esc(paper["id"])}" required>'
                    f'<span class="bl-tpl-thumb">{starter_paper(paper)}</span><span class="bl-tpl-name">{esc(paper["name"])}</span>'
                    f'<span class="bl-tpl-sub">{esc(paper["subject"])}</span></label>' for paper in papers)
    subjects = '<span class="bl-subj-list">' + ''.join(f'<p class="bl-subj">{esc(paper["subject"])}</p>' for paper in shown) + '</span>'
    previews = ''.join(f'<div class="bl-prev theme-{paper["theme"]}">{starter_paper(paper, size="full")}</div>' for paper in shown)

    def step(key, number, title, hint, body, aside=''):
        return (f'<section class="bl-step bl-step-{key}"><header class="bl-step-head"><span class="bl-check" aria-hidden="true">'
                f'<span>{number}</span>{views.icon("check")}</span><div><h3>{title}</h3><p>{hint}</p></div>{aside}</header>'
                f'<div class="bl-step-body">{body}</div></section>')

    steps = step('name', 1, 'Campaign name', 'Only your team sees this name.',
                 '<label class="sr-only" for="bl-name">Campaign name</label>'
                 '<input id="bl-name" class="bl-name" name="name" maxlength="80" required placeholder="e.g. December newsletter">')
    steps += step('to', 2, 'To', 'Who are you sending this email to?',
                  (f'<div class="bl-modes" role="radiogroup" aria-label="Audience type">{mode_inputs}</div>' if len(modes) > 1
                   else f'<span hidden>{mode_inputs}</span>') + panels,
                  f'<a class="button quiet" href="/contacts#import-contacts">{views.icon("upload")}Import contacts</a>')
    senders = senders or {'domains': [], 'senders': [], 'suggestions': []}
    default = senders['senders'][0] if senders['senders'] else ''
    if senders['domains']:
        verified = ''.join(f'<span class="bl-domain">{views.icon("check-circle")}{esc(domain)}</span>' for domain in senders['domains'])
        sender_note = (f'<div class="bl-domains"><span>Verified domains</span>{verified}</div>'
                       '<p class="bl-hint">Pick a saved sender from the list, or type any address on a verified domain. '
                       '<a href="/sending#inbox-guide">How to stay out of spam</a></p>')
        hint = 'Choose a saved sender or any address on a verified domain.'
    else:
        sender_note = ('<p class="bl-hint bl-warn">' + views.icon('alert') + '<span>No sending domain is verified yet. '
                       '<a href="/sending">Verify a domain</a> before you send.</span></p>')
        hint = 'Use an address on a verified sending domain.'
    steps += step('from', 3, 'From', hint,
                  '<label class="sr-only" for="bl-sender">Sender email</label>'
                  f'<input id="bl-sender" name="sender" type="email" maxlength="254" required list="sender-options" '
                  f'autocomplete="off" placeholder="you@yourdomain.com" value="{esc(default)}">{sender_note}',
                  f'<a class="button quiet" href="/sending">{views.icon("send")}Sending domains</a>')
    steps += step('content', 4, 'Content', 'Choose the email to send. Change the subject line here if you like.',
                  f'<div class="bl-tpls">{tiles}</div><div class="bl-subject"><span>Email subject</span>'
                  f'<p class="bl-subj-empty">Choose an email to see its subject line</p>{subjects}</div>'
                  '<div class="bl-opts"><label>Subject line for this campaign<input name="subject" maxlength="120" '
                  'placeholder="Optional: leave empty to use the email’s subject" autocomplete="off">'
                  '<small>You can use {{first_name}}.</small></label>'
                  + tracking_select() + '</div>',
                  f'<a class="button quiet" href="/templates">{views.icon("layout")}Design email</a>')
    steps += ('<section class="bl-step bl-step-time"><header class="bl-step-head"><span class="bl-check is-info" aria-hidden="true">'
              f'{views.icon("clock")}</span><div><h3>Send time</h3><p>Decide after you save. Nothing is sent until you confirm.</p></div></header>'
              '<div class="bl-step-body"><div class="bl-times">'
              f'<div class="bl-time">{views.icon("send")}<strong>Send now</strong><span>Review the draft, then press Send now.</span></div>'
              f'<div class="bl-time">{views.icon("calendar")}<strong>Schedule</strong><span>Pick a date, time and time zone.</span></div>'
              '</div></div></section>')
    progress = ('<div class="bl-progress" aria-hidden="true"><div class="bl-bars"><i class="bar-name"></i><i class="bar-to"></i>'
                '<i class="bar-from"></i><i class="bar-content"></i></div><p class="bl-count">items complete</p></div>')
    preview = ('<aside class="bl-preview" aria-label="Email preview"><div class="bl-inbox"><span class="inbox-avatar">'
               f'{views.icon("mail")}</span><div><span class="bl-inbox-label">Preview</span><p class="bl-inbox-subject">'
               f'Your email appears here</p>{subjects}</div></div><div class="bl-prev-empty"><span class="empty-icon">'
               f'{views.icon("layout")}</span><p>Choose an email in <strong>Content</strong> to preview it.</p></div>'
               f'<div class="bl-prev-stack">{previews}</div></aside>')
    body = (f'<form class="operation modal-form bl-form" method="post" action="/campaigns">{token(session.csrf)}'
            f'<div class="modal-body bl-body"><div class="bl-steps">{progress}{steps}</div>{preview}</div>'
            '<footer class="modal-foot"><span class="muted modal-note">Saving creates a draft. You choose when to send.</span>'
            f'<a class="button quiet" href="#campaigns">Cancel</a>{operation_button("draft", "Save campaign", "primary")}</footer></form>')
    return modal('new-email', 'New email campaign', body, wide=True)


CAMPAIGN_TONES = {'draft': 'neutral', 'scheduled': 'info', 'paused': 'warning', 'queued': 'info', 'simulated': 'good',
                  'cancelled': 'neutral', 'sending': 'info', 'sent': 'good', 'failed': 'danger'}
PENDING_OUTCOMES = {'held', 'ready', 'processing'}
DONE_OUTCOMES = {'accepted', 'delivered', 'unknown'}


def campaign_status(state, counts):
    """Report what happened to a queued campaign rather than the moment it was handed to dispatch."""
    if state != 'queued' or not counts:
        return state
    totals = {}
    for item in counts:
        totals[item['outcome']] = totals.get(item['outcome'], 0) + item['total']
    pending = sum(totals.get(name, 0) for name in PENDING_OUTCOMES)
    done = sum(totals.get(name, 0) for name in DONE_OUTCOMES)
    failed = totals.get('failed', 0)
    if pending:
        return 'sending' if done or failed else 'queued'
    if done:
        return 'sent'
    if failed:
        return 'failed'
    return 'cancelled' if totals.get('cancelled') else state


def review_panel(tenant, session, data, *, commercial=False):
    required, reviews = data
    path = '/tenants/' + quote(tenant, safe='')
    policy = 'Required' if required else 'Optional'
    intro = f'<p>Campaign approvals are {policy.lower()} for this workspace.</p>'
    if commercial:
        intro = '<p>Campaigns are checked automatically when queued or scheduled.</p>'
    elif session.can_manage:
        field = '<label>Require review<select name="required">' + ''.join(
            f'<option value="{value}"{" selected" if flag == required else ""}>{label}</option>'
            for value, flag, label in (('yes', True, 'Required'), ('no', False, 'Optional'))) + '</select></label>'
        intro += form(path, session, field, operation_button('campaign-review-policy', 'Save approval policy'))
    rows = []
    for row in reviews:
        preview = template_preview(row)
        recipients = ''.join(f'<li>{esc(address)}</li>' for address in row['audience'])
        audience = f'<details><summary>{len(row["audience"])} recipients</summary><ul>{recipients}</ul></details>'
        decision = 'Rejected' if row['state'] == 'changes' and row['reason'] else esc(row['state'].capitalize())
        if commercial and row['state'] == 'pending':
            decision = 'Automatic check at queue or schedule'
        elif row['reason']:
            decision += f'<small>{esc(row["reason"])}</small>'
        if row['history']:
            events = ''.join(f'<li>{esc(event["action"])} by {esc(event["actor"])} · {date(event["recorded_at"])}'
                             + (f'<small>{esc(event["reason"])}</small>' if event['reason'] else '') + '</li>'
                             for event in row['history'])
            decision += f'<details><summary>Review history</summary><ul>{events}</ul></details>'
        actions = ''
        if session.can_manage and row['state'] in ('pending', 'approved') and row['campaign_state'] in ('draft', 'paused', 'scheduled'):
            fields = hidden('id', row['campaign'])
            if not commercial and row['state'] == 'pending' and not row['timed']:
                actions = operation_button('campaign-review-approve', 'Approve', 'primary')
            actions += operation_button('campaign-review-changes', 'Reject', 'danger-text')
            actions = form(path, session, fields, actions)
        if not commercial and session.can_manage and row['history'] and row['history'][0]['action'] == 'Approved for template reuse':
            actions += form(path, session, hidden('id', row['campaign']),
                            operation_button('campaign-review-revoke-reuse', 'Withdraw template reuse'))
        rows.append((esc(row['name']), esc(row['sender']), esc(row['subject']) + preview, audience, decision, actions))
    return controls('Campaign review', intro + table(('Campaign', 'From', 'Subject and preview', 'Audience', 'Review', 'Actions'),
                                                    rows, 'No campaigns submitted.'))


def automation(data, session, integrated=False, *, commercial=False):
    (workflows, events), revisions = data
    template_names = {(row['id'], row['revision']): row['name'] for row in revisions}
    rows = []
    for workflow in workflows:
        action = ''
        if session.can_manage and workflow['active']:
            field = hidden('id', workflow['id'])
            action = form('/automation', session, field, operation_button('pause', 'Pause workflow'))
        rows.append((esc(workflow['label']), esc(workflow['trigger'].capitalize()),
                     f'{esc(template_names.get((workflow["template"], workflow["revision"]), "Saved template"))} · v{workflow["revision"]}',
                     views.badge('Active', 'good') if workflow['active'] else views.badge('Paused', 'warning'), action))
    workflow_table = (table(('Workflow', 'Trigger', 'Template', 'State', 'Actions'), rows, 'No workflows.') if rows else
                      empty_state('workflow', 'Automate your welcome emails',
                                  'Set up a template and sender for welcome or confirmation events.',
                                  open_button('create-workflow', 'Create workflow') if session.can_manage and revisions else ''))
    event_table = table(('Type', 'Recipient', 'Time'),
                        [(esc(e['trigger'].capitalize()), esc(e['recipient']), date(e['recorded_at']))
                         for e in events], 'No events recorded.')
    content = f'<section class="panel"><div class="panel-head"><h2>Workflows</h2></div>{workflow_table}</section>'
    event_heading = 'Recorded events' if integrated else 'Simulated events'
    content += f'<section class="panel stacked"><div class="panel-head"><h2>{event_heading}</h2></div>{event_table}</section>'
    actions = ''
    if session.can_manage and not revisions:
        actions = f'<a class="button primary" href="/templates/edit">{views.icon("layout")}Design an email</a>'
        content += '<p class="stacked muted">Workflows send a saved email. Create a <a href="/templates">template</a> first.</p>'
    if session.can_manage and revisions:
        sender = input_field('Verified sender', 'sender', 254, field_type='email')
        fields = input_field('Workflow name', 'name', 80)
        fields += '<label>Trigger<select name="trigger"><option value="welcome">Welcome</option><option value="confirmation">Confirmation</option></select></label>'
        fields += template_select(revisions) + sender
        content += modal_form('create-workflow', 'Create a workflow', '/automation', session, fields,
                              operation_button('create', 'Create workflow', 'primary'), note='New workflows start active.')
        actions = open_button('create-workflow', 'Create workflow')
        if commercial:
            return content, actions
        content += ('<div class="audience-section"><h2>Test your automations</h2><p class="muted">Queue a held event to '
                    'check a workflow or a one-off transactional email. Nothing is delivered while delivery is held.</p></div>'
                    '<div class="tool-grid">')
        event_fields = input_field('Recipient', 'recipient', 254, field_type='email')
        event_fields += input_field('API key', 'key', 128, field_type='password')
        options = ''.join(f'<option value="{esc(w["id"])}">{esc(w["label"])}</option>' for w in workflows if w['active'])
        label = 'Queue held event' if integrated else 'Simulate event'
        action = operation_button('hold' if integrated else 'simulate', label, 'primary')
        verb = 'Queue' if integrated else 'Simulate'
        if options:
            fields = hidden('event', new_id('event')) + event_fields + f'<label>Workflow<select name="workflow">{options}</select></label>'
            content += controls(f'{verb} a workflow event', form('/automation', session, fields, action))
        fields = hidden('event', new_id('event')) + event_fields + template_select(revisions) + sender
        content += controls(f'{verb} a transactional event', form('/automation', session, fields, action)) + '</div>'
    return content, actions


def totals_cards(items):
    return views.metric_cards(items)


def overview(data, integrated=False, can_manage=False, *, commercial=False):
    totals = {row['state']: row['total'] for row in data['campaigns']}
    complete = ('Queued campaigns', totals.get('queued', 0)) if integrated else ('Simulated campaigns', totals.get('simulated', 0))
    cards = totals_cards((('Draft campaigns', totals.get('draft', 0)),
                          complete,
                          ('Scheduled campaigns', totals.get('scheduled', 0)),
                          ('Eligible contacts', data['contacts']['eligible'])))
    checks = [
        ('/sending', 'Verify a sending domain', data['sending']['verified']),
        ('/contacts', 'Record recipient consent', data['contacts']['eligible']),
    ]
    if not commercial:
        checks.insert(1, ('/sending', 'Activate an API key', data['sending']['active']))
    done = sum(1 for *_, count in checks if count)
    steps = ''.join(f'<li class="setup-step{" is-done" if count else ""}">{views.icon("check-circle" if count else "circle")}'
                    f'<a href="{path}">{label}</a>{views.badge("Done", "good") if count else views.badge("To do")}</li>'
                    for path, label, count in checks)
    shortcuts = ''
    if integrated and can_manage:
        shortcuts = f'''<section class="panel form-panel"><h2>Quick actions</h2><div class="quick-actions">
<a href="/templates/edit"><span>{views.icon('layout')}</span>Design an email</a>
<a href="/campaigns"><span>{views.icon('megaphone')}</span>Start a campaign</a>
<a href="/contacts"><span>{views.icon('users')}</span>Manage your audience</a>
</div></section>'''
    progress = f'<p class="muted">{done} of {len(checks)} complete</p><progress max="{len(checks)}" value="{done}" aria-label="Setup progress">{done} of {len(checks)}</progress>'
    return f'''<section class="metrics" aria-label="Campaign totals">{cards}</section>
<div class="dashboard-details">{shortcuts}
<section class="panel form-panel"><h2>Workspace setup</h2>{progress}<ul class="configuration-list setup-list">{steps}</ul></section></div>'''


def delivery_report(path, rows, days, *, tenant=None, tenants=()):
    selected = f'days={days}'
    filter_field = ''
    if tenant is not None:
        selected = urlencode({'days': days, 'tenant': tenant})
        options = ''.join(f'<option value="{esc(row["id"])}"{" selected" if row["id"] == tenant else ""}>{esc(row["name"])}</option>'
                          for row in tenants)
        filter_field = f'<label>Tenant<select name="tenant"><option value="">All tenants</option>{options}</select></label>'
    periods = ''.join(f'<option value="{value}"{" selected" if value == days else ""}>{value} days</option>' for value in (7, 30))
    activity = rows if any(row[1] for row in rows) else []
    listing = table(('Date (UTC)', 'Admitted', *suite_reports.LABELS), activity, 'No messages recorded.')
    return f'''<section class="panel stacked"><div class="panel-head"><h2>Delivery report</h2>
<a href="{path}/export?{esc(selected)}">Export CSV</a></div><div class="form-panel">
<form class="operation" method="get" action="{path}">{filter_field}
<label>Period<select name="days">{periods}</select></label><button class="quiet">Apply</button></form>
<p>Current outcomes grouped by submission date in UTC. Accepted means the provider accepted the message. Delivered requires a delivery confirmation.</p>
</div>{listing}</section>'''


def analytics(data, integrated=False):
    events = table(('Event type', 'Recorded' if integrated else 'Simulations'), [(esc(row['trigger'].capitalize()), row['total']) for row in data['events']],
                   'No events recorded.')
    campaigns = table(('Campaign state', 'Count'), [(esc(row['state'].capitalize()), row['total']) for row in data['campaigns']],
                      'No campaigns recorded.')
    cards = totals_cards((('Contacts', data['contacts']['total']), ('Eligible recipients', data['contacts']['eligible']),
                          ('Recorded events' if integrated else 'Simulated events', sum(row['total'] for row in data['events']))))
    return f'''<section class="metrics" aria-label="Workspace analytics">{cards}</section>
<section class="panel"><div class="panel-head"><h2>Campaigns</h2></div>{campaigns}</section>
<section class="panel stacked"><div class="panel-head"><h2>Automation and transactional events</h2></div>{events}</section>'''


def billing_page(data, session, integrated):
    rows, checkouts = data if integrated else (data, {})
    columns = ('Plan', 'Period', 'Amount', 'Status')
    items = []
    if integrated:
        columns += ('Sandbox checkout',)
    for row in rows:
        display = (esc(plan_display_name(row['plan_name'])), esc(row['period']), dollars(row['cents']),
                   esc(row['status'].capitalize()))
        if integrated:
            action = ''
            if session.can_manage and row['status'] == 'open':
                checkout = checkouts.get(row['id'])
                if checkout:
                    fields = hidden('checkout', checkout)
                    button = operation_button('sandbox-confirm', 'Confirm test payment', 'primary')
                else:
                    fields = hidden('invoice', row['id'])
                    button = operation_button('sandbox-start', 'Start sandbox checkout')
                action = form('/billing', session, fields, button)
            display += (action,)
        items.append(display)
    note = '<span class="muted">Checkout records a test payment in this workspace.</span>' if integrated else ''
    return (f'<section class="panel"><div class="panel-head"><h2>Invoices</h2>{note}</div>'
            + table(columns, items, 'No invoices yet. Invoices issued for this workspace appear here.', stack=False) + '</section>')


def signup_forms(data, session):
    records, lists, *extra = data
    shares, origin = extra if extra else ({}, '')
    if records is None:
        return '<section class="panel form-panel"><p>Subscriber forms are unavailable in this workspace.</p></section>'
    list_names = {row['id']: row['name'] for row in lists}
    rows = []
    dialogs = []
    for row in records:
        state = 'Published' if row['published'] else 'Draft'
        share = f'<a href="/subscribe/{esc(row["public_id"])}">Open signup form</a>' if row['published'] else ''
        action = ''
        if session.can_manage:
            import suite_share
            operation, label = ('signup-form-unpublish', 'Unpublish form') if row['published'] else ('signup-form-publish', 'Publish form')
            info = shares.get(row['id'], {})
            dialogs.append(suite_share.share_dialog(session, kind='signup', target=row['id'], title=row['title'], origin=origin,
                                                    public=f'/subscribe/{row["public_id"]}', short=info.get('short'),
                                                    live=bool(row['published'])))
            export_button, export_dialogs = suite_share.export_dialog(session, kind='signup', target=row['id'], title=row['title'],
                                                                      origin=origin, feed_token=info.get('feed'))
            dialogs.append(export_dialogs)
            action = ('<div class="row-actions">' + form('/forms', session, hidden('id', row['id']), operation_button(operation, label))
                      + f'<a class="button quiet" href="#share-{esc(row["id"])}">{views.icon("send")}Share</a>' + export_button + '</div>')
        rows.append((f'<strong>{esc(row["title"])}</strong>', esc(list_names.get(row['list'], 'All contacts')),
                     views.badge(state, 'good' if row['published'] else 'neutral'), row['confirmed'], share, action))
    if rows:
        content = '<section class="panel">' + table(('Form', 'List', 'Status', 'Confirmed signups', 'Preview', 'Actions'),
                                                   rows, 'No signup forms.') + '</section>' + ''.join(dialogs)
    else:
        content = empty_state('form', 'Grow your audience with a signup form',
                              'Publish a hosted form and share its link. New subscribers confirm by email before they join. '
                              'No signup forms yet.', open_button('create-form', 'Create form') if session.can_manage else '')
    actions = ''
    if session.can_manage:
        options = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])}</option>' for row in lists)
        fields = input_field('Form title', 'title', 80)
        fields += input_field('Consent statement', 'statement', 240)
        fields += f'<label>Contact list<select name="list"><option value="">All contacts</option>{options}</select></label>'
        content += modal_form('create-form', 'Create signup form', '/forms', session, fields,
                              operation_button('signup-form-create', 'Create form', 'primary'),
                              note='Forms start as drafts. Publish when ready.')
        actions = open_button('create-form', 'Create form')
    return content, actions


def page(path, tenant, session, payload, *, message='', result=None, layout_view=layout, integrated=False,
         password_auth=False, commercial=False, approval=None, paid_plan=None, volumes=None, setup_goal=None, sending_setup=None, script=None):
    title = dict(MENU + (('/messages', 'Messages'), ('/forms', 'Signup forms')))[path]
    if path == '/':
        content = overview(payload, integrated, session.can_manage and (tenant['active'] or approval is not None),
                           commercial=commercial)
        suggestions = {'audience': ('/contacts','Add your first contacts'), 'brand': ('/templates/edit','Design a branded email'),
                       'sales': ('/campaigns','Draft a sales campaign'), 'return': ('/campaigns','Draft a re-engagement campaign'),
                       'connect': ('/developers','Explore the API'), 'send': ('/templates/edit','Prepare your first email')}
        if setup_goal in suggestions:
            href, label = suggestions[setup_goal]
            content = controls('Your next step', f'<a class="button primary" href="{href}">{label}</a>') + content
        if payload.get('pilot'):
            content = pilot_welcome(session, *payload['pilot']) + content
        if sending_setup is not None:
            items = [('identity', 'Verify your email and set up two-step authentication', '/account'),
                     ('profile', 'Provide a company mailing address and accept the terms', '/account'),
                     ('domain', 'Verify your sending domain', '/sending')]
            checklist = []
            for key, label, href in items:
                if sending_setup[key]:
                    step = (f'<span class="step-mark">{views.icon("check")}</span><span class="step-text">{esc(label)}</span>'
                            + views.badge('Complete', 'good'))
                    checklist.append(f'<li class="done">{step}</li>')
                    continue
                if key == 'profile':
                    text = ('Complete your company mailing address below.' if session.can_manage
                            else 'Ask your workspace owner to complete the company mailing address.')
                    step = f'<span class="step-text">{esc(text)}</span>'
                else:
                    step = f'<a class="step-text" href="{href}">{esc(label)}</a><span class="step-go" aria-hidden="true"></span>'
                checklist.append(f'<li><span class="step-mark"></span>{step}</li>')
            done = sum(1 for key, *_ in items if sending_setup[key])
            progress = (f'<div class="setup-progress"><span>{done} of {len(items)} complete</span>'
                        f'<progress max="{len(items)}" value="{done}">{done} of {len(items)}</progress></div>')
            address_form = ''
            if not sending_setup['profile'] and session.can_manage:
                fields = ''.join(f'<label>{esc(suite_onboarding.COMPANY[k])}<input name="{k}" required maxlength="160"></label>'
                                 for k in suite_onboarding.REQUIRED_ADDRESS)
                fields += (f'<label><input type="checkbox" required name="agreement" value="{suite_onboarding.VERSION}"> '
                           'I accept the <a href="/terms" target="_blank" rel="noopener">Terms</a> and acknowledge the '
                           '<a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a>.</label>')
                address_form = form('/sending-profile', session, fields, '<button class="primary">Save mailing address</button>')
            content = controls('Sending setup', '<p>Your workspace is open. Sending eligibility is checked automatically.</p>'
                               + progress + '<ol class="setup-steps">' + ''.join(checklist) + '</ol>' + address_form) + content
        elif approval is not None:
            content = approval_panel(session, approval, paid_plan, volumes or {}) + content
    elif path == '/team':
        content = team(payload, session, result, password_auth=password_auth)
    elif path == '/contacts':
        content = contacts(payload, session, commercial=commercial)
    elif path == '/templates':
        content = templates(payload, session, integrated)
    elif path == '/campaigns':
        content = campaigns(payload, session, integrated, commercial=commercial)
    elif path == '/automation':
        content = automation(payload, session, integrated, commercial=commercial)
    elif path == '/sending':
        row, domains, _, keys = payload
        domain_panel = views.domain_panel(row['id'], domains, session, '/sending', commercial=commercial)
        key_panel = (views.credential_panel(row['id'], keys, session, '/sending') if sending_setup is None else
                     '<p>API key setup opens when your sending requirements are complete.</p>')
        records = sending_dns_panel(row['id'], domains) if commercial else ''
        guide = sending_dns_guide() if commercial else ''
        content = (views.result_panel(result, commercial=commercial) + domain_panel + guide + records + key_panel
                   + inbox_guide(row['id'], domains))
    elif path == '/billing':
        content = billing_page(payload, session, integrated)
    elif path == '/forms':
        content = signup_forms(payload, session)
    elif path == '/analytics':
        if integrated:
            stats, rows, days = payload
            content = analytics(stats, True) + delivery_report('/analytics', rows, days)
        else:
            content = analytics(payload)
    elif path == '/messages':
        listing = table(('Submission ID', 'Recipient', 'State', 'Recorded'),
                        [(esc(row['id']), esc(row['recipient']),
                          esc(('Simulation · ' if row['rehearsed'] else '') + row['state'].capitalize()), date(row['updated_at']))
                         for row in payload], 'No messages queued.')
        content = f'<section class="panel">{listing}</section>'
    elif integrated:
        instructions = ('Submit a message with a sender on your verified domain and a recipient with recorded consent.'
                        if commercial else 'Submit a message to the loopback API with a verified .test sender and a synthetic recipient with recorded consent.')
        content = f'''<section class="panel form-panel"><h2>Email submission API</h2>
<p>Create and activate an API key under <a href="/sending">Sending</a>. {instructions}
The request format is in the suite README.</p><p>Accepted submissions appear in <a href="/messages">Messages</a>
and the Super Admin queue.</p></section>'''
    else:
        content = '''<section class="panel form-panel"><h2>Sending configuration</h2>
<p>Create and activate an API key under <a href="/sending">Sending</a>. For campaign simulation, use a sender
on a verified .test domain and a synthetic contact with recorded consent.</p>
<p>The simulation checks the credential, consent, suppression and quota, then records one synthetic usage unit.
Use the campaign draft to try the workflow.</p></section>'''
    workspace_status = ''
    if sending_setup is not None:
        workspace_status = '' if path == '/' else '<p><a href="/">View sending setup</a></p>'
    elif approval is not None:
        workspace_status = trial_status(approval, path)
    elif integrated and not tenant['active']:
        workspace_status = notice('Workspace inactive' if tenant['approved'] else 'Awaiting platform approval', 'warning')
    heading, description = ('Workspace overview', tenant['name']) if path == '/' else (title, tenant['name'])
    actions = ''
    if isinstance(content, tuple):
        content, actions = content
    if actions:
        actions = f'<div class="page-actions">{actions}</div>'
    return layout_view(title, f'''<div class="page-title"><div><h1>{esc(heading)}</h1>
<p class="muted">{esc(description)}</p></div>{actions}</div>{workspace_status}{notice(message)}{content}''',
                       active=path, session=session, **({'script': script} if script else {}))


def trial_status(approval, path):
    """Banner for a signed-up workspace that is not yet approved."""
    if approval['state'] == 'pending':
        text = 'Approval requested. You can keep building while the platform reviews your workspace.'
        return f'<div class="notice info" role="status">{views.icon("clock")}<span>{esc(text)}</span></div>'
    link = '' if path == '/' else ' <a href="/#approval">Request approval</a>'
    return (f'<div class="notice warning" role="status">{views.icon("alert")}<span>You are exploring a new workspace. '
            f'Sending and API keys unlock after approval.{link}</span></div>')


def approval_panel(session, approval, paid_plan, volumes):
    """Overview panel where a signed-up owner submits the workspace for platform review."""
    if approval['state'] == 'pending':
        plan = paid_plan['name'] if paid_plan else 'Payment required'
        details = (f'<div><dt>Submitted</dt><dd>{date(approval["requested_at"])}</dd></div>'
                   f'<div><dt>Plan</dt><dd>{esc(plan)}</dd></div>'
                   f'<div><dt>Expected volume</dt><dd>{esc(volumes.get(approval["volume"], ""))}</dd></div>')
        return (f'<section class="panel form-panel" id="approval"><div class="section-head"><h2>Approval request</h2>'
                f'{views.badge("In review", "info")}</div><p>The platform team is reviewing your workspace. '
                f'Sign in again later to check the result.</p><dl class="detail-list">{details}</dl></section>')
    if not session.can_manage:
        return ('<section class="panel form-panel" id="approval"><h2>Approval request</h2>'
                '<p>The workspace owner can submit this workspace for approval.</p></section>')
    if not paid_plan:
        return ('''<section class="panel form-panel" id="approval"><h2>Purchase a plan</h2>
<p>Complete checkout for a paid plan to request approval.</p>
<a class="button primary" href="/billing">Choose a plan</a></section>''')
    volumes = ''.join(f'<option value="{key}">{esc(label)}</option>' for key, label in volumes.items())
    fields = f'''<div class="form-grid">
<label>Website <span class="muted">(optional)</span><input type="url" name="website" maxlength="200" placeholder="https://example.com" autocomplete="url"></label>
<label>Expected monthly volume<select name="volume" required><option value="">Select volume</option>{volumes}</select></label>
<label class="wide-field">What will you send?<textarea name="purpose" rows="3" minlength="10" maxlength="1000" required
placeholder="For example: a monthly newsletter to customers who subscribed on our website."></textarea></label></div>'''
    return (f'<section class="panel form-panel" id="approval"><div class="section-head"><h2>Request approval</h2>'
            f'{views.badge("Not submitted", "warning")}</div><p>Payment confirmed for <strong>{esc(paid_plan["name"])}</strong>. '
            f'Tell us about your organization so the platform team can review your workspace.</p>'
            + form('/approval', session, fields, '<button class="primary">Submit for approval</button>') + '</section>')
