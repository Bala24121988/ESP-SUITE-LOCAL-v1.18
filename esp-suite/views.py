"""Server-rendered views for the local Super Admin console."""

from datetime import datetime, timezone
from hashlib import sha256
from html import escape
from pathlib import Path
import time
from urllib.parse import quote, urlencode

from billing import plan_display_name
from model import QUEUE_STATES


STATIC = Path(__file__).resolve().parent / 'static'
_ASSET_VERSIONS = {}


def content_version(body):
    """Return the short content hash used for static asset URLs and ETags."""
    return sha256(body).hexdigest()[:16]


def asset_version(path):
    """Return the content version for a static file, recomputed only when the file changes."""
    stat = path.stat()
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _ASSET_VERSIONS.get(path)
    if cached is None or cached[0] != key:
        cached = (key, content_version(path.read_bytes()))
        _ASSET_VERSIONS[path] = cached
    return cached[1]


NAVIGATION = (('/', 'Overview'), ('/tenants', 'Tenants'), ('/queue', 'Queue'), ('/abuse', 'Suppression'),
              ('/billing', 'Billing'), ('/audit', 'Audit'))
# One stroke icon set (24 px grid, inherits currentColor). Inline SVG keeps the strict CSP intact.
ICONS = {
    'plus': '<path d="M12 5v14M5 12h14"/>',
    'x': '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    'upload': '<path d="M12 15V4.5M7.5 9 12 4.5 16.5 9"/><path d="M4.5 14.5V19a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1v-4.5"/>',
    'download': '<path d="M12 4.5V15M7.5 10.5 12 15l4.5-4.5"/><path d="M4.5 14.5V19a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1v-4.5"/>',
    'grid': '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>',
    'building': '<rect x="4.5" y="3" width="15" height="18" rx="1.5"/><path d="M9 7.5h1.5M13.5 7.5H15M9 11.5h1.5M13.5 11.5H15M10 21v-4h4v4"/>',
    'inbox': '<path d="M3.5 13.5h5l1.5 2.5h4l1.5-2.5h5"/><path d="M6 5h12l2.5 8.5V19a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1v-5.5z"/>',
    'users': '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.6-3.5 3.2-5.5 6.5-5.5s5.9 2 6.5 5.5M16 4.7a3.5 3.5 0 0 1 0 6.6M18 14.8c1.9.7 3.1 2.5 3.5 5.2"/>',
    'form': '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 3.5h6v2H9zM8.5 10h7M8.5 13.5h7M8.5 17h4"/>',
    'team': '<circle cx="10" cy="8" r="4"/><path d="M3 20.5c.7-3.8 3.5-6 7-6 1.4 0 2.7.3 3.7 1M15 18l2 2 4-4"/>',
    'layout': '<rect x="3.5" y="3.5" width="17" height="17" rx="2"/><path d="M3.5 9h17M9.5 9v11.5"/>',
    'megaphone': '<path d="M4 9.5h3.5L15 5v14l-7.5-4.5H4a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1zM7.5 14.5l1.2 5h2.6l-1-4M18.5 9.5a3.5 3.5 0 0 1 0 5"/>',
    'workflow': '<circle cx="6" cy="6" r="2.2"/><circle cx="6" cy="18" r="2.2"/><circle cx="18" cy="6" r="2.2"/><path d="M6 8.2v7.6M18 8.2V10a4 4 0 0 1-4 4H8.2"/>',
    'send': '<path d="m21 3-10 10M21 3l-6.5 18-3.5-8-8-3.5z"/>',
    'mail': '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3.5 6.5 8.5 6.5 8.5-6.5"/>',
    'chat': '<path d="M4.5 4.5h15a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H9l-4.5 3.5v-14.5a1 1 0 0 1 0-1z"/>',
    'list': '<path d="M9 6h11.5M9 12h11.5M9 18h11.5"/><circle cx="4.5" cy="6" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="18" r="1"/>',
    'ban': '<circle cx="12" cy="12" r="8.5"/><path d="m6 6 12 12"/>',
    'chart': '<path d="M3.5 20.5h17M7 17v-5M12 17V6.5M17 17v-8"/>',
    'card': '<rect x="2.5" y="5" width="19" height="14" rx="2"/><path d="M2.5 10h19M6.5 15h4"/>',
    'tag': '<path d="M3.5 12.5V4.5a1 1 0 0 1 1-1h8l8.5 8.5-9 9z"/><circle cx="8" cy="8" r="1.3"/>',
    'edit': '<path d="M4 20h4.5L19 9.5a2.1 2.1 0 0 0-3-3L5.5 17 4 20Z"/><path d="m14.5 8 1.5 1.5"/>',
    'history': '<path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1L3.5 8.5"/><path d="M3.5 3.5v5h5M12 7.5V12l3 2"/>',
    'code': '<path d="m8.5 7-5 5 5 5M15.5 7l5 5-5 5"/>',
    'link': '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    'copy': '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5v-2a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2"/>',
    'trash': '<path d="M4.5 7h15M9.5 7V5a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v2M6.5 7l1 12a1 1 0 0 0 1 1h7a1 1 0 0 0 1-1l1-12"/>',
    'chevron-down': '<path d="m6.5 9.5 5.5 5.5 5.5-5.5"/>',
    'chevron-right': '<path d="m9.5 6.5 5.5 5.5-5.5 5.5"/>',
    'search': '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/>',
    'filter': '<path d="M4 5.5h16l-6.2 7.3V19l-3.6-1.8v-4.4Z"/>',
    'shield': '<path d="M12 3.5 19 6v5.5c0 4.3-2.9 7.6-7 9-4.1-1.4-7-4.7-7-9V6Z"/><path d="m9 12 2.2 2.2L15.5 10"/>',
    'more': '<circle cx="5.5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18.5" cy="12" r="1.2"/>',
    'eye': '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="3"/>',
    'sparkle': '<path d="M12 3.5 13.8 10 20.5 12l-6.7 2L12 20.5 10.2 14 3.5 12l6.7-2Z"/>',
    'cloud-upload': '<path d="M7 18.5a4.5 4.5 0 0 1-.6-9 6 6 0 0 1 11.5 1.5 3.75 3.75 0 0 1-.4 7.5"/><path d="M12 20v-8M9 14.5l3-3 3 3"/>',
    'pencil-ruler': '<path d="M4 20h4.5L19 9.5a2.1 2.1 0 0 0-3-3L5.5 17 4 20Z"/>',
    'user': '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="10" r="3"/><path d="M6.5 18.2c1.3-1.9 3.2-2.9 5.5-2.9s4.2 1 5.5 2.9"/>',
    'key': '<circle cx="8" cy="15" r="4"/><path d="m11 12 8.5-8.5M16.5 6.5l2.5 2.5M14 9l2 2"/>',
    'check-circle': '<circle cx="12" cy="12" r="8.5"/><path d="m8 12.2 2.8 2.8L16 9.5"/>',
    'pause': '<circle cx="12" cy="12" r="8.5"/><path d="M10 9v6M14 9v6"/>',
    'clock': '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    'calendar': '<rect x="3.5" y="5" width="17" height="15.5" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
    'file': '<path d="M14 3.5H6.5a1 1 0 0 0-1 1v15a1 1 0 0 0 1 1h11a1 1 0 0 0 1-1V8z"/><path d="M14 3.5V8h4.5"/>',
    'play': '<circle cx="12" cy="12" r="8.5"/><path d="m10 8.5 5.5 3.5-5.5 3.5z"/>',
    'activity': '<path d="M3 12h4l2.5-7 5 14 2.5-7h4"/>',
    'receipt': '<path d="M6 3.5h12v17l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 11.5h6"/>',
    'alert': '<path d="M12 3.5 21 19.5H3z"/><path d="M12 10v4M12 16.8v.2"/>',
    'info': '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 7.8v.2"/>',
    'menu': '<path d="M4 7h16M4 12h16M4 17h16"/>',
    'circle': '<circle cx="12" cy="12" r="8.5"/>',
    'undo': '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    'redo': '<path d="m15 14 5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>',
    'check': '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
}
NAV_ICONS = {
    '/': 'grid', '/tenants': 'building', '/pilot': 'inbox', '/contacts': 'users', '/forms': 'form', '/team': 'team',
    '/templates': 'layout', '/campaigns': 'megaphone', '/automation': 'workflow', '/sending': 'send',
    '/messages': 'mail', '/channels': 'chat', '/queue': 'list', '/abuse': 'ban', '/analytics': 'chart',
    '/billing': 'card', '/client-plans': 'tag', '/audit': 'history', '/developers': 'code',
    '/account': 'user', '/access': 'key',
}
# Metric icons follow the meaning of the figure, not its position in the row.
OUTCOME_TONES = {'delivered': 'good', 'accepted': 'info', 'held': 'warning', 'reserved': 'warning',
                 'unknown': 'warning', 'failed': 'danger', 'bounced': 'danger', 'cancelled': 'neutral'}
INVOICE_TONES = {'paid': 'good', 'open': 'warning', 'void': 'neutral', 'refunded': 'info'}
METRIC_ICONS = {
    'Tenants': 'building', 'Active tenants': 'activity', 'Delivered': 'check-circle', 'Held': 'pause',
    'Draft campaigns': 'file', 'Queued campaigns': 'clock', 'Simulated campaigns': 'play',
    'Scheduled campaigns': 'calendar', 'Eligible contacts': 'users', 'Contacts': 'users',
    'Eligible recipients': 'check-circle', 'Open invoices': 'receipt', 'Simulated payments': 'card',
}
# Operations that remove access, stop work or cannot be undone. They render as a two-step
# disclosure so a single stray click never submits them. Works without JavaScript under the CSP.
CONFIRMATIONS = {
    'server-restart': 'This service restarts now. Requests it is handling are interrupted for a few seconds.',
    'server-start': 'This starts the unit now. Timer jobs run once immediately.',
    'domain-disable': 'Messages from this domain will stop being admitted.',
    'domain-delete': 'Remove this domain from ESP and cancel its verification challenge. '
                     'DNS records at your provider will remain in place. Adding the domain again requires verification.',
    'credential-revoke': 'Requests using this key will be rejected. This cannot be undone.',
    'credential-rotate': 'The current secret stops working and a new one is shown once.',
    'cancel': 'The held item is cancelled and will not be sent.',
    'subscription-cancel': "The tenant's subscription will be cancelled.",
    'cancel-subscription': 'Your subscription will be cancelled.',
    'staff-suspend': 'The account is signed out and cannot sign in until restored.',
    'staff-reset': 'Current credentials and authenticator enrollment stop working.',
    'suspend': 'Access is suspended until it is restored.',
    'decline': 'The registration request is declined.',
    'revoke': 'The invitation can no longer be used.',
    'customer-owner-reset': 'The owner must use newly issued credentials to sign in.',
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
          'workspace_access_reset': 'Customer owner access reset', 'workspace_requested': 'Workspace requested', 'workspace_signed_up': 'Workspace signed up', 'suite_message_held': 'Message held',
          'suite_schedule_blocked': 'Scheduled campaign blocked',
          'suite_lab_attempt': 'Local delivery rehearsal', 'postal_delivery': 'Delivery confirmed',
          'preview-campaign-scheduled': 'Campaign scheduled', 'preview-campaign-paused': 'Campaign paused',
          'preview-campaign-cancelled': 'Campaign cancelled', 'customer-campaign-processed': 'Campaign processed', 'recipient_suppression': 'Recipient suppressed',
          'demo_subscription_assign': 'Plan assigned', 'demo_subscription_cancel': 'Subscription cancelled',
          'demo_invoice_issue': 'Invoice issued', 'demo_payment_record': 'Test payment recorded',
          'suite_checkout_started': 'Sandbox checkout opened', 'suite_checkout_confirmed': 'Sandbox checkout confirmed',
          'domain-challenge': 'Domain challenge created',
          'domain-verify': 'Domain verified', 'domain-disable': 'Domain disabled',
          'domain-delete': 'Domain deleted',
          'credential_create': 'Credential issued', 'credential-activate': 'Credential activated',
          'credential-revoke': 'Credential revoked', 'credential-rotate': 'Credential rotated',
          'suite_ai_credit_grant': 'AI credits granted'}


def esc(value):
    return escape(str(value), quote=True)


def icon(name, css='icon'):
    return (f'<svg class="{css}" viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
            f'{ICONS.get(name, ICONS["circle"])}</svg>')


def event_label(action):
    label = action.replace('_', ' ').replace('-', ' ').removeprefix('suite ').removeprefix('preview ')
    return EVENTS.get(action) or label.replace('pilot ', 'organization ').capitalize()


def metric_cards(items):
    cards = []
    for label, value, *rest in items:
        shown = f'{value:,}' if isinstance(value, int) else esc(value)
        cards.append(f'''<div class="metric panel"><span class="metric-icon">{icon(rest[0] if rest else METRIC_ICONS.get(label, 'circle'))}</span>
<span class="metric-label">{esc(label)}</span><strong>{shown}</strong></div>''')
    return ''.join(cards)


def badge(text, tone='neutral'):
    return f'<span class="badge {tone}">{esc(text)}</span>'


def shell(title, content, *, active=None, session=None, menu=None, product="Super Admin", roles=("Admin", "Auditor"),
          script=None, compact_navigation=False, delivery='Delivery held'):
    paths = NAVIGATION + (('/account', 'Account'),)
    if session and session.can_manage:
        paths += (('/access', 'Access'),)
    if menu is not None:
        paths = menu
    commercial = getattr(session, 'commercial', False)
    if commercial:
        paths = tuple((path, label) for path, label in paths if path not in ('/channels', '/forms'))
        if product == 'Super Admin':
            paths = tuple((path, label) for path, label in paths if path != '/billing')
            if not any(path == '/client-plans' for path, _ in paths):
                paths += (('/client-plans', 'Plan catalog'),)
    if session and session.enrollment_only:
        paths = (('/account', 'Account'),)
    groups = (
        ('Workspace', {'/', '/tenants', '/pilot', '/contacts', '/forms', '/surveys', '/team'}),
        ('Communications', {'/templates', '/campaigns', '/automation', '/sending', '/messages', '/channels', '/queue', '/abuse'}),
        ('Management', {'/analytics', '/billing', '/client-plans', '/audit', '/developers', '/account', '/access'}),
    )
    navigation = []
    if active is not None:
        for group, members in groups:
            links = ''.join(f'<a href="{path}" title="{esc(label)}"{(" aria-current=page" if path == active else "")}>'
                            f'{icon(NAV_ICONS.get(path, "circle"), "icon nav-icon")}<span class="nav-label">{esc(label)}</span></a>'
                            for path, label in paths if path in members)
            if links:
                navigation.append(f'<div class="nav-group"><p>{group}</p>{links}</div>')
    role = roles[0] if session and session.role == 'admin' else roles[1]
    sign_out = (f'<form class="account" method="post" action="/logout">{token(session.csrf)}'
                f'<span class="account-role">{icon("user")}<span>{esc(role)}</span></span>'
                f'<button class="quiet">Sign out</button></form>') if session else ''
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
    mobile_nav = (f'<details class="mobile-nav"><summary>{icon("menu")}Menu <span>{esc(title)}</span></summary>'
                  f'<nav aria-label="Main navigation">{nav_links}</nav></details>') if nav_links else ''
    topbar = ''
    if nav_links:
        delivery_badge = '' if commercial else (
            '<span class="delivery-state" title="Messages are stored locally and are not handed to a mail provider">'
            f'{esc(delivery)}</span>')
        topbar = f'''<div class="workspace-topbar"><div class="workspace-topbar-inner">
<nav class="workspace-location" aria-label="Breadcrumb"><ol><li><a href="/">{esc(product)}</a></li>
<li><span aria-current="page">{esc(title)}</span></li></ol></nav>
{delivery_badge}</div></div>'''
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} · MS Sketch {esc(product)}</title><link rel="stylesheet" href="/static/admin.css?v={asset_version(STATIC / 'admin.css')}">{javascript}</head>
<body class="{application.strip()}"><a class="skip" href="#main" tabindex="0">Skip to content</a>
<header class="bar"><div class="bar-inner">
<a class="wordmark" href="/" aria-label="MS Sketch {esc(product)} home">{BRAND_MARK}<span class="workspace-name">{BRAND_WORD}<small>{esc(product)}</small></span></a>
{navigation_toggle}{desktop_nav}{mobile_nav}
{sign_out}</div></header>
<div class="workspace-content">{topbar}<main id="main">{content}</main></div>
</body></html>'''


# MS Sketch logo: the red and charcoal squares drawn inline, so no image route or CSP change is needed.
BRAND_MARK = ('<svg class="brand-mark" viewBox="0 0 300 300" aria-hidden="true" focusable="false"><defs>'
              '<linearGradient id="msk-red" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#c8001f"/>'
              '<stop offset="1" stop-color="#ff1430"/></linearGradient>'
              '<linearGradient id="msk-ink" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3b3b40"/>'
              '<stop offset="1" stop-color="#0b0b0d"/></linearGradient></defs>'
              '<rect class="mark-red" x="103" y="8" width="189" height="189" fill="url(#msk-red)"/>'
              '<path class="mark-ink" d="M8 102H197V292H103V197H8Z" fill="url(#msk-ink)"/></svg>')
BRAND_WORD = '<span class="brand-word">ms<i>/</i>sketch<b>.</b></span>'


def token(value):
    return f'<input type="hidden" name="csrf" value="{esc(value)}">'


NOTICE_TONES = {'error': ('alert', 'alert'), 'warning': ('status', 'alert'),
                'success': ('status', 'check-circle'), 'info': ('status', 'info')}


def notice(value, tone='error'):
    """Inline feedback. Handlers render it for rejected requests, so the default tone is error."""
    if not value:
        return ''
    role, symbol = NOTICE_TONES[tone]
    return f'<p class="notice {tone}" role="{role}">{icon(symbol)}<span>{esc(value)}</span></p>'


def sign_in_panel(content):
    return f'''<div class="sign-in-layout"><section class="login panel sign-in-form">{content}</section>
<div class="sign-in-art" aria-hidden="true"><div class="mail-illustration">
<i></i><i></i><i></i><span class="mail-envelope"></span><span class="mail-spark">✦</span>
</div></div></div>'''


def login_step(attempt, *, factor=False, error='', layout=shell, remember=False):
    if factor:
        title, action, button = 'Verify your sign-in', '/login/authenticator', 'Verify and sign in'
        field = '''<label for="factor">Authenticator or recovery code</label>
<input id="factor" name="factor" type="text" autocomplete="one-time-code" maxlength="24" required autofocus>
<p class="muted">Enter the current code from your authenticator app or a one-time recovery code.</p>'''
        if remember:
            field += '<label class="consent-choice"><input type="checkbox" name="remember_browser" value="yes"> Remember this browser for 30 days</label>'
    else:
        title, action, button = 'Enter your password', '/login/password', 'Sign in'
        field = f'''<input class="sr-only" type="email" name="username" value="{esc(attempt.email)}"
autocomplete="username" aria-label="Work email" tabindex="-1" readonly>
<label for="password">Password</label>
<input id="password" name="password" type="password" autocomplete="current-password" maxlength="128" required autofocus>'''
    return layout(title, sign_in_panel(f'''<h1>{title}</h1><p class="muted">{esc(attempt.email)}</p>
{notice(error)}<form method="post" action="{action}">{token(attempt.csrf)}{field}
<button class="primary">{button}</button></form><p><a href="/login">Use a different email</a></p>'''))


def login(error='', *, layout=shell, signup=False, pilot=False, password_auth=False, commercial=False, open_signup=False, google=False):
    if pilot:
        invitation = 'Have an invitation?' if commercial else 'Have a pilot invitation?'
        link = (f'<p class="pilot-signup-link">{invitation} <a href="/request-workspace">Register your organization</a></p>'
                '<p><a href="/plans">Compare plans</a></p>')
        if open_signup:
            link = ('<p class="pilot-signup-link">New to MS Sketch? <a href="/signup">Create a workspace</a></p>'
                    '<p><a href="/plans">Compare plans</a></p>')
        if google:
            link = google_button() + link
        help_text = 'Enter the access code you saved when registering.'
    else:
        link = '<p><a href="/request-workspace">Request a workspace</a></p>' if signup else ''
        help_text = 'Enter the access code issued for this workspace.'
    fields = ('''<label for="code">Access code</label>
<input id="code" name="code" type="password" required autocomplete="off" maxlength="128">''')
    if password_auth:
        heading = 'Existing customer sign-in' if open_signup else 'Sign in'
        return layout('Sign in', sign_in_panel(f'''<h1>{heading}</h1>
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


GOOGLE_MARK = ('<svg class="google-mark" viewBox="0 0 48 48" aria-hidden="true" focusable="false">'
               '<path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/>'
               '<path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/>'
               '<path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/>'
               '<path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/></svg>')


def google_button(first=False):
    """Google-branded sign-in link with an "or" divider on the side facing the email form.
    The logo is inline SVG because img-src is 'self'."""
    divider = '<p class="auth-divider"><span>or</span></p>'
    button = f'<p><a class="button google-button" href="/auth/google">{GOOGLE_MARK}Continue with Google</a></p>'
    return button + divider if first else divider + button


def date(value):
    moment = datetime.fromtimestamp(value, timezone.utc)
    return f'<time datetime="{moment.isoformat(timespec="minutes")}">{moment.strftime("%d %b %Y, %H:%M UTC")}</time>'


def empty_row(columns, text):
    return f'<tr><td class="table-empty" colspan="{columns}">{esc(text)}</td></tr>'


def activity_rows(activity):
    return ''.join(f'''<tr><td>{esc(event_label(row['action']))}</td>
<td>{esc(row['name'])}</td><td class="nowrap">{date(row['ts'])}</td></tr>''' for row in activity) or empty_row(3, 'No activity recorded.')


def tenant_rows(tenants):
    items = []
    for row in tenants:
        tenant = quote(row['id'], safe='')
        state = badge('Active', 'good') if row['active'] else badge('Inactive')
        domain = esc(row['domain']) if row['domain'] else '<span class="muted">No domain</span>'
        check = (badge('Verified', 'good') if row['verified'] else badge('Unverified', 'warning')) if row['domain'] else ''
        items.append(f'''<tr><th scope="row"><a href="/tenants/{tenant}">{esc(row['name'])}</a></th>
<td>{state}</td><td><span class="cell-pair">{domain}{check}</span></td>
<td class="numeric">{row['used']:,} <span class="muted">/ {row['daily']:,}</span></td></tr>''')
    return ''.join(items) or empty_row(4, 'No matching tenants.')


def table_region(label, *, stack=False):
    css = 'table-scroll stack-on-phone' if stack else 'table-scroll'
    return f'<div class="{css}" role="region" aria-label="{esc(label)}" tabindex="0">'


def tenant_table(tenants):
    return f'''{table_region('Tenants')}<table><thead><tr><th scope="col">Tenant</th><th scope="col">Status</th>
<th scope="col">Sending domain</th><th scope="col" class="numeric">Recipients in 24 hours / daily limit</th></tr></thead>
<tbody>{tenant_rows(tenants)}</tbody></table></div>'''


def audit_table(activity):
    return f'''{table_region('Tenant activity')}<table><thead><tr><th scope="col">Action</th><th scope="col">Tenant</th>
<th scope="col">Recorded</th></tr></thead><tbody>{activity_rows(activity)}</tbody></table></div>'''


def waited(stamp):
    """Plain duration since a timestamp for operator notes: 25 min, 3 h, 2 days."""
    if not stamp:
        return 'unknown'
    minutes = max(0, int(time.time() - stamp) // 60)
    if minutes < 60:
        return f'{minutes} min'
    if minutes < 48 * 60:
        return f'{minutes // 60} h'
    return f'{minutes // 1440} days'


SERVER_TONES = {'ok': 'good', 'busy': 'info', 'attention': 'danger', 'missing': 'warning'}


def server_section(rows, session, *, compact=False, groups=(), message=''):
    """ESP server health with allow-listed Start and Restart buttons. compact shows only the delivery pipeline."""
    head = (f'<div class="panel-head"><div><h2>{icon("activity")}ESP server</h2>'
            '<p class="muted">Live status of the services that deliver email.</p></div>'
            + ('<a href="/server">Open ESP server</a>' if compact else '<a href="/server">Refresh status</a>') + '</div>')
    if rows is None:
        return (f'<section class="panel server-panel" id="esp-server">{head}<p class="server-unavailable">{icon("alert")}'
                '<span>Server status is not available from this process. On the VPS, check <code>systemctl list-units \'esp-*\'</code>. '
                'Controls appear here once the workspace service can reach systemd.</span></p></section>')
    problems = [row for row in rows if row['critical'] and row['state'] in ('attention', 'missing')]
    alert = ''
    if problems:
        names = ', '.join(esc(row['label']) for row in problems[:4]) + (' and more' if len(problems) > 4 else '')
        alert = (f'<div class="notice warning" role="alert">{icon("alert")}<span><strong>{len(problems)} delivery '
                 f'{"service needs" if len(problems) == 1 else "services need"} attention:</strong> {names}. '
                 'Start or restart them below; messages wait safely until the pipeline is healthy.</span></div>')
    sections = []
    for key, title in groups:
        if compact and key != 'pipeline':
            continue
        items = []
        for row in (row for row in rows if row['group'] == key):
            buttons = ''
            if session.can_manage and row['state'] != 'missing':
                for action in row['actions']:
                    label = {'restart': 'Restart', 'start': 'Run now' if row['unit'].endswith('.service') else 'Start'}[action]
                    if row['state'] == 'ok' and action == 'start' and row['unit'].endswith('.timer'):
                        continue
                    buttons += (f'<form class="operation" method="post" action="/server">{token(session.csrf)}'
                                f'<input type="hidden" name="unit" value="{esc(row["unit"])}">'
                                f'{operation_button("server-" + action, label)}</form>')
            items.append(f'<li class="server-unit is-{row["state"]}"><span class="server-dot" aria-hidden="true"></span>'
                         f'<div class="server-unit-main"><strong>{esc(row["label"])}</strong><small>{esc(row["purpose"])}</small>'
                         f'<code>{esc(row["unit"])}</code></div><div class="server-unit-state">{badge(esc(row["text"]), SERVER_TONES[row["state"]])}'
                         + (f'<small>since {esc(row["since"])}</small>' if row['since'] and row['state'] != 'missing' else '')
                         + f'</div><div class="server-unit-actions">{buttons}</div></li>')
        if items:
            sections.append(f'<div class="server-group"><h3>{esc(title)}</h3><ul class="server-units">{"".join(items)}</ul></div>')
    return (f'<section class="panel server-panel" id="esp-server">{head}{notice(message)}{alert}{"".join(sections)}'
            '<p class="server-foot muted">Only these services can be started or restarted here, and every action is recorded in the audit log. '
            'Stopping services, rebooting and other server changes stay on the VPS.</p></section>')


def overview(data, session, *, menu=None, pilot=False, commercial=False, awaiting=0, server=None, server_groups=()):
    stats, tenants, activity, queue = data
    review = ''
    if awaiting:
        noun = 'organization is' if awaiting == 1 else 'organizations are'
        review = (f'<div class="notice info" role="status">{icon("inbox")}<span>{awaiting:,} {noun} awaiting approval. '
                  f'<a href="/pilot">Review registrations</a></span></div>')
    stalled = stats['stalled'] if 'stalled' in stats.keys() else 0
    if commercial and stalled:
        noun = 'message has' if stalled == 1 else 'messages have'
        review += (f'<div class="notice warning" role="alert">{icon("alert")}<span><strong>Delivery is stalled.</strong> '
                   f'{stalled:,} {noun} waited more than 15 minutes for the delivery service; the oldest has waited {waited(stats["oldest_held"])}. '
                   'Customers see their campaigns as delayed. On the server, check '
                   '<code>journalctl -u esp-campaign-bridge.service</code> and the transport edge. '
                   '<a href="/queue?state=held">Open held messages</a></span></div>')
    numbers = (('Tenants', stats['tenants']), ('Active tenants', stats['active']),
               ('Delivered', stats['delivered']), ('Held', stats['held']))
    cards = metric_cards(numbers)
    add = '<a class="button primary" href="/tenants?create=1">Create tenant</a>' if session.can_manage else ''
    if pilot:
        label = 'Organization registrations' if commercial else 'Pilot registrations'
        add = f'<a class="button primary" href="/pilot">{label}</a>'

    def health(label, value, attention):
        flag = badge('Needs review', 'warning') if value and attention else ''
        return f'<div><dt>{label}</dt><dd>{flag}<span>{value:,}</span></dd></div>'
    return shell('Overview', f'''<div class="page-title"><div><h1>Platform overview</h1>
<p class="muted">Monitor tenants, review activity, and manage the delivery queue.</p></div>{add}</div>{review}
<section class="metrics" aria-label="Platform totals">{cards}</section>
<section class="panel"><div class="panel-head"><h2>Tenants</h2><a href="/tenants">View all tenants</a></div>{tenant_table(tenants[:5])}</section>
<div class="lower"><section class="panel"><div class="panel-head"><h2>Recent audit activity</h2><a href="/audit">View audit log</a></div>{audit_table(activity[:5])}</section>
<section class="panel"><div class="panel-head"><h2>Queue health</h2><a href="/queue">Open queue</a></div><dl class="queue-list">
{health('Held messages', stats['held'], False)}
{health('Waiting over 15 minutes', stalled, commercial)}
{health('Unknown outcomes', queue['unknown_delivery_jobs'], True)}
{health('Missing dispatch jobs', queue['missing_dispatch_jobs'], True)}
</dl></section></div>{server_section(server, session, compact=True, groups=server_groups) if commercial else ''}''', active='/', session=session, menu=menu)


def tenants(rows, search, session):
    add = '<a class="button primary" href="/tenants?create=1">Create tenant</a>' if session.can_manage else ''
    count = f'Showing {len(rows):,} tenant{"" if len(rows) == 1 else "s"}' + (f' matching “{esc(search)}”' if search else '')
    return shell('Tenants', f'''<div class="page-title"><div><h1>Tenants</h1><p class="muted">Customer workspaces, their sending domains and daily limits.</p></div>{add}</div>
<section class="panel"><div class="panel-head"><form class="search" method="get" action="/tenants" role="search">
<label class="sr-only" for="q">Search tenants</label><input id="q" name="q" type="search" placeholder="Search tenant or domain" value="{esc(search)}" maxlength="100">
<button class="quiet">Search</button></form><span class="muted">{count}</span></div>{tenant_table(rows)}</section>''',
                 active='/tenants', session=session)


def tenant_create(session, message='', fields=None):
    fields = fields or {}
    limits = ''.join(f'<label>{label}<input name="{key}" type="number" min="1" max="10000000" '
                     f'value="{esc(fields.get(key, default))}" required></label>'
                     for key, label, default in (('rpm', 'Per minute', '60'), ('hourly', 'Per hour', '1000'),
                                                 ('daily', 'Per day', '5000'), ('monthly', 'Per 30 days', '100000')))
    return shell('Create tenant', f'''<a class="breadcrumb" href="/tenants">All tenants</a>
<div class="page-title"><div><h1>Create tenant</h1>
<p class="muted">New tenants begin inactive. Activation requires a verified sending domain.</p></div></div>
<section class="panel form-panel">{notice(message)}
<form method="post" action="/tenants">{token(session.csrf)}
<label>Tenant name<input name="name" required maxlength="120" value="{esc(fields.get('name', ''))}"></label>
<div class="form-grid">{limits}</div>
<button type="submit" class="primary">Create inactive tenant</button></form></section>''', active='/tenants', session=session)


def operation_form(tenant, session, body, action_url=None):
    action = action_url or '/tenants/' + quote(tenant, safe='')
    return f'<form method="post" action="{esc(action)}" class="operation">{token(session.csrf)}{body}</form>'


def operation_button(action, label, tone='quiet'):
    consequence = CONFIRMATIONS.get(action)
    if not consequence:
        return f'<button class="{tone}" name="operation" value="{action}">{label}</button>'
    # Two-step confirmation: the first control only reveals the real submit button.
    return f'''<details class="confirm"><summary class="button quiet danger-text">{label}</summary>
<div class="confirm-pop" role="group" aria-label="Confirm {esc(label)}"><p>{esc(consequence)}</p>
<button class="primary danger" name="operation" value="{action}">Confirm: {label}</button></div></details>'''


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
            action += operation_form(tenant, session, hidden + operation_button('domain-delete', 'Delete domain'), action_url)
        state = badge('Verified', 'good') if verified else badge('Inactive') if row['verified_at'] else badge('Unverified', 'warning')
        items.append(f'<li><div><strong>{name}</strong> {state}</div>{action}</li>')
    form = ''
    if session.can_manage:
        form = operation_form(tenant, session, f'<label>New domain<input name="domain" placeholder="{placeholder}" required maxlength="253"></label>'
                              + operation_button('domain-challenge', 'Create TXT challenge'), action_url)
    return f'<section class="panel form-panel"><h2>Sending domains</h2><ul class="configuration-list">{"".join(items) or '<li class="muted">No sending domain yet.</li>'}</ul>{form}</section>'


def credential_panel(tenant, credentials, session, action_url=None):
    items = []
    for row in credentials:
        state = badge('Revoked', 'danger') if row['revoked_at'] else badge('Active', 'good') if row['active'] else badge('Inactive')
        action = ''
        if session.can_manage and not row['revoked_at']:
            body = f'<input type="hidden" name="credential" value="{esc(row["id"])}">'
            if not row['active']:
                body += operation_button('credential-activate', 'Activate key')
            body += operation_button('credential-rotate', 'Rotate key') + operation_button('credential-revoke', 'Revoke key')
            action = operation_form(tenant, session, body, action_url)
        items.append(f'<li><div><strong>{esc(row["channel"].upper())} key</strong> {state}<small><code>{esc(row["id"])}</code></small></div>{action}</li>')
    form = ''
    if session.can_manage:
        form = operation_form(tenant, session, '<label>Channel<select name="channel"><option value="api">API</option><option value="smtp">SMTP</option></select></label>'
                              + operation_button('credential-issue', 'Create key'), action_url)
    return f'<section class="panel form-panel"><h2>Credentials</h2><ul class="configuration-list">{"".join(items) or '<li class="muted">No credentials yet.</li>'}</ul>{form}</section>'


def result_panel(result, *, commercial=False):
    if not result:
        return ''
    if 'secret' in result:
        return f'<section class="notice warning" role="status"><strong>Key shown once</strong><code>{esc(result["secret"])}</code></section>'
    instruction = ('Publish this TXT record in your DNS, then enter the same value in the verification form.'
                   if commercial else 'Copy this TXT value into the local verification form.')
    return f'''<section class="notice info" role="status"><strong>DNS TXT challenge</strong><code>{esc(result['name'])}</code>
<code>{esc(result['value'])}</code><p>{instruction}</p></section>'''


def detail(data, session, message='', result=None, *, workspace='', commercial=False):
    row, domains, usage, credentials = data
    tenant = quote(row['id'], safe='')
    operation = 'suspend' if row['active'] else 'activate' if row['approved'] else 'approve'
    verified = any(domain['verified_at'] and domain['active'] for domain in domains)
    tone = 'quiet' if operation == 'suspend' else 'primary'
    control = operation_form(tenant, session, operation_button(operation, operation.capitalize() + ' tenant', tone)) if session.can_manage and (row['active'] or verified) else ''

    def meter(key, label):
        used, limit = usage['windows'][key]['used'], usage['windows'][key]['limit']
        return (f'<div><dt>{label}</dt><dd><span>{used:,} <span class="muted">/ {limit:,}</span></span>'
                f'<meter min="0" max="{max(limit, 1)}" value="{min(used, max(limit, 1))}" high="{max(limit, 1) * 0.8}" aria-label="{label} usage"></meter></dd></div>')
    limits = ''.join(meter(key, label) for key, label in (('rpm', 'Minute'), ('hourly', 'Hour'), ('daily', 'Day'), ('monthly', '30 days')))
    limit_inputs = ''.join(f'<label>{label}<input name="{key}" type="number" min="1" max="10000000" value="{row[key]}" required></label>'
                           for key, label in (('rpm', 'Per minute'), ('hourly', 'Per hour'), ('daily', 'Per day'), ('monthly', 'Per 30 days')))
    edit = ('<h3 class="subhead">Change limits</h3>' + operation_form(tenant, session, f'<div class="form-grid compact">{limit_inputs}</div>' + operation_button('update-limits', 'Save limits'))) if session.can_manage else ''
    state = badge('Active', 'good') if row['active'] else badge('Inactive')
    approval = badge('Approved', 'good') if row['approved'] else badge('Approval pending', 'warning')
    return shell(row['name'], f'''<a class="breadcrumb" href="/tenants">All tenants</a>
<div class="page-title"><div><h1>{esc(row['name'])}</h1><p class="status-line">{state}{approval}</p></div>{control}</div>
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
    entries = ''.join(f"""<tr><td>{esc(labels.get(row['action']) or event_label(row['action']))}</td><td>{esc(row['actor'])}</td>
<td>{esc(row['target'])}</td><td class="nowrap">{date(row['ts'])}</td></tr>""" for row in staff_events)
    entries = entries or empty_row(4, 'No staff activity recorded.')
    return shell('Audit', f'''<div class="page-title"><div><h1>Audit</h1><p class="muted">Most recent tenant and staff events. Times are in UTC.</p></div></div>
<section class="panel"><div class="panel-head"><h2>Tenant activity</h2></div>{audit_table(rows)}</section>
<section class="panel stacked"><div class="panel-head"><h2>Staff access</h2></div>{table_region('Staff access')}<table><thead><tr>
<th scope="col">Action</th><th scope="col">Actor</th><th scope="col">Account</th><th scope="col">Recorded</th>
</tr></thead><tbody>{entries}</tbody></table></div></section>''', active='/audit', session=session)


def account(staff, session, message='', *, secret=None, recovery=None, layout=shell,
            password_auth=False, authenticator_host='', workspace_link=False):
    content = ''
    if recovery:
        items = ''.join(f'<li><code>{esc(value)}</code></li>' for value in recovery)
        content = f'<div class="notice warning"><strong>Save your one-time recovery codes</strong><ul>{items}</ul></div>'
        if workspace_link:
            content += '<p><a class="button primary" href="/">Open workspace</a></p>'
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


def access_header(current, network):
    links = []
    if network:
        for path, name, glyph in (('/access', 'Staff accounts', 'users'),
                                  ('/access/network', 'PC &amp; IP approvals', 'key')):
            selected = ' aria-current="page"' if path == current else ''
            links.append(f'<a href="{path}"{selected}>{icon(glyph)}{name}</a>')
    nav = '<nav class="access-switch" aria-label="Staff access sections">' + ''.join(links) + '</nav>' if links else ''
    return f'<header class="access-head"><h1>Staff access</h1>{nav}</header>'


def access(accounts, session, message='', *, issued=None, password_auth=False, network=False):
    entries = []
    for row in accounts:
        state = badge('Active', 'good') if row['active'] else badge('Suspended', 'danger')
        mfa = badge('Enrolled', 'good') if row['mfa'] else badge('Not enrolled')
        controls = '<span class="muted">Current account</span>'
        if row['id'] != session.account:
            reset_fields = password_inputs(email=True, required=False) if password_auth else ''
            reset_label = 'Set password and reset MFA' if password_auth else 'Reset access code and MFA'
            toggle = 'staff-suspend' if row['active'] else 'staff-restore'
            toggle_label = 'Suspend' if row['active'] else 'Restore'
            hidden_account = f'<input type="hidden" name="account" value="{esc(row["id"])}">'
            reset_hint = ('Sets a new password and clears the authenticator app.' if password_auth
                          else 'Issues a new access code and clears the authenticator app.')
            toggle_css = 'manage-danger' if row['active'] else 'manage-group manage-restore'
            toggle_hint = ('Signs this person out and blocks sign-in until the account is restored.' if row['active']
                           else 'Allows this person to sign in again with their existing role.')
            controls = f'''<details class="row-manage"><summary class="button quiet">Manage<span class="sr-only"> {esc(row['name'])}</span></summary>
<div class="row-manage-body manage-panel">
<section class="manage-group">
<form class="operation" method="post" action="/access">{token(session.csrf)}{hidden_account}
<label>Role<select name="role">{role_options(row['role'])}</select></label>
<button class="quiet" name="operation" value="staff-role">Change role</button></form></section>
<section class="manage-group"><p class="manage-label">Sign-in reset<span>{reset_hint}</span></p>
<form class="operation" method="post" action="/access">{token(session.csrf)}{hidden_account}
{reset_fields}{operation_button('staff-reset', reset_label)}</form></section>
<section class="{toggle_css}"><div><p class="manage-label">{toggle_label} account</p><p>{toggle_hint}</p></div>
<form class="operation" method="post" action="/access">{token(session.csrf)}{hidden_account}
{operation_button(toggle, toggle_label + ' account')}</form></section></div></details>'''
        initials = ''.join(word[0] for word in row['name'].split()[:2]).upper()
        entries.append(f'''<li class="staff-person"><div class="staff-person-head">
<span class="staff-avatar" aria-hidden="true">{esc(initials)}</span><div><strong>{esc(row['name'])}</strong>
<small>{esc(row['id'])}</small></div>{state}</div>
<div class="staff-meta"><span>{esc(row['role'].capitalize())}</span><span>MFA {mfa}</span></div>
<div class="staff-actions">{controls}</div></li>''')
    issued_panel = ''
    if issued:
        issued_panel = f'<div class="notice warning"><strong>Access code for {esc(issued[0])} · shown once</strong><code id="issued-access-code">{esc(issued[1])}</code></div>'
    return shell('Access', f'''<div class="access-workspace">{access_header('/access',network)}{notice(message)}{issued_panel}
<div class="access-columns"><section class="access-card"><header><h2>Staff directory</h2><span class="access-count">{len(entries)}</span></header>
<ul class="staff-list">{''.join(entries)}</ul></section>
<section class="access-card access-create"><header>{icon('team')}<h2>Create staff account</h2></header>
<form class="access-form" method="post" action="/access">{token(session.csrf)}
<input type="hidden" name="operation" value="staff-create">
<label>Display name<input name="name" required maxlength="80"></label>
{password_inputs(email=True) if password_auth else ''}
<label>Role<select name="role">{role_options()}</select></label><button class="primary">Create account</button></form></section></div></div>''',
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
        wait = ''
        if row['state'] == 'held' and time.time() - row['updated_at'] > 15 * 60:
            wait = f'<small class="queue-wait">Waiting {waited(row["updated_at"])}</small>'
        tone = OUTCOME_TONES.get(row['delivery'], 'neutral')
        if scenario:
            # Simulated outcomes keep their explicit prefix and never use the delivered (success) tone.
            outcome, tone = 'Simulation · ' + outcome, 'info'
        outcome = badge(outcome, tone)
        items.append(f'''<tr><th scope="row"><code class="identifier" title="{esc(row['submission'])}">{esc(row['submission'])}</code></th>
<td><a href="/tenants/{quote(row['tenant'], safe='')}">{esc(row['name'])}</a></td><td><span class="cell-pair">{outcome}{wait}</span></td>
<td class="numeric">{row['attempts']}</td><td class="nowrap">{date(row['updated_at'])}</td><td>{control}</td></tr>''')
    options = ''.join(f'<option value="{item}"{(" selected" if item == current else "")}>{item.capitalize()}</option>' for item in QUEUE_STATES)
    summary = 'Local delivery lab. Simulations use a test provider.' if rehearsals is not None else 'Unknown delivery outcomes require reconciliation.'
    link = '<a class="button quiet" href="/reports">Delivery report</a>' if reports else ''
    return shell('Queue', f'''<div class="page-title"><div><h1>Queue</h1>
<p class="muted">{summary}</p></div>{link}</div>{notice(message)}
<section class="panel"><div class="panel-head"><form class="toolbar-form" action="/queue" method="get">
<label for="queue-state">Dispatch state</label><select id="queue-state" name="state"><option value="">All jobs</option>{options}</select>
<button class="quiet">Apply filter</button></form><span class="muted">{len(rows):,} job{"" if len(rows) == 1 else "s"}</span></div>{table_region('Delivery queue')}<table><thead><tr>
<th scope="col">Submission</th><th scope="col">Tenant</th><th scope="col">Outcome</th><th scope="col" class="numeric">Attempts</th><th scope="col">Updated</th><th scope="col">Action</th>
</tr></thead><tbody>{''.join(items) or empty_row(6, 'No matching jobs.')}</tbody></table></div></section>''', active='/queue', session=session)


def resubscribe_queue(requests, session):
    """Pending workspace requests to email a suppressed address again. Approval lifts the suppression."""
    if requests is None:
        return ''
    cards = []
    for row in requests:
        decision = ''
        if session.can_manage:
            fields = token(session.csrf) + f'<input type="hidden" name="operation" value="resubscribe-review"><input type="hidden" name="id" value="{esc(row["id"])}">'
            decision = (f'<div class="rq-actions"><form method="post" action="/abuse">{fields}'
                        '<button class="primary" name="decision" value="approve">' + icon('check') + 'Approve and lift</button></form>'
                        f'<details class="rq-decline"><summary class="button quiet">Decline</summary><form class="operation" method="post" action="/abuse">{fields}'
                        '<label>Reason shown to the workspace<input name="reason" minlength="5" maxlength="300" required '
                        'placeholder="e.g. Please collect a new signup through your form."></label>'
                        '<button class="primary danger" name="decision" value="decline">Decline request</button></form></details></div>')
        cards.append(f'''<article class="rq-card"><header><div><strong>{esc(row["recipient"])}</strong>
<span class="muted">{esc(row["tenant_name"])} · requested {date(row["requested_at"])}</span></div>{badge(row["why"], "danger" if "spam" in row["why"] else "warning")}</header>
<blockquote class="rq-evidence">{esc(row["evidence"])}</blockquote>{decision}</article>''')
    body = ''.join(cards) or '<p class="muted rq-empty">' + icon('check-circle') + 'No requests are waiting.</p>'
    return (f'<section class="panel rq-panel"><div class="panel-head"><div><h2>Re-subscribe requests</h2>'
            '<p class="muted">Workspaces asking to email a suppressed address again. Check the evidence of fresh consent. '
            'Be strict with spam complaints.</p></div>' + badge(f'{len(requests)} waiting', 'warning' if requests else 'neutral')
            + f'</div><div class="rq-list">{body}</div></section>')


def abuse(data, session, message='', requests=None):
    tenants, entries = data
    rows = ''.join(f'<tr><th scope="row">{esc(row["recipient"])}</th><td>{esc(row["name"])}</td><td class="nowrap">{date(row["ts"]) if row["ts"] else "—"}</td></tr>'
                   for row in entries) or empty_row(3, 'No suppressions recorded.')
    form = ''
    if session.can_manage:
        options = ''.join(f'<option value="{esc(row["id"])}">{esc(row["name"])}</option>' for row in tenants)
        form = f'''<section class="panel form-panel"><h2>Add manual suppression</h2><form class="operation" method="post" action="/abuse">
{token(session.csrf)}<label>Tenant<select name="tenant" required>{options}</select></label>
<label>Recipient email<input type="email" name="recipient" placeholder="receiver@example.com" required maxlength="254"></label>
<button class="primary">Suppress recipient</button></form></section>'''
    return shell('Suppression', f'''<div class="page-title"><div><h1>Suppression</h1><p class="muted">Recipients who will never be sent to by the listed tenant.</p></div></div>{notice(message)}{resubscribe_queue(requests, session)}
<section class="panel"><div class="panel-head"><h2>Suppressed recipients</h2></div>{table_region('Suppressed recipients')}<table><thead><tr><th scope="col">Recipient</th><th scope="col">Tenant</th><th scope="col">Recorded</th></tr>
</thead><tbody>{rows}</tbody></table></div></section>{form}''', active='/abuse', session=session)


def dollars(cents):
    return f'${cents // 100:,}.{cents % 100:02d}'


def billing_form(session, inputs, buttons):
    return f'<form class="operation" action="/billing" method="post">{token(session.csrf)}{inputs}{buttons}</form>'


def billing(data, session, message=''):
    plans, tenants, subscriptions, invoices, totals = data
    plan_rows = ''.join(f'<tr><th scope="row">{esc(plan_display_name(p["name"]))}</th><td class="numeric">{dollars(p["monthly_cents"])}</td><td class="numeric">{dollars(p["annual_cents"])}</td></tr>'
                        for p in plans) or empty_row(3, 'No plans yet.')
    subscription_rows = []
    for row in subscriptions:
        action = ''
        if session.can_manage and row['active']:
            buttons = operation_button('invoice-issue', 'Issue invoice') + operation_button('subscription-cancel', 'Cancel subscription')
            action = billing_form(session, f'<input type="hidden" name="tenant" value="{esc(row["tenant"])}">', buttons)
        state = badge('Active', 'good') if row['active'] else badge('Cancelled')
        subscription_rows.append(f'''<tr><th scope="row">{esc(row['name'])}</th><td>{esc(plan_display_name(row['plan']))}</td>
<td>{esc(row['cadence'].capitalize())}</td><td>{state}</td><td>{action}</td></tr>''')
    invoice_rows = []
    for row in invoices:
        action = ''
        if session.can_manage and row['status'] == 'open':
            action = billing_form(session, f'<input type="hidden" name="invoice" value="{esc(row["id"])}">',
                                  operation_button('payment-simulate', 'Record test payment'))
        invoice_rows.append(f'''<tr><th scope="row">{esc(row['name'])}<small>{esc(row['period'])}</small></th>
<td>{esc(plan_display_name(row['plan_name']))}</td><td class="numeric">{dollars(row['cents'])}</td><td>{badge(row['status'].capitalize(), INVOICE_TONES.get(row['status'], 'neutral'))}</td><td>{action}</td></tr>''')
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
    create_panel = f'<div class="form-panel inset"><h3 class="subhead">Create a plan</h3>{create}</div>' if create else ''
    assign_panel = f'<div class="form-panel inset"><h3 class="subhead">Assign a plan to a tenant</h3>{assign}</div>' if assign else ''
    return shell('Billing', f'''<div class="page-title"><div><h1>Billing</h1><p class="muted">Manage plans and invoices in USD. Payments are simulated in this workspace.</p></div></div>{notice(message)}
<section class="metrics" aria-label="Billing totals">{metric_cards((('Open invoices', dollars(totals['due'])), ('Simulated payments', dollars(totals['received']))))}</section>
<section class="panel"><div class="panel-head"><h2>Plans</h2></div>{table_region('Plans')}<table>
<thead><tr><th scope="col">Plan</th><th scope="col" class="numeric">Monthly</th><th scope="col" class="numeric">Annual</th></tr></thead><tbody>{plan_rows}</tbody></table></div>{create_panel}</section>
<section class="panel stacked"><div class="panel-head"><h2>Subscriptions</h2></div>{table_region('Subscriptions')}<table>
<thead><tr><th scope="col">Tenant</th><th scope="col">Plan</th><th scope="col">Interval</th><th scope="col">Status</th><th scope="col">Action</th></tr></thead>
<tbody>{''.join(subscription_rows) or empty_row(5, 'No subscriptions assigned.')}</tbody></table></div>{assign_panel}</section>
<section class="panel stacked"><div class="panel-head"><h2>Invoices</h2></div>{table_region('Invoices')}<table>
<thead><tr><th scope="col">Tenant</th><th scope="col">Plan</th><th scope="col" class="numeric">Amount</th><th scope="col">Status</th><th scope="col">Action</th></tr></thead>
<tbody>{''.join(invoice_rows) or empty_row(5, 'No invoices issued.')}</tbody></table></div></section>''', active='/billing', session=session)
