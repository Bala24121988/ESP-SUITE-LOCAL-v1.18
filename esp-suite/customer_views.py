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


def add_contact_dialog(session):
    body = f'''<form class="operation modal-form" method="post" action="/contacts">{token(session.csrf)}
<div class="modal-body"><div class="name-pair">
<label>First name<input name="first_name" maxlength="80" autocomplete="off"></label>
<label>Last name<input name="last_name" maxlength="80" autocomplete="off"></label></div>
<label class="email-field"><span><abbr class="required-mark" title="required">*</abbr>Email address</span>
<input type="email" name="recipient" maxlength="254" required autocomplete="off"></label>
<p class="field-hint">Already in your audience? Their name is updated and their consent is kept.</p></div>
<footer class="modal-foot">{consent_check('This person agreed to receive email from us.')}
<button class="primary" name="operation" value="add">Add contact</button></footer></form>'''
    return modal('add-contact', 'Add a contact', body)


def import_dialog(session, lists):
    options = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])}</option>' for row in lists)
    placeholder = ('email,first_name,last_name&#10;emery.harris@example.com,Emery,Harris&#10;'
                   'morgan.nelson@example.com,Morgan,Nelson')
    body = f'''<form class="operation modal-form" method="post" action="/contacts">{token(session.csrf)}
<div class="modal-body import-body">
<p class="import-intro"><span>Paste your contacts from Excel or Google Sheets below. Include a header row if you have one.</span>
<a href="/contacts/template.csv" download>Download the CSV template</a></p>
<label class="paste-field"><span class="sr-only">Contacts to import</span>
<textarea name="csv" id="import-csv" rows="9" maxlength="12000" required spellcheck="false" placeholder="{placeholder}"></textarea></label>
<p class="file-pick" hidden><label class="button quiet">{views.icon("upload")}Upload a CSV file instead
<input type="file" id="import-file" accept=".csv,.tsv,.txt,text/csv,text/plain"></label>
<span class="muted" id="import-file-status" role="status"></span></p>
<p class="field-hint">Columns: email address, first name, last name. Up to 200 contacts at a time.</p>
<div class="name-pair"><label>Add to list<select name="existing_list"><option value="">Create a new list</option>{options}</select></label>
<label>New list name <span class="muted">(optional)</span><input name="name" maxlength="80" placeholder="Named after the import date"></label></div></div>
<footer class="modal-foot">{consent_check('These people agreed to receive email from us.')}
<button class="primary" name="operation" value="import">Import contacts</button></footer></form>'''
    return modal('import-contacts', 'Import contacts', body, wide=True)


STATUS_TONES = {'Granted': 'good', 'Withdrawn': 'neutral', 'Suppressed': 'danger'}


def audience(rows, lists, segments, pagination, session, *, commercial=False):
    """Simple audience page: add one person, paste or upload many, export everyone."""
    manage = session.can_manage
    filtered = bool(pagination['q'] or pagination['consent'])
    total = pagination['count']
    actions = ''
    if manage:
        actions = (f'<a class="button quiet" href="/contacts/export" download>{views.icon("download")}Export CSV</a>'
                   f'<a class="button quiet" href="#import-contacts">{views.icon("upload")}Import contacts</a>'
                   f'<a class="button primary" href="#add-contact">{views.icon("plus")}Add contact</a>')
    summary = 'matching contacts' if filtered else ('contact' if total == 1 else 'contacts')
    head = (f'<section class="audience-head" id="audience"><div><h2>Audience</h2>'
            f'<p class="muted"><strong>{total:,}</strong> {summary} · {len(lists):,} {"list" if len(lists) == 1 else "lists"}</p></div>'
            f'<div class="audience-actions">{actions}</div></section>')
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
        for row in rows:
            name = ' '.join(part for part in (row['first_name'] or '', row['last_name'] or '') if part)
            status = 'Suppressed' if row['suppressed'] else row['status'].capitalize()
            tags = ''.join(f'<span class="tag-chip">{esc(tag)}</span>' for tag in (row['tags'] or '').split())
            details.append((esc(name) if name else '<span class="muted">No name</span>',
                            f'<span class="contact-email">{esc(row["recipient"])}</span>',
                            views.badge(status, STATUS_TONES.get(status, 'neutral')),
                            esc(consent_source_label(row['source'])), date(row['updated_at']),
                            tags or '<span class="muted">None</span>'))
        listing = (f'<section class="panel audience-table">{contact_filters(pagination)}'
                   + table(('Name', 'Email address', 'Status', 'Source', 'Added', 'Tags'), details,
                           'No contacts match this search.') + '</section>')
    content = head + listing
    list_names = {row['id']: row['name'] for row in lists}
    list_table = table(('List', 'Contacts'), [(esc(row['name']), row['total']) for row in lists], 'No contact lists yet.')
    rules = table(('Segment', 'Contact list', 'Recipient domain', 'Tag', 'Eligible'),
                  [(esc(row['name']), esc(list_names.get(row['list'], 'Any')),
                    esc(row['domain'] or 'Any'), esc(row['tag'] or 'Any'), row['eligible']) for row in segments],
                  'No saved segments.')
    content += ('<div class="audience-section"><h2>Lists and segments</h2><p class="muted">Group contacts for campaigns.</p></div>'
                f'<div class="audience-grid"><section class="panel stacked"><div class="panel-head"><h2>Contact lists</h2></div>{list_table}</section>'
                f'<section class="panel stacked"><div class="panel-head"><h2>Segments</h2></div>{rules}</section></div>')
    if manage:
        selector = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])}</option>' for row in lists)
        fields = input_field('Segment name', 'name', 80)
        fields += f'<label>Base list<select name="list"><option value="">Any list</option>{selector}</select></label>'
        placeholder = 'example.com' if commercial else 'Any .test domain'
        fields += f'<label>Recipient domain<input name="domain" maxlength="253" placeholder="{placeholder}"></label>'
        fields += '<label>Required tag<input name="tag" maxlength="48" placeholder="Any tag"></label>'
        tools = controls('Save audience segment', form('/contacts', session, fields,
                                                        operation_button('segment-save', 'Save segment', 'primary')))
        fields = input_field('Contact email', 'recipient', 254, field_type='email')
        fields += input_field('Tag', 'tag', 48)
        buttons = operation_button('tag-add', 'Add contact tag') + operation_button('tag-remove', 'Remove contact tag')
        tools += controls('Contact tags', form('/contacts', session, fields, buttons))
        fields = input_field('Email address', 'recipient', 254, field_type='email')
        fields += ('<label>Consent<select name="status"><option value="granted">Granted</option>'
                   '<option value="withdrawn">Withdrawn</option></select></label>')
        fields += input_field('Consent source', 'source', 100)
        tools += controls('Record consent', form('/contacts', session, fields, operation_button('save', 'Save consent', 'primary')))
        content += ('<div class="audience-section"><h2>Audience tools</h2><p class="muted">Tag contacts, build segments '
                    'and record consent changes such as an unsubscribe request.</p></div>'
                    f'<div class="tool-grid">{tools}</div>' + add_contact_dialog(session) + import_dialog(session, lists))
    return content


def contact_filters(pagination):
    choices = ''.join(f'<option value="{status}"{" selected" if status == pagination["consent"] else ""}>{label}</option>'
                      for status, label in (('', 'Any status'), ('granted', 'Granted'),
                                            ('withdrawn', 'Withdrawn'), ('suppressed', 'Suppressed')))
    current, pages = pagination['page'], pagination['pages']
    links = []
    for label, target in (('Previous', current - 1), ('Next', current + 1)):
        if 1 <= target <= pages:
            query = urlencode({'page': target, 'q': pagination['q'], 'consent': pagination['consent']})
            links.append(f'<a class="button quiet" href="/contacts?{esc(query)}">{label}</a>')
    return f'''<div class="panel-toolbar"><form class="operation" method="get" action="/contacts" role="search">
<label>Search address<input name="q" type="search" maxlength="100" value="{esc(pagination['q'])}"></label>
<label>Filter by consent<select name="consent">{choices}</select></label><button class="quiet">Filter contacts</button></form>
<div class="pagination"><span class="muted">{pagination['count']:,} contacts · Page {current} of {pages}</span>{''.join(links)}</div></div>'''


def template_preview(row):
    if isinstance(row, dict) and 'sample' in row:
        subject, plain, markup = row['sample']
        body = f'<article class="email-preview" inert>{markup}</article>' if markup else f'<pre>{esc(plain)}</pre>'
        return f'<details><summary>Preview email</summary><p>{esc(subject)}</p>{body}</details>'
    heading = f'<h3>{esc(row["heading"])}</h3>' if row['heading'] else ''
    button = f'<span class="button primary">{esc(row["button"])}</span>' if row['button'] else ''
    return f'<details><summary>Preview blocks</summary><article class="email-preview">{heading}<p>{esc(row["body"])}</p>{button}</article></details>'


def templates(rows, session, integrated=False):
    def preview(row):
        content = template_preview(row)
        if integrated and session.can_manage:
            query = urlencode({'template': row['id'], 'revision': row['revision']})
            content += f'<a class="template-edit" href="/templates/edit?{esc(query)}">Edit layout</a>'
        return content

    if rows:
        listing = table(('Template', 'Revision', 'Subject', 'Preview'),
                        [(f'<strong>{esc(row["name"])}</strong>', row['revision'], esc(row['subject']), preview(row))
                         for row in rows], 'No templates.')
        content = f'<section class="panel stacked"><div class="panel-head"><h2>Saved emails</h2></div>{listing}</section>'
    else:
        content = ('<section class="panel stacked"><div class="panel-head"><h2>Saved emails</h2></div>'
                   + empty_state('layout', 'No templates yet', 'Pick a design above or start from a blank canvas. '
                                 'Saved emails appear here, ready for campaigns.') + '</section>')
    actions = ''
    if session.can_manage:
        if integrated:
            choices = (('welcome','Welcome','Welcome aboard','Get started'),
                       ('newsletter','Newsletter','This week in focus','Read the stories'),
                       ('event','Event invitation','You are invited','See event details'),
                       ('product','Product launch','Introducing our latest release','Explore the release'))
            cards = ''.join(f'<a class="design-choice choice-{key}" href="/templates/edit?start={key}"><span class="choice-paper" aria-hidden="true"><b>{headline}</b><i></i><i></i><em>{cta}</em></span><strong>{label}</strong></a>'
                            for key,label,headline,cta in choices)
            content = ('<section class="panel form-panel"><div class="section-head"><h2>Design an email</h2>'
                       '<p class="muted">Start from a ready-made design and make it yours in the editor.</p></div><div class="design-gallery">'+cards+
                       '</div><div class="action-row"><a class="button primary" href="/templates/edit">Blank canvas</a><a class="button" href="/templates/edit?start=basic">Basic layout</a><a class="button" href="/templates/edit?start=gallery">Template gallery</a><a class="button" href="/brand">Brand kit</a><a class="button" href="/surveys">Manage surveys</a></div></section>') + content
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
    return content, actions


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
    starters = ''.join(f'''<button type="button" class="starter-card" data-starter="{key}">
<span class="layout-sample" aria-hidden="true"></span>
<strong>{label}</strong><span>{description}</span></button>''' for key, label, description in (
        ('welcome', 'Welcome', 'Introduce your list'), ('newsletter', 'Newsletter', 'Share several updates'),
        ('announcement', 'Announcement', 'Highlight one next step'), ('product', 'Product launch', 'Introduce a product'),
        ('feedback', 'Customer feedback', 'Link to your feedback survey'), ('poll', 'Reader poll', 'Invite readers to vote'),
        ('event', 'Event invitation', 'Share the date and invite readers'), ('digest', 'Editorial digest', 'Curate recent stories'),
    ))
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
<div class="starter-grid">{starters}</div></div>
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


def campaign_log(context, campaign):
    events = context.get('logs', {}).get(campaign, ())
    counts = context.get('delivery', {}).get(campaign, ())
    explanations = {
        'held': 'Waiting for dispatch.',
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
value="{esc(row['sender'])}" required></label>'''
                revision += template_select(revisions, 'Revised template', row['template'])
                editor = form('/campaigns', session, revision, operation_button('revise', 'Save revised draft', 'primary'))
                if commercial:
                    draft.append(f'<details class="cd-pop"><summary class="button quiet">{views.icon("edit")}Revise draft</summary>'
                                 f'<div class="cd-panel cd-panel-wide"><p class="cd-panel-title">Revise draft</p>{editor}</div></details>')
                else:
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
                reason = f'{domain} is unverified. Use Revise draft to change the sender or verify the domain in Sending.'
            elif commercial and reason == 'Recipient consent missing':
                reason = 'Recipient consent missing. Check the audience in Contacts and record permission before sending.'
            scheduled += f'<small>{esc(reason)}</small>'
        elif integrated and row['state'] == 'scheduled':
            label = 'Automatic queueing armed' if row['id'] in schedules else 'Manual schedule'
            scheduled += f'<small>{label}</small>'
        if commercial:
            tools += draft
            tools.append(campaign_log(context, row['id']))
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
        state = row['state'].capitalize()
        if commercial:
            failures = sum(item['total'] for item in context.get('delivery', {}).get(row['id'], ())
                           if item['outcome'] == 'failed')
            events = context.get('logs', {}).get(row['id'], ())
            if failures:
                review_details += f'<small>{failures} failed</small>'
            elif events and events[0][1].endswith(' failed'):
                review_details += f'<small>{esc(events[0][1])}</small>'
        items.append((f'<strong>{esc(row["name"])}</strong>', audience, esc(row['subject']),
                      f'{esc(row["template_name"])} · v{row["revision"]}',
                      views.badge(state, CAMPAIGN_TONES.get(row['state'], 'neutral')) + review_details, scheduled, action))
    can_create = session.can_manage and revisions
    if items:
        columns = ('Campaign', 'Audience', 'Subject', 'Revision', 'State', 'Schedule')
        listing = table(columns if commercial else (*columns, 'Actions'), items, 'No campaigns.', inline_actions=commercial)
        content = f'<section class="panel">{listing}</section>' + ''.join(dialogs)
    elif revisions:
        action = open_button('create-campaign', 'Create campaign') if can_create else ''
        content = empty_state('megaphone', 'Create your first campaign',
                              'Choose a saved email and an audience, then review and schedule it. No campaigns yet.', action)
    else:
        action = (f'<a class="button primary" href="/templates/edit">{views.icon("layout")}Design an email</a>'
                  if session.can_manage else '')
        content = empty_state('megaphone', 'Design an email first',
                              'Create a <a href="/templates">template</a> to start a campaign.', action)
    actions = ''
    if can_create:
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
    if commercial and session.can_manage:
        content += f'<template id="campaign-zones">{esc(json.dumps(campaign_zones()))}</template>'
    return content, actions


CAMPAIGN_TONES = {'draft': 'neutral', 'scheduled': 'info', 'paused': 'warning', 'queued': 'good', 'simulated': 'good',
                  'cancelled': 'neutral', 'sent': 'good'}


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
        content = views.result_panel(result, commercial=commercial) + domain_panel + guide + records + key_panel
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
