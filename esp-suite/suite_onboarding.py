"""Commercial registration profile, optional setup questions and public notices."""

import json
import re
from urllib.parse import urlsplit

from views import esc, google_button, notice, password_inputs

VERSION = '2026-12-22.2'
CHANNELS = {'new': 'New to marketing', 'email': 'Email campaigns', 'social': 'Social media',
            'whatsapp': 'WhatsApp', 'sms': 'SMS', 'automation': 'Automations',
            'transactional': 'Transactional email', 'other': 'Something else'}
TOOLS = {'yes': 'Yes', 'first': 'This is my first tool', 'unsure': 'Unsure'}
GOALS = {'audience': 'Build my contact list', 'sales': 'Increase sales', 'brand': 'Design a branded template',
         'return': 'Reconnect with customers', 'connect': 'Connect an integration', 'send': 'Prepare my first email',
         'other': 'Describe another goal', 'explore': 'Explore the workspace'}

SCHEMA = """CREATE TABLE workspace_onboarding (
    tenant TEXT PRIMARY KEY REFERENCES v18_tenants(id), website TEXT, phone TEXT,
    policy_version TEXT NOT NULL, agreed_at INTEGER NOT NULL, email_updates INTEGER NOT NULL,
    phone_updates INTEGER NOT NULL, channels TEXT NOT NULL, current_tool TEXT, goal TEXT, goal_detail TEXT, company TEXT NOT NULL, contact_range TEXT, google_subject TEXT UNIQUE)"""

RANGES = ('No contacts yet', '1 to 500', '501 to 2,500', '2,501 to 10,000', '10,001 to 50,000', 'More than 50,000')
COMPANY = {'street':'Street address or PO box','line2':'Address line 2','city':'City','region':'State or region',
           'postcode':'Postal code','country':'Country','industry':'Industry','business_type':'Business type',
           'integrations':'Tools to connect'}

REQUIRED_ADDRESS = ('street', 'city', 'postcode', 'country')


def organization_details(form):
    if form.get('agreement') != VERSION:
        raise ValueError('Please read and accept the current Terms and Privacy Policy.')
    website = form.get('website', '').strip()
    if website:
        url = urlsplit(website)
        if len(website) > 200 or url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password:
            raise ValueError('Enter a full website address or leave it blank.')
    phone = form.get('phone', '').strip()
    if not phone:
        raise ValueError('Enter your phone number.')
    if not re.fullmatch(r'[+0-9][0-9 ().-]{5,30}', phone) or not 7 <= len(re.findall(r'[0-9]', phone)) <= 15:
        raise ValueError('Enter a phone number with 7 to 15 digits.')
    return website, phone


def validate_address(company):
    for key in REQUIRED_ADDRESS:
        if not company[key]:
            raise ValueError(f'{COMPANY[key]} is required.')
    if any(len(v) > 160 or (v and not v.isprintable()) for v in company.values()):
        raise ValueError('Use at most 160 characters per company field.')


def profile(form):
    website, phone = organization_details(form)
    tool, goal = form.get('current_tool', ''), form.get('goal', '')
    detail = form.get('goal_detail', '').strip() if goal == 'other' else ''
    if tool and tool not in TOOLS or goal and goal not in GOALS or len(detail) > 240:
        raise ValueError('Review your optional setup choices.')
    channels = [key for key in CHANNELS if form.get('channel_' + key) == 'yes']
    company = {k: form.get(k, '').strip() for k in COMPANY}
    validate_address(company)
    company['online_sales'] = form.get('online_sales') == 'yes'
    contact_range = form.get('contact_range', '')
    if contact_range and contact_range not in RANGES:
        raise ValueError('Choose an available contact range.')
    return (website, phone, VERSION, int(form.get('email_updates') == 'yes'),
            int(form.get('phone_updates') == 'yes'), json.dumps(channels), tool, goal, detail, json.dumps(company), contact_range)


def choices(options, kind, name, fields):
    items = []
    for key, label in options.items():
        field = name + key if kind == 'checkbox' else name
        value = 'yes' if kind == 'checkbox' else key
        checked = ' checked' if fields.get(field) == value else ''
        items.append(f'<label class="check-field"><input type="{kind}" name="{field}" value="{value}"{checked}> {label}</label>')
    return ''.join(items)


def registration(message, fields, plans, *, google=False, proof=None):
    def entry(key, title, attributes):
        return f'<label>{title}<input name="{key}" {attributes} value="{esc(fields.get(key, ""))}"></label>'
    def company_field(key, label):
        attributes = 'maxlength="160"'
        if key in REQUIRED_ADDRESS:
            attributes += r' required pattern=".*\S.*"'
            label += ' (required)'
        return entry(key, label, attributes)
    def button(action, label):
        return f'<button type="button" data-action="{action}" hidden>{label}</button>'
    def heading(text):
        return f'<h2 tabindex="-1">{text}</h2>'
    google_link = google_button(first=True) if google else ''
    if not fields.get('email'):
        return f"""<section class="login panel"><h1>Create a workspace</h1>{notice(message)}{google_link}
<form method="post" action="/signup/code"><label>Work email<input type="email" name="email" required autocomplete="email"></label>
<button class="primary">Send verification code</button></form><p>Already registered? <a href="/login">Sign in</a></p></section>"""
    verification = '' if proof and proof['authoritative'] else '<label>Email verification code<input name="verification_code" maxlength="32" required autocomplete="one-time-code"></label>'
    plan_choices = ''.join(f'<label class="panel plan-card"><input type="radio" name="plan_interest" '
                           f'value="{esc(p["id"])}" {"checked" if p["id"] == fields.get("plan_interest", "free") else ""}>'
                           f'<strong>{esc(p["name"])}</strong> &middot; &#8377;{p["monthly"]/100:,.2f} per month'
                           f'<br>{p["recipients"]:,} recipients per 30 days<br>{esc(p["description"])}</label>' for p in plans if p['id']=='free' or p['monthly']>0)
    return f"""<section class="panel form-panel workspace-setup">
<header class="setup-header"><h1>Create your workspace</h1>
<div id="setup-meter" hidden><span id="setup-step"></span><progress aria-label="Workspace setup progress" max="7" value="1"></progress></div></header>
{notice(message)}
<form method="post" action="/signup" id="workspace-onboarding">
<fieldset>{heading('Your organization')}
<div class="setup-fields">
{entry('first_name','First name','required maxlength="40" autocomplete="given-name"')}
{entry('last_name','Last name','maxlength="39" autocomplete="family-name"')}
{entry('name','Organization name (optional)','maxlength="120" autocomplete="organization"')}
{entry('website','Website (optional)','type="url" maxlength="200" autocomplete="url"')}
{entry('phone','Phone number (required)','required type="tel" maxlength="31" autocomplete="tel"')}
{entry('email','Email address','type="email" required readonly autocomplete="email"')}
</div>
<a class="setup-account-link" href="{'/auth/google' if proof else '/signup'}">{'Choose another Google account' if proof else 'Change email or request a new code'}</a>
{verification}
<div class="setup-consent"><label class="check-field"><input type="checkbox" name="agreement" value="{VERSION}" required><span>I agree to the
<a href="/terms" target="_blank" rel="noopener">Terms and Conditions</a> and acknowledge the
<a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a>.</span></label>
<label class="check-field"><input type="checkbox" name="email_updates" value="yes"> Email me product updates (optional)</label>
<label class="check-field"><input type="checkbox" name="phone_updates" value="yes"> Contact me by phone or text about products (optional)</label></div>
<p id="setup-check-error" role="alert" hidden></p>
{button('next','Next')}</fieldset>
<fieldset>{heading('Your marketing channels')}<p>Select any channels you plan to use.</p>
<div class="setup-options">{choices(CHANNELS,'checkbox','channel_',fields)}</div>
<fieldset class="setup-subgroup"><legend>Are you using another marketing tool?</legend><div class="setup-options">{choices(TOOLS,'radio','current_tool',fields)}</div></fieldset>
{button('back','Back')} {button('next','Next')} {button('skip','Skip')}</fieldset>
<fieldset>{heading('Choose your first goal')}<p>Choose one goal, or skip this step.</p>
<div class="setup-options">{choices(GOALS,'radio','goal',fields)}</div>
{entry('goal_detail','Another goal (optional)','maxlength="240"')}
{button('back','Back')} {button('next','Next')} {button('skip','Skip')}</fieldset>
<fieldset>{heading('Company details and brand preview')}
<aside><img id="brand-icon" width="64" height="64" alt="Website icon" referrerpolicy="no-referrer" hidden>
<strong id="brand-name"></strong></aside>
<div class="setup-fields">{''.join(company_field(k, label) for k,label in COMPANY.items())}</div>
<label class="check-field"><input type="checkbox" name="online_sales" value="yes"> We sell online</label>
{button('back','Back')} {button('next','Next')}</fieldset>
<fieldset>{heading('How large is your email audience?')}
<label>Estimated number of contacts<select name="contact_range"><option value="">Choose a range</option>
{''.join(f'<option {"selected" if fields.get("contact_range") == label else ""}>{label}</option>' for label in RANGES)}</select></label>
{button('back','Back')} {button('next','Next')} {button('skip','Do this later')}</fieldset>
<fieldset>{heading('Choose a starting plan')}<p>You can change your choice in Billing. Paid checkout is a separate step after sign-in.</p>
<div class="setup-plans">{plan_choices}</div>{button('back','Back')} {button('next','Continue to password')}</fieldset>
<fieldset>{heading('Set your workspace password')}
<p>Choose a password of 15 to 128 characters. Next, connect your authenticator app.</p>
<div class="setup-fields">{password_inputs(confirm=True)}</div>
{button('back','Back')} <button class="primary" type="submit">Continue to two-step setup</button></fieldset>
<p role="status" id="setup-progress" hidden>Preparing your workspace and saving your choices?</p></form></section>"""


def policy(path):
    if path == '/terms':
        title = 'Terms and Conditions'
        sections = [('Using a workspace', 'MS Sketch ESP provides workspace tools for managing contacts, designing messages and administering subscriptions. By creating an account you confirm you can act for yourself or the organization you name. Keep your sign-in details private and maintain accurate account information.'),
                    ('Permission to send', 'Only submit contacts and content you are authorized to use. Keep evidence of permission, identify the sender accurately, and honor opt-outs and suppression lists. Spam, impersonation, purchased mailing lists and misuse of other workspaces are prohibited. We may hold or suspend activity to investigate abuse.'),
                    ('Commercial email', 'Use accurate sender details and subject lines. Identify marketing messages as advertising where required, include a valid physical postal address and a clear unsubscribe option, and honor opt-outs. ESP requires recorded recipient permission. Signing up for a workspace does not grant permission to contact other people.'),
                    ('Indian recipients and telecom channels', 'Use personal data only for a disclosed and permitted purpose and respect withdrawal of consent. Separate sender, header, template and consent requirements can apply to Indian commercial SMS and voice campaigns. Email workspace activation does not authorize those channels.'),
                    ('Subscriptions and sending', 'Review the price, currency, billing interval and recurring authorization before checkout. Registration alone creates no charge. Workspace access follows account setup. Paid email sending eligibility is checked automatically. Delivery also requires recipient permission, content review where applicable, and an enabled delivery route. Manage your subscription in Billing.'),
                    ('Account questions', 'Contact the operator at bala@mssketch.com for account, cancellation, billing disputes or closure requests. Applicable mandatory consumer rights continue to apply.')]
    else:
        title = 'Privacy Policy'
        sections = [('Who handles your information', 'MS Sketch operates this email workspace. Contact bala@mssketch.com about privacy, access, correction, export, deletion or withdrawing marketing permission. We may need to verify the requester before acting.'),
                    ('Information and purposes', 'We use your name, email, organization details and sign-in records to verify your mailbox, secure your account and provide the service. A phone number and company mailing address are required to register. Optional website, audience range and marketing answers describe your organization and setup preferences. To preview a brand icon, your browser submits the website hostname to Google?s favicon service, which also receives the browser IP address. We record the policy version, agreement time and optional marketing choices. You can register without choosing either marketing option.'),
                    ('Service providers', 'If you use Google sign-in, we receive your Google account identifier, verified email and basic profile to register or authenticate your workspace. Hosting, backup and email providers process information needed to operate the workspace. If you subscribe, Razorpay handles payment authorization and provides subscription, payment and invoice references used to manage access and billing. Workspace administrators can manage the data entered in their organization. Hosted surveys store the choice and a survey-specific digest of a browser cookie to limit duplicate responses. Survey owners see answer totals.'),
                    ('Storage and choices', 'We retain account information while providing the service and as needed for billing, dispute resolution, suppression and abuse prevention. Backup copies may persist during backup rotation. Contact us about specific retention periods, processing locations or requests under applicable law. You may also contact your applicable privacy regulator.')]
    return title, '<article class="panel form-panel"><h1>'+title+'</h1><p>Effective December 22, 2026</p>'+''.join('<h2>'+h+'</h2><p>'+p+'</p>' for h,p in sections)+'<p><a href="/signup">Return to registration</a></p></article>'
