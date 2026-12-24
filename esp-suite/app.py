"""Run a loopback-only Super Admin preview over disposable synthetic state."""

import argparse
from dataclasses import dataclass
import hmac
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import re
import secrets
import sqlite3
from tempfile import TemporaryDirectory
import time
from urllib.parse import parse_qs, quote, urlsplit

import billing
import identity
import model
import views


TENANT = re.compile(r'/tenants/([a-z0-9][a-z0-9_-]{2,63})')
STYLE = Path(__file__).resolve().parent / 'static' / 'admin.css'
FONT = STYLE.with_name('inter.woff2')
SESSION_LIFETIME = 1800
DAY = 86400
YEAR = 365 * DAY
DOMAIN_OPERATIONS = frozenset(('domain-challenge', 'domain-verify', 'domain-disable', 'domain-delete'))
CREDENTIAL_OPERATIONS = frozenset(('credential-issue', 'credential-activate', 'credential-revoke', 'credential-rotate'))


def form_limits(form):
    values = tuple(form.get(field, '') for field in ('rpm', 'hourly', 'daily', 'monthly'))
    if any(not re.fullmatch(r'[0-9]{1,8}', value) for value in values):
        raise ValueError('Enter whole-number limits.')
    limits = tuple(map(int, values))
    if limits[-1] > 10000000:
        raise ValueError('The monthly limit must be at most 10,000,000.')
    return limits


def form_cents(value):
    if not re.fullmatch(r'[0-9]{1,7}(?:\.[0-9]{1,2})?', value):
        raise ValueError('Enter a price in dollars with up to two decimal places.')
    dollars, _, cents = value.partition('.')
    return int(dollars)*100 + int(cents.ljust(2, '0'))


@dataclass(frozen=True)
class Session:
    token: str
    csrf: str
    account: str
    role: str
    revision: int
    expires: float
    enrollment_only: bool
    commercial: bool = False

    @property
    def can_manage(self):
        return self.role == 'admin' and not self.enrollment_only


LOGIN_LIFETIME = 300
LOGIN_LIMIT = 128
LOGIN_PATHS = ('/login', '/login/password', '/login/authenticator')


@dataclass(frozen=True)
class LoginAttempt:
    email: str
    csrf: str
    expires: float
    account: str | None = None
    revision: int | None = None


class Preview(HTTPServer):
    scheme = 'http'
    require_mfa = False
    password_auth = False

    def __init__(self, port, database, admin_code, auditor_code):
        if admin_code == auditor_code:
            raise ValueError('The two preview access codes must differ')
        self.bind_preview(port, database, Handler)
        billing.initialize(database)
        identity.initialize(database, admin_code, auditor_code)

    def bind_preview(self, port, database, handler):
        super().__init__(('127.0.0.1', port), handler)
        self.database = database
        self.sessions = {}
        self.login_attempts = {}
        self.allowed_hosts = {f'127.0.0.1:{self.server_port}', f'localhost:{self.server_port}'}
        self.failed_until = 0

    def start_login_attempt(self, email, *, account=None, revision=None):
        now = time.monotonic()
        self.login_attempts = {key: attempt for key, attempt in self.login_attempts.items() if attempt.expires > now}
        if len(self.login_attempts) >= LOGIN_LIMIT:
            self.login_attempts.pop(next(iter(self.login_attempts)))
        key = secrets.token_urlsafe(32)
        self.login_attempts[key] = LoginAttempt(email, secrets.token_urlsafe(32), now + LOGIN_LIFETIME, account, revision)
        return key

    def sign_in(self, staff):
        session = Session(secrets.token_urlsafe(32), secrets.token_urlsafe(32), staff['id'],
                          staff['role'], staff['revision'], time.monotonic() + SESSION_LIFETIME,
                          self.require_mfa and not staff['mfa'], commercial=getattr(self, 'commercial', False))
        self.sessions[session.account] = session
        return session


class Handler(BaseHTTPRequestHandler):
    server_version = 'MS Sketch'
    sys_version = ''
    surface = 'platform'
    overview_view = staticmethod(views.overview)
    tenant_view = staticmethod(views.detail)
    queue_view = staticmethod(views.queue)
    login_view = staticmethod(views.login)
    login_step_view = staticmethod(views.login_step)
    account_view = staticmethod(views.account)
    form_limit = 4096
    workspace_images = False
    cookie_name = 'esp_preview'

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, *_args):
        pass

    def reply(self, status, text='', *, media='text/html; charset=utf-8', location=None, cookie=None,
              login_cookie=None, download=None, script=False, cache='no-store', etag=None, survey_cookie=None,
              device_grant=None, device_challenge=None, frame=False, remembered_browser=None):
        body = text if isinstance(text, bytes) else text.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', media)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', cache)
        if etag:
            self.send_header('ETag', etag)
        self.send_header('X-Content-Type-Options', 'nosniff')
        # Keep the origin on local browser form posts without sending a referrer to other sites.
        google_button = self.path == '/auth/google' and self.command == 'GET' and script
        self.send_header('Referrer-Policy', 'strict-origin-when-cross-origin' if google_button else 'same-origin')
        if getattr(self.server, 'hsts', False) and self.server.scheme == 'https' and self.allowed_host():
            self.send_header('Strict-Transport-Security', 'max-age=31536000')
        policy = "default-src 'none'; style-src 'self'; font-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        if frame:
            # Public survey and signup pages may be embedded in customers' websites.
            policy = policy.replace("frame-ancestors 'none'", 'frame-ancestors *')
        if script:
            policy += "; script-src 'self'; connect-src 'self'"
        if google_button:
            policy = policy.replace("script-src 'self'", "script-src 'self' https://accounts.google.com")
            policy = policy.replace("connect-src 'self'", "connect-src 'self' https://accounts.google.com")
            policy = policy.replace("style-src 'self'", "style-src 'self' 'unsafe-inline' https://accounts.google.com")
            policy += "; frame-src https://accounts.google.com"
        if getattr(self, 'html_previews', False) and self.path.split('?', 1)[0] in ('/templates', '/campaigns'):
            # Imported HTML emails preview in a sandboxed same-origin frame with its own strict policy.
            policy += "; frame-src 'self'"
        if self.workspace_images:
            policy += "; img-src 'self'"
            if google_button:
                policy += " data:"
            if script and (self.path in ('/signup', '/signup/code') or (self.path == '/auth/google' and self.command == 'POST')):
                policy += " https://www.google.com https://*.gstatic.com"
        self.send_header('Content-Security-Policy', policy)
        if location:
            self.send_header('Location', location)
        if download:
            self.send_header('Content-Disposition', f'attachment; filename="{download}"')
        secure = '; Secure' if self.server.scheme == 'https' else ''
        if cookie is not None:
            self.send_header('Set-Cookie', f'{self.session_cookie_name}={cookie}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_LIFETIME if cookie else 0}{secure}')
        if survey_cookie:
            self.send_header('Set-Cookie', f'{self.session_cookie_name}_survey={survey_cookie}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000{secure}')
        if remembered_browser and self.customer_browser_enabled():
            self.send_header('Set-Cookie', f'{self.session_cookie_name}_mfa={remembered_browser}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={identity.BROWSER_LIFETIME}')
        for name, value, duration in (('grant',device_grant,3600),('challenge',device_challenge,300)):
            if value is not None:
                self.send_header('Set-Cookie',f'__Host-esp_device_{name}={value}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={duration if value else 0}')
        if login_cookie is not None:
            self.send_header('Set-Cookie', f'{self.session_cookie_name}_signin={login_cookie}; Path=/; HttpOnly; SameSite=Strict; Max-Age={LOGIN_LIFETIME if login_cookie else 0}{secure}')
        self.end_headers()
        self.wfile.write(body)

    def static_reply(self, url, file, media):
        """Serve a public static asset. Versioned URLs are immutable; others revalidate by ETag."""
        body = file.read_bytes()
        version = views.content_version(body)
        tag = f'"{version}"'
        pinned = parse_qs(url.query).get('v') == [version]
        cache = f'public, max-age={YEAR}, immutable' if pinned else 'no-cache'
        if tag in (value.strip() for value in self.headers.get('If-None-Match', '').split(',')):
            return self.reply(HTTPStatus.NOT_MODIFIED, media=media, cache=cache, etag=tag)
        return self.reply(HTTPStatus.OK, body, media=media, cache=cache, etag=tag)

    def allowed_host(self):
        hosts = self.headers.get_all('Host') or []
        return len(hosts) == 1 and hosts[0] in self.server.allowed_hosts

    @property
    def session_cookie_name(self):
        return ('__Host-' if self.server.scheme == 'https' else '') + self.cookie_name

    def allowed_post_origin(self):
        return self.allowed_host() and self.headers.get_all('Origin') == [
            f"{self.server.scheme}://{self.headers['Host']}"
        ]

    def auth_cookie(self, name):
        # Identity providers may set JSON-valued cookies alongside our opaque tokens.
        matches = []
        for header in self.headers.get_all('Cookie') or []:
            for pair in header.split(';'):
                key, separator, value = pair.strip().partition('=')
                if separator and key == name:
                    matches.append(value)
        if len(matches) == 1 and re.fullmatch(r'[A-Za-z0-9_-]{43}', matches[0]):
            return matches[0]
        return None

    def session(self):
        value = self.auth_cookie(self.session_cookie_name)
        if value:
            now = time.monotonic()
            for session in self.server.sessions.values():
                if hmac.compare_digest(value, session.token) and now < session.expires:
                    staff = identity.lookup(self.server.database, session.account, surface=self.surface)
                    if staff and staff['active'] and staff['revision'] == session.revision:
                        return session
                    break
        return None

    def do_GET(self):
        if not self.allowed_host():
            return self.reply(HTTPStatus.FORBIDDEN)
        url = urlsplit(self.path)
        if url.path == '/static/admin.css':
            return self.static_reply(url, STYLE, 'text/css; charset=utf-8')
        if url.path == '/static/inter.woff2':
            return self.static_reply(url, FONT, 'font/woff2')
        if url.path == '/favicon.ico':
            # No icon is published; answer the browser's automatic request without a console 404.
            return self.reply(HTTPStatus.NO_CONTENT, cache=f'public, max-age={DAY}')
        if url.path == views.AUTHENTICATOR_SCRIPT:
            script = STYLE.with_name('authenticator-qr.js')
            return self.reply(HTTPStatus.OK, script.read_bytes(), media='text/javascript; charset=utf-8')
        if url.path == '/login':
            return self.reply(HTTPStatus.OK, self.login_view())
        if self.server.password_auth and url.path in LOGIN_PATHS[1:]:
            _, attempt = self.login_attempt()
            if not attempt:
                return self.reply(HTTPStatus.SEE_OTHER, location='/login', login_cookie='')
            expected = LOGIN_PATHS[2 if attempt.account else 1]
            if expected != url.path:
                return self.reply(HTTPStatus.SEE_OTHER, location=expected)
            return self.reply(HTTPStatus.OK, self.login_step_view(attempt, factor=bool(attempt.account)))
        session = self.session()
        if session is None:
            return self.reply(HTTPStatus.SEE_OTHER, location='/login')
        path = self.server.database
        if session.enrollment_only and url.path != '/account':
            return self.reply(HTTPStatus.SEE_OTHER, location='/account')
        if url.path == '/':
            return self.reply(HTTPStatus.OK, self.overview_view(model.overview(path), session))
        if url.path == '/tenants':
            params = parse_qs(url.query)
            if params.get('create') == ['1']:
                if not session.can_manage:
                    return self.reply(HTTPStatus.FORBIDDEN)
                return self.reply(HTTPStatus.OK, views.tenant_create(session))
            search = params.get('q', [''])[0][:100]
            return self.reply(HTTPStatus.OK, views.tenants(model.overview(path, search)[1], search, session))
        if url.path == '/audit':
            return self.reply(HTTPStatus.OK, views.audit(model.overview(path)[2], identity.activity(path), session))
        if url.path == '/account':
            staff = identity.lookup(path, session.account, surface=self.surface)
            return self.account_setup_reply(HTTPStatus.OK, staff, session)
        if url.path == '/access':
            if not session.can_manage:
                return self.reply(HTTPStatus.FORBIDDEN)
            return self.reply(HTTPStatus.OK, views.access(identity.staff_list(path), session, network=getattr(self.server, 'commercial', False), password_auth=self.server.password_auth))
        if url.path == '/queue':
            state = parse_qs(url.query).get('state', [''])[0]
            if state and state not in model.QUEUE_STATES:
                return self.reply(HTTPStatus.BAD_REQUEST)
            return self.reply(HTTPStatus.OK, self.queue_view(model.delivery_queue(path, state), state, session))
        if url.path == '/abuse':
            return self.reply(HTTPStatus.OK, self.abuse_view(session))
        if url.path == '/billing':
            return self.reply(HTTPStatus.OK, views.billing(billing.overview(path), session))
        match = TENANT.fullmatch(url.path)
        if match:
            try:
                data = model.tenant_details(path, match[1], commercial=getattr(self.server, 'commercial', False))
                return self.reply(HTTPStatus.OK, self.tenant_view(data, session))
            except ValueError:
                pass
        return self.reply(HTTPStatus.NOT_FOUND, 'Page unavailable', media='text/plain; charset=utf-8')

    def read_form(self, *, limit=None, max_fields=12):
        limit = self.form_limit if limit is None else limit
        lengths = self.headers.get_all('Content-Length') or []
        if (self.headers.get('Transfer-Encoding') or len(lengths) != 1 or not lengths[0].isdigit()
                or len(lengths[0]) > len(str(limit)) or self.headers.get_content_type() != 'application/x-www-form-urlencoded'):
            raise ValueError('Invalid form')
        size = int(lengths[0])
        if not 0 < size <= limit:
            raise ValueError('Invalid form')
        body = self.rfile.read(size)
        if len(body) != size:
            raise ValueError('Incomplete form')
        form = parse_qs(body.decode('utf-8'), strict_parsing=True, keep_blank_values=True, max_num_fields=max_fields)
        if any(len(values) != 1 for values in form.values()):
            raise ValueError('Invalid form')
        return {name: values[0] for name, values in form.items()}

    def sign_in(self, form):
        if time.monotonic() < self.server.failed_until:
            return self.reply(HTTPStatus.TOO_MANY_REQUESTS, self.login_view('Wait a moment and try again.'))
        factor = form.get('factor', '').strip()
        staff = identity.authenticate(self.server.database, form.get('code', ''), factor, surface=self.surface)
        if staff is None:
            self.server.failed_until = time.monotonic() + 1
            return self.reply(HTTPStatus.UNAUTHORIZED, self.login_view('The sign-in details did not match.'))
        return self.finish_sign_in(staff)

    def login_attempt(self):
        key = self.auth_cookie(f'{self.session_cookie_name}_signin')
        attempt = self.server.login_attempts.get(key)
        if attempt and attempt.expires <= time.monotonic():
            self.server.login_attempts.pop(key, None)
            attempt = None
        return key, attempt

    def end_session(self, session):
        del self.server.sessions[session.account]

    def customer_browser_enabled(self):
        return self.surface == 'customer' and self.server.scheme == 'https' and getattr(self.server, 'commercial', False)

    def remembered_customer(self, account, revision):
        if self.customer_browser_enabled():
            token = self.auth_cookie(f'{self.session_cookie_name}_mfa')
            return identity.remembered_customer(self.server.database, account, revision, token)
        return None

    def finish_sign_in(self, staff, *, login_cookie=None, remembered_browser=None):
        session = self.server.sign_in(staff)
        return self.reply(HTTPStatus.SEE_OTHER, location='/account' if session.enrollment_only else '/',
                          cookie=session.token, login_cookie=login_cookie, remembered_browser=remembered_browser)

    def password_sign_in(self, form):
        key, attempt = self.login_attempt()
        if self.path == '/login':
            try:
                email = identity.password_email(form.get('email', ''))
            except ValueError:
                return self.reply(HTTPStatus.UNAUTHORIZED, self.login_view('Enter a valid email address.'))
            self.server.login_attempts.pop(key, None)
            key = self.server.start_login_attempt(email)
            return self.reply(HTTPStatus.SEE_OTHER, location=LOGIN_PATHS[1], login_cookie=key)
        factor_step = self.path == LOGIN_PATHS[2]
        if not attempt or factor_step != bool(attempt.account):
            return self.reply(HTTPStatus.SEE_OTHER, location='/login', login_cookie='')
        csrf = form.get('csrf', '')
        if not csrf.isascii() or not hmac.compare_digest(csrf, attempt.csrf):
            return self.reply(HTTPStatus.FORBIDDEN)
        if time.monotonic() < self.server.failed_until:
            return self.reply(HTTPStatus.TOO_MANY_REQUESTS,
                              self.login_step_view(attempt, factor=factor_step, error='Wait a moment and try again.'))
        if factor_step:
            staff = identity.complete_password_login(self.server.database, attempt.account, attempt.revision,
                                                    form.get('factor', '').strip(), surface=self.surface)
        else:
            verified = identity.verify_password(self.server.database, attempt.email, form.get('password', ''),
                                                surface=self.surface)
            if verified is not None:
                account, revision, needs_factor = verified
                if needs_factor:
                    trusted = self.remembered_customer(account, revision)
                    if trusted:
                        self.server.login_attempts.pop(key, None)
                        return self.finish_sign_in(trusted, login_cookie='')
                    self.server.login_attempts.pop(key, None)
                    key = self.server.start_login_attempt(attempt.email, account=account, revision=revision)
                    return self.reply(HTTPStatus.SEE_OTHER, location=LOGIN_PATHS[2], login_cookie=key)
                staff = identity.complete_password_login(self.server.database, account, revision, '', surface=self.surface)
            else:
                staff = None
        if staff is None:
            self.server.failed_until = time.monotonic() + 1
            error = 'The authenticator or recovery code did not match.' if factor_step else 'The sign-in details did not match.'
            return self.reply(HTTPStatus.UNAUTHORIZED, self.login_step_view(attempt, factor=factor_step, error=error))
        self.server.login_attempts.pop(key, None)
        if factor_step and self.customer_browser_enabled() and form.get('remember_browser') == 'yes':
            token = identity.remember_customer_browser(self.server.database, staff)
            return self.finish_sign_in(staff, login_cookie='', remembered_browser=token)
        return self.finish_sign_in(staff, login_cookie='')

    def do_POST(self):
        if not self.allowed_post_origin():
            return self.reply(HTTPStatus.FORBIDDEN)
        try:
            form = self.read_form()
        except (ValueError, UnicodeError):
            return self.reply(HTTPStatus.BAD_REQUEST)
        if self.server.password_auth and self.path in LOGIN_PATHS:
            return self.password_sign_in(form)
        if self.path == '/login':
            return self.sign_in(form)
        csrf = form.get('csrf', '')
        session = self.session()
        if session is None or not csrf.isascii() or not hmac.compare_digest(csrf, session.csrf):
            return self.reply(HTTPStatus.FORBIDDEN)
        if self.path == '/logout':
            self.end_session(session)
            return self.reply(HTTPStatus.SEE_OTHER, location='/login', cookie='')
        if self.path == '/account':
            return self.account_operation(form, session)
        if session.enrollment_only:
            return self.reply(HTTPStatus.FORBIDDEN, 'Set up your authenticator first.', media='text/plain; charset=utf-8')
        if not session.can_manage:
            return self.reply(HTTPStatus.FORBIDDEN, 'Read-only access', media='text/plain; charset=utf-8')
        if self.path == '/access':
            return self.staff_operation(form, session)
        if self.path == '/tenants':
            return self.add_tenant(form, session)
        if self.path == '/queue':
            return self.cancel_job(form, session)
        if self.path == '/abuse' and form.get('operation') == 'resubscribe-review':
            return self.review_resubscribe(form, session)
        if self.path == '/abuse':
            return self.add_suppression(form, session)
        if self.path == '/billing':
            return self.billing_operation(form, session)
        match = TENANT.fullmatch(self.path)
        if match:
            return self.tenant_operation(match[1], form, session)
        return self.reply(HTTPStatus.NOT_FOUND)

    def account_setup_reply(self, status, staff, session, message='', *, secret=None):
        if secret is None and session.enrollment_only and not staff['mfa']:
            secret = identity.pending_mfa(self.server.database, session.account)
        origin = urlsplit(getattr(self.server, 'browser_origin', ''))
        host = (origin.netloc or f'localhost:{self.server.server_port}').replace(':', ' port ')
        content = self.account_view(staff, session, message, secret=secret, authenticator_host=host)
        return self.reply(status, content, script=bool(secret))

    def account_operation(self, form, session):
        path = self.server.database
        staff = identity.lookup(path, session.account, surface=self.surface)
        operation = form.get('operation')
        try:
            if operation == 'password-change' and self.server.password_auth and not session.enrollment_only:
                if time.monotonic() < self.server.failed_until:
                    return self.reply(HTTPStatus.TOO_MANY_REQUESTS, self.account_view(staff, session, 'Wait a moment and try again.'))
                if form.get('password') != form.get('confirm'):
                    raise ValueError('The new passwords did not match.')
                identity.change_password(path, session.account, form.get('current', ''), form.get('password', ''))
                self.server.sessions.pop(session.account, None)
                return self.reply(HTTPStatus.SEE_OTHER, location='/login', cookie='')
            if operation == 'mfa-start':
                secret = identity.start_mfa(path, session.account)
                return self.account_setup_reply(HTTPStatus.OK, staff, session, secret=secret)
            if operation == 'mfa-confirm':
                if time.monotonic() < self.server.failed_until:
                    return self.account_setup_reply(HTTPStatus.TOO_MANY_REQUESTS, staff, session,
                                                    'Wait a moment and try again.')
                codes = identity.confirm_mfa(path, session.account, form.get('factor', '').strip())
                staff = identity.lookup(path, session.account, surface=self.surface)
                session = self.server.sign_in(staff)
                return self.reply(HTTPStatus.OK, self.account_view(staff, session, recovery=codes), cookie=session.token)
            raise ValueError('Unknown account operation.')
        except ValueError as error:
            if operation in ('mfa-confirm', 'password-change'):
                self.server.failed_until = time.monotonic() + 1
            return self.account_setup_reply(HTTPStatus.BAD_REQUEST, staff, session, str(error))

    def staff_operation(self, form, session):
        path = self.server.database
        try:
            account = form.get('account', '')
            operation = form.get('operation', '')
            if operation == 'staff-create' and not account:
                account = model.new_id('staff')
            credential = None
            if self.server.password_auth and operation in ('staff-create', 'staff-reset'):
                credential = identity.password_config(form.get('email', ''), form.get('password', ''))
            code = identity.manage(path, session.account, account, operation, role=form.get('role', ''),
                                   name=form.get('name', '').strip(), credential=credential)
        except (ValueError, sqlite3.IntegrityError) as error:
            message = 'That staff account or email address already exists.' if isinstance(error, sqlite3.IntegrityError) else str(error)
            return self.reply(HTTPStatus.BAD_REQUEST, views.access(identity.staff_list(path), session, message, network=getattr(self.server, 'commercial', False), password_auth=self.server.password_auth))
        if code:
            return self.reply(HTTPStatus.OK, views.access(identity.staff_list(path), session, issued=(account, code), network=getattr(self.server, 'commercial', False), password_auth=self.server.password_auth))
        return self.reply(HTTPStatus.SEE_OTHER, location='/access')

    def add_tenant(self, form, session):
        try:
            tenant = form.get('tenant') or model.new_id('tenant')
            model.create_tenant(self.server.database, tenant, form.get('name', '').strip(), form_limits(form))
        except (ValueError, sqlite3.IntegrityError) as error:
            message = 'That tenant ID already exists.' if isinstance(error, sqlite3.IntegrityError) else str(error)
            return self.reply(HTTPStatus.BAD_REQUEST, views.tenant_create(session, message, form))
        return self.reply(HTTPStatus.SEE_OTHER, location='/tenants/' + quote(tenant, safe=''))

    def cancel_job(self, form, session):
        path = self.server.database
        try:
            model.cancel_held(path, form.get('submission', ''))
        except ValueError as error:
            return self.reply(HTTPStatus.BAD_REQUEST, self.queue_view(model.delivery_queue(path), '', session, str(error)))
        return self.reply(HTTPStatus.SEE_OTHER, location='/queue')

    def abuse_view(self, session, message=''):
        return views.abuse(model.abuse_overview(self.server.database), session, message)

    def review_resubscribe(self, form, session):
        """Re-subscribe reviews exist in the integrated suite only."""
        return self.reply(HTTPStatus.NOT_FOUND)

    def add_suppression(self, form, session):
        path = self.server.database
        try:
            model.suppress_recipient(path, form.get('tenant', ''), form.get('recipient', '').strip(),
                                     commercial=getattr(self.server, 'commercial', False))
        except ValueError as error:
            return self.reply(HTTPStatus.BAD_REQUEST, self.abuse_view(session, str(error)))
        return self.reply(HTTPStatus.SEE_OTHER, location='/abuse')

    def billing_operation(self, form, session):
        path = self.server.database
        operation = form.get('operation')
        tenant = form.get('tenant', '')
        try:
            if operation == 'plan-create':
                billing.create_plan(path, form.get('plan') or model.new_id('plan'), form.get('name', '').strip(),
                                    form_cents(form.get('monthly_price', '')), form_cents(form.get('annual_price', '')))
            elif operation == 'plan-assign':
                billing.assign_plan(path, tenant, form.get('plan', ''), form.get('cadence', ''))
            elif operation == 'subscription-cancel':
                billing.cancel_subscription(path, tenant)
            elif operation == 'invoice-issue':
                billing.issue_invoice(path, tenant)
            elif operation == 'payment-simulate':
                billing.simulate_payment(path, form.get('invoice', ''))
            else:
                raise ValueError('Unknown billing operation')
        except (ValueError, sqlite3.IntegrityError) as error:
            message = 'That plan already exists.' if isinstance(error, sqlite3.IntegrityError) else str(error)
            return self.reply(HTTPStatus.BAD_REQUEST, views.billing(billing.overview(path), session, message))
        return self.reply(HTTPStatus.SEE_OTHER, location='/billing')

    def tenant_operation(self, tenant, form, session):
        commercial = getattr(self.server, 'commercial', False)
        try:
            data = model.tenant_details(self.server.database, tenant, commercial=commercial)
        except ValueError:
            return self.reply(HTTPStatus.NOT_FOUND)
        try:
            operation = form.get('operation', '')
            info = self.change_configuration(tenant, operation, form)
            if info is not None:
                data = model.tenant_details(self.server.database, tenant, commercial=commercial)
                return self.reply(HTTPStatus.OK, self.tenant_view(data, session, result=info))
        except (ValueError, sqlite3.IntegrityError) as error:
            message = 'That domain already belongs to a tenant.' if isinstance(error, sqlite3.IntegrityError) else str(error)
            return self.reply(HTTPStatus.BAD_REQUEST, self.tenant_view(data, session, message))
        return self.reply(HTTPStatus.SEE_OTHER, location=self.path)

    def change_configuration(self, tenant, operation, form):
        path = self.server.database
        if operation in DOMAIN_OPERATIONS:
            result = model.manage_domain(path, tenant, operation, form.get('domain', ''), form.get('proof', ''),
                                         commercial=getattr(self.server, 'commercial', False))
            return result if operation == 'domain-challenge' else None
        if operation in CREDENTIAL_OPERATIONS:
            result = model.manage_credential(path, tenant, operation, channel=form.get('channel', ''),
                                             credential=form.get('credential', ''))
            return result if 'secret' in result else None
        if operation == 'update-limits':
            model.update_limits(path, tenant, form_limits(form))
            return None
        model.change_tenant(path, tenant, operation)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Use a port from 1024 through 65535.')
    admin_code, auditor_code = secrets.token_urlsafe(18), secrets.token_urlsafe(18)
    with TemporaryDirectory(prefix='esp-super-admin-') as directory:
        with Preview(args.port, model.initialize(directory), admin_code, auditor_code) as server:
            print(f'Preview at http://127.0.0.1:{server.server_port}/', flush=True)
            print(f'Admin access code: {admin_code}\nAuditor access code (read-only): {auditor_code}', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
