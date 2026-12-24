"""Run Super Admin and Customer Workspace against one local ESP database."""

import argparse
from collections import deque
from contextlib import closing, contextmanager, ExitStack
from functools import partial
from getpass import getpass
from http import HTTPStatus
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import ssl
from tempfile import mkstemp, TemporaryDirectory
from threading import Event, RLock, Thread
import time
from urllib.parse import parse_qs, unquote, urlsplit

import app
import admin_network
import staff_device
import billing
import customer
import customer_views
import identity
import model
import one_click
import server_control
import suite_billing
import suite_ai
import suite_channels
import suite_campaigns
import suite_delivery_lab
import suite_engagement
import suite_mailbox
import suite_messages
import suite_payment_inbox
import suite_pilot
import suite_google
import suite_onboarding
import suite_plans
import suite_plan_publish
import suite_pricing_views
import suite_razorpay
import suite_reports
import suite_scheduler
import suite_signup
import suite_surveys
import suite_share
import suite_qr
import suite_templates
import views


DATABASE = 'esp-suite.sqlite'
APPLICATION_ID = 0x45535053
SCHEMA_VERSION = 27
MESSAGE_PATH = '/api/v1/messages'
MAX_JSON_BYTES = 16384


@contextmanager
def workspace_lock(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker = directory / '.esp-suite.lock'
    if marker.is_symlink() or (marker.exists() and not marker.is_file()):
        raise ValueError('Use a regular ESP suite workspace directory.')
    with os.fdopen(os.open(marker, os.O_RDWR | os.O_CREAT, 0o600), 'r+b') as lock:
        if os.name == 'nt':
            import msvcrt
            acquire = lambda: msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            acquire = lambda: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            acquire()
        except OSError as error:
            raise ValueError('This ESP workspace is already in use.') from error
        yield


def validate_database(db):
    version = db.execute('PRAGMA user_version').fetchone()[0]
    if db.execute('PRAGMA application_id').fetchone()[0] != APPLICATION_ID or not 1 <= version <= SCHEMA_VERSION:
        raise ValueError('This file is not an ESP suite database for this version.')
    return version


def upgrade_db(db, version):
    if version < 2:
        db.execute(suite_scheduler.SCHEMA)
        db.execute(suite_scheduler.INDEX)
    if version < 3:
        for column in suite_delivery_lab.COLUMNS:
            db.execute(f'ALTER TABLE v18_submissions ADD COLUMN {column} TEXT')
        db.execute(suite_delivery_lab.SCHEMA)
        db.execute(suite_billing.SCHEMA)
    if version < 4:
        for statement in (*suite_campaigns.SCHEMA, *suite_signup.SCHEMA):
            db.execute(statement)
    if version < 5:
        for statement in suite_templates.SCHEMA:
            db.execute(statement)
    if version < 6:
        db.execute(suite_templates.LAYOUT_SCHEMA)
    if version < 7:
        db.execute("""ALTER TABLE suite_template_layouts ADD COLUMN theme TEXT NOT NULL DEFAULT 'indigo'
                      CHECK(theme IN ('indigo','forest','berry','ink'))""")
        db.execute(suite_templates.LIBRARY_SCHEMA)
    if version < 8:
        db.execute(suite_templates.IMAGE_SCHEMA)
    if version < 9:
        db.execute("ALTER TABLE suite_template_images ADD COLUMN name TEXT NOT NULL DEFAULT ''")
        for statement in (*suite_ai.SCHEMA, *suite_channels.SCHEMA):
            db.execute(statement)
    if version < 10:
        db.execute(suite_pilot.SCHEMA_V10)
    if version < 11:
        for statement in suite_plans.SCHEMA:
            db.execute(statement)
        db.executemany('INSERT INTO client_plans VALUES (?,?,?,?,?,?,?)', suite_plans.DEFAULTS)
    if version < 12:
        db.execute('ALTER TABLE client_payments ADD COLUMN period_end INTEGER')
        db.execute('ALTER TABLE client_payments ADD COLUMN provider_invoice TEXT')
        db.execute('ALTER TABLE client_payments ADD COLUMN amount_refunded INTEGER NOT NULL DEFAULT 0 CHECK(amount_refunded BETWEEN 0 AND amount)')
        db.execute('CREATE UNIQUE INDEX client_provider_invoice ON client_payments(provider_invoice) WHERE provider_invoice IS NOT NULL')
        db.execute("""CREATE UNIQUE INDEX client_paid_period ON client_payments(subscription,period_end)
                      WHERE provider_invoice IS NOT NULL""")
        for statement in suite_payment_inbox.V12_SCHEMA:
            db.execute(statement)
    if version < 13:
        db.execute(identity.PASSWORD_SCHEMA)
    if version < 14:
        db.execute(model.COMMERCIAL_CHALLENGES)
    if version < 15:
        suite_payment_inbox.migrate(db)
        db.execute('CREATE INDEX IF NOT EXISTS v18_usage_tenant_ts_recipients ON v18_usage(tenant,ts,recipients)')
    if version < 16:
        suite_pilot.migrate_v16(db)
    if version < 17:
        suite_plans.migrate_v17(db)
    if version < 18:
        db.execute(suite_onboarding.SCHEMA)
    if version < 19:
        db.execute(suite_plan_publish.SCHEMA)
    if version < 20:
        for statement in (*suite_surveys.SCHEMA,*suite_templates.BRAND_SCHEMA):
            db.execute(statement)
    if version < 21:
        db.execute(admin_network.SCHEMA)
    if version < 22:
        for statement in staff_device.SCHEMA:
            db.execute(statement)
    if version < 23 and 'last_name' not in {row[1] for row in db.execute('PRAGMA table_info(suite_contact_profiles)')}:
        db.execute(suite_campaigns.LAST_NAME_COLUMN)
    if version < 24:
        suite_surveys.upgrade(db)
        suite_share.upgrade(db)
    if version < 25:
        suite_plans.migrate_catalog(db)
    if version < 26:
        db.execute(identity.BROWSER_SCHEMA)
        db.execute('CREATE INDEX IF NOT EXISTS customer_browser_expiry ON customer_mfa_browsers(expires)')
    if version < 27:
        for statement in suite_engagement.SCHEMA:
            db.execute(statement)
    if db.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('Workspace upgrade found an invalid database reference.')
    db.execute(f'PRAGMA user_version={SCHEMA_VERSION}')


def open_workspace(directory, *, demo=False):
    path = directory / DATABASE
    if path.is_symlink():
        raise ValueError('Use a regular ESP suite database file.')
    if path.exists():
        if not path.is_file():
            raise ValueError('Use a regular ESP suite database file.')
        with closing(model.admin.connect(path)) as db, db:
            version = validate_database(db)
            if version != SCHEMA_VERSION:
                db.execute('PRAGMA foreign_keys=OFF')
                db.execute('BEGIN IMMEDIATE')
                upgrade_db(db, version)
        return path, None
    codes = (secrets.token_urlsafe(24), secrets.token_urlsafe(24))
    with staged_file(path.parent) as staged:
        model.initialize(directory, filename=staged.name, seed=demo)
        billing.initialize(staged)
        identity.initialize(staged, *codes)
        with closing(model.admin.connect(staged)) as db, db:
            db.executescript(customer.SCHEMA + suite_messages.SCHEMA)
            db.execute('PRAGMA foreign_keys=OFF')
            db.execute('BEGIN IMMEDIATE')
            db.execute(f'PRAGMA application_id={APPLICATION_ID}')
            upgrade_db(db, 1)
        if demo:
            owner_code = provision_owner(staged, 'workspace-admin', 'northstar',
                                         {'account': 'northstar-owner', 'name': 'Northstar owner'})
            suite_ai.grant(staged, 'northstar', 10, 'demo')
            codes += (owner_code,)
        os.replace(staged, path)
    return path, codes


@contextmanager
def staged_file(parent):
    descriptor, name = mkstemp(prefix='.esp-suite-', suffix='.sqlite', dir=parent)
    os.close(descriptor)
    path = Path(name)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def copy_workspace(source, target):
    if not source.is_file() or source.is_symlink():
        raise ValueError('Select an existing ESP suite database or snapshot.')
    if target.exists() or target.is_symlink():
        raise ValueError('Choose an unused destination for the suite database or snapshot.')
    with staged_file(target.parent) as staged:
        with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as origin:
            validate_database(origin)
            with closing(sqlite3.connect(staged)) as snapshot:
                origin.backup(snapshot)
                if snapshot.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                    raise ValueError('The suite copy failed its SQLite integrity check.')
                if snapshot.execute('PRAGMA foreign_key_check').fetchone():
                    raise ValueError('The suite copy contains unlinked records.')
                validate_database(snapshot)
        # Publish the verified copy with no replacement of an existing file.
        if os.name == 'nt':
            os.rename(staged, target)
        else:
            os.link(staged, target)


def workspace_owner(path, tenant):
    with closing(model.admin.connect(path)) as db:
        return db.execute('''SELECT s.id,s.name FROM customer_members m JOIN staff s ON s.id=m.account
                             WHERE m.tenant=? AND s.surface='customer' AND s.role='admin' ''', (tenant,)).fetchone()


def provision_owner(path, actor, tenant, form, *, password_auth=False):
    credential = identity.password_config(form.get('email', ''), form.get('password', '')) if password_auth else None
    with closing(model.admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM v18_tenants WHERE id=? AND active=1', (tenant,)).fetchone():
            raise ValueError('Activate the tenant before provisioning or resetting customer access.')
        account = form.get('account', '').strip()
        owner = db.execute('''SELECT s.id FROM customer_members m JOIN staff s ON s.id=m.account
                              WHERE m.tenant=? AND s.surface='customer' AND s.role='admin' ''', (tenant,)).fetchone()
        if form.get('operation') == 'customer-owner-reset':
            if owner is None or owner['id'] != account:
                raise ValueError('Customer owner unavailable.')
            code = identity.reset_account(db, account)
            if credential is not None:
                identity.set_password(db, account, credential)
                code = None
            activity = 'workspace_access_reset'
        else:
            if owner:
                raise ValueError('This tenant already has a customer owner.')
            account = account or model.new_id('owner')
            code = identity.create_account(db, account, form.get('name', '').strip(), 'admin', surface='customer',
                                           credential=credential)
            db.execute('INSERT INTO customer_members VALUES (?,?)', (account, tenant))
            activity = 'workspace_provision'
        model.admin.audit(db, tenant, activity, 'success')
        identity.audit(db, actor, account, 'staff-reset' if activity == 'workspace_access_reset' else 'staff-create')
        return code


def report_period(query):
    value = query.get('days', ['7'])[0]
    if value not in ('7', '30'):
        raise ValueError('Select a 7-day or 30-day reporting period.')
    return int(value)


def pilot_admin_menu(session, *, commercial=False):
    label = 'Organization registrations' if commercial else 'Pilot registrations'
    menu = views.NAVIGATION[:2] + (('/pilot', label),) + views.NAVIGATION[2:] + (
        ('/client-plans', 'Plan catalog'), ('/account', 'Account'))
    if commercial:
        menu += (('/server', 'ESP server'),)
    return menu + (('/access', 'Access'),) if session.can_manage else menu


class SuiteAdminHandler(app.Handler):
    cookie_name = 'esp_suite_admin'

    def abuse_view(self, session, message=''):
        requests = suite_engagement.pending_requests(self.server.database)
        return views.abuse(model.abuse_overview(self.server.database), session, message, requests=requests)

    def review_resubscribe(self, form, session):
        try:
            with self.server.mutations:
                suite_engagement.review_resubscribe(self.server.database, session.account, form)
        except ValueError as error:
            return self.reply(HTTPStatus.BAD_REQUEST, self.abuse_view(session, str(error)))
        return self.reply(HTTPStatus.SEE_OTHER, location='/abuse')

    def parse_request(self):
        if not super().parse_request():
            return False
        self.device_peer = self.device_account = self.grant_digest = None
        host = getattr(self.server, 'public_admin_host', None)
        headers = self.headers
        if host and headers.get_all('Host') == [host]:
            def single(name):
                values = headers.get_all(name) or []
                return values[0] if len(values) == 1 else ''
            secret = single('X-ESP-Gateway')
            try:
                if secret.isascii() and secrets.compare_digest(secret,self.server.gateway_secret):
                    peer = admin_network.public_ip(single('X-ESP-Peer-IP'))
                    if admin_network.admitted(self.server.database,peer,single('X-ESP-PC')):
                        if self.path not in staff_device.ROUTES:
                            return True
                    if getattr(self.server,'browser_devices',False):
                        self.device_peer = peer
                        if self.path in staff_device.ROUTES[1:] or urlsplit(self.path).path in ('/static/admin.css','/static/inter.woff2'):
                            return True
                        token = self.auth_cookie('__Host-esp_device_grant')
                        with closing(model.admin.connect(self.server.database)) as db:
                            if self.path == '/device' and staff_device.has_ip(db,peer):
                                return True
                            self.device_account = staff_device.grant_account(db,token,peer)
                            if self.device_account:
                                self.grant_digest = staff_device.digest(token)
                                return True
                            if self.command == 'GET' and self.path in ('/','/login') and staff_device.has_ip(db,peer):
                                self.reply(303,location='/device')
                                return False
            except (ValueError,sqlite3.Error):
                pass
        elif not any(key in headers for key in ('X-ESP-Gateway','X-ESP-Peer-IP','X-ESP-PC')):
            return True
        self.send_error(HTTPStatus.FORBIDDEN)
        self.close_connection = True
        return False

    def session(self):
        session = super().session()
        if session:
            binding = getattr(self.server,'browser_bindings',{}).get(session.account)
            if self.device_account and self.device_account != session.account:
                return None
            if binding and binding[0] == session.token:
                return session if binding[1] == self.grant_digest else None
            if self.device_account:
                return None
        return session

    def end_session(self, session):
        if self.grant_digest:
            with closing(model.admin.connect(self.server.database)) as db, db:
                db.execute('DELETE FROM admin_browser_grants WHERE token=?',(self.grant_digest,))
        super().end_session(session)

    def finish_sign_in(self, staff, *, login_cookie=None):
        if not self.device_account:
            return super().finish_sign_in(staff,login_cookie=login_cookie)
        if self.device_account != staff['id']:
            return self.reply(403,self.login_view('Use the staff account assigned to this device.'))
        session = self.server.sign_in(staff)
        self.server.browser_bindings[session.account] = (session.token,self.grant_digest)
        return self.reply(303,location='/account' if session.enrollment_only else '/',
                          cookie=session.token,login_cookie=login_cookie)

    def network_access(self, post=False, download=False):
        if not self.server.commercial or not self.allowed_host():
            return self.reply(HTTPStatus.FORBIDDEN)
        session = self.session()
        if not session or session.enrollment_only:
            return self.reply(HTTPStatus.SEE_OTHER, location='/account' if session else '/login')
        if not session.can_manage:
            return self.reply(HTTPStatus.FORBIDDEN)
        if download:
            name = 'ESP-PC-Enrollment.exe'
            return self.reply(HTTPStatus.OK, Path(__file__).with_name(name).read_bytes(),
                              media='application/octet-stream', download=name)
        status, message = HTTPStatus.OK, ''
        invitation = None
        browser_enabled = getattr(self.server,'browser_devices',False)
        if post:
            if not self.allowed_post_origin():
                return self.reply(HTTPStatus.FORBIDDEN)
            try:
                form = self.read_form(limit=16384)
                csrf = form.get('csrf','')
                if not csrf.isascii() or not secrets.compare_digest(csrf, session.csrf):
                    return self.reply(HTTPStatus.FORBIDDEN)
                with closing(model.admin.connect(self.server.database)) as db, db:
                    if browser_enabled and form.get('operation','').startswith('browser-'):
                        invitation = staff_device.manage(db,session.account,form)
                    else:
                        admin_network.change(db, session.account, form)
                if not invitation:
                    return self.reply(HTTPStatus.SEE_OTHER, location='/access/network')
            except (ValueError, sqlite3.IntegrityError) as error:
                status = HTTPStatus.BAD_REQUEST
                message = 'This approval already exists.' if isinstance(error, sqlite3.IntegrityError) else str(error)
        body = admin_network.page(self.server.database, session, message)
        if browser_enabled:
            with closing(model.admin.connect(self.server.database)) as db:
                body += staff_device.manager(db,session,self.server.public_admin_host,invitation)
        return self.reply(status, views.shell('Network access', body, active='/access', session=session,
                                              menu=pilot_admin_menu(session, commercial=True)))

    def login_view(self, error=''):
        return views.login(error, password_auth=self.server.password_auth)

    def account_view(self, staff, session, *args, **kwargs):
        return views.account(staff, session, *args, **kwargs, password_auth=self.server.password_auth)

    def overview_view(self, data, session):
        pilot = self.server.pilot
        commercial = self.server.commercial
        return views.overview(data, session, menu=pilot_admin_menu(session, commercial=commercial) if pilot else None,
                              pilot=pilot, commercial=commercial, server_groups=server_control.GROUPS,
                              server=server_control.status() if commercial else None,
                              awaiting=suite_pilot.awaiting_review(self.server.database) if pilot else 0)

    def pilot_layout(self, session, content, **kwargs):
        title = 'Organization registrations' if self.server.commercial else 'Pilot registrations'
        return views.shell(title, content, active='/pilot', session=session,
                           menu=pilot_admin_menu(session, commercial=self.server.commercial), **kwargs)

    def server_page(self, *, post=False):
        """ESP server status and allow-listed controls. Live commercial service only; admins act, auditors view."""
        if not self.server.commercial:
            return self.reply(HTTPStatus.NOT_FOUND)
        if not self.allowed_host():
            return self.reply(HTTPStatus.FORBIDDEN)
        session = self.session()
        if not session or session.enrollment_only:
            return self.reply(HTTPStatus.SEE_OTHER, location='/account' if session else '/login')
        status, message = HTTPStatus.OK, ''
        if post:
            if not self.allowed_post_origin() or not session.can_manage:
                return self.reply(HTTPStatus.FORBIDDEN)
            try:
                form = self.read_form()
            except (ValueError, UnicodeError):
                return self.reply(HTTPStatus.BAD_REQUEST)
            csrf = form.get('csrf', '')
            if not csrf.isascii() or not secrets.compare_digest(csrf, session.csrf):
                return self.reply(HTTPStatus.FORBIDDEN)
            operation, unit = form.get('operation', ''), form.get('unit', '')
            recent = self.server.__dict__.setdefault('server_control_recent', {})
            try:
                message = server_control.control(operation, unit, recent=recent)
                outcome = 'requested'
            except ValueError as error:
                status, message, outcome = HTTPStatus.BAD_REQUEST, str(error), 'refused'
            if unit in server_control.BY_UNIT:
                with closing(model.admin.connect(self.server.database)) as db, db:
                    identity.audit(db, session.account, unit, f'{operation}:{outcome}')
        body = ('<div class="page-title"><div><h1>ESP server</h1><p class="muted">Health of the delivery pipeline and the '
                'services around it.</p></div></div>'
                + views.server_section(server_control.status(), session, groups=server_control.GROUPS, message=message))
        return self.reply(status, views.shell('ESP server', body, active='/server', session=session,
                                              menu=pilot_admin_menu(session, commercial=True)))

    def client_plans(self, *, post=False):
        if not self.server.pilot:
            return self.reply(HTTPStatus.NOT_FOUND)
        if not self.allowed_host():
            return self.reply(HTTPStatus.FORBIDDEN)
        session = self.session()
        if not session or session.enrollment_only:
            return self.reply(HTTPStatus.SEE_OTHER, location='/account' if session else '/login')
        path, provider = self.server.database, self.server.payment_provider
        status, message = HTTPStatus.OK, ''
        if post:
            if not self.allowed_post_origin() or not session.can_manage:
                return self.reply(HTTPStatus.FORBIDDEN)
            try:
                form = self.read_form()
                csrf = form.get('csrf', '')
                if not csrf.isascii() or not secrets.compare_digest(csrf, session.csrf):
                    return self.reply(HTTPStatus.FORBIDDEN)
                if form.get('operation') == 'save-plan':
                    suite_plans.save_plan(path, session.account, form)
                elif form.get('operation') == 'publish-price':
                    suite_plan_publish.publish(path,session.account,form.get('id',''),form.get('cadence',''),
                                               form.get('amount',''),provider)
                elif form.get('operation') == 'recover':
                    suite_plans.recover(path, form.get('reference', ''), form.get('provider_id', ''), provider)
                elif form.get('operation') == 'retry-event':
                    if not provider:
                        raise ValueError('Configure Razorpay before retrying an event.')
                    suite_payment_inbox.retry(path, form.get('event', ''))
                else:
                    raise ValueError('Choose an available plan action.')
                return self.reply(HTTPStatus.SEE_OTHER, location='/client-plans')
            except (ValueError, sqlite3.IntegrityError) as error:
                status = HTTPStatus.BAD_REQUEST
                message = 'The plan change could not be saved.' if isinstance(error, sqlite3.IntegrityError) else str(error)
        content = suite_pricing_views.operator(suite_plans.catalog(path, public=False), suite_plans.admin_overview(path),
                                              session, provider=bool(provider), message=message,
                                              publication=suite_plan_publish.mapping(path,provider),
                                              events=suite_payment_inbox.recent(path),
                                              awaiting_link=suite_plans.admin_overview(path, awaiting_link=True)
                                              if provider and session.can_manage else ())
        return self.reply(status, views.shell('Plan catalog', content, active='/client-plans', session=session,
                                             menu=pilot_admin_menu(session, commercial=self.server.commercial)))

    def pilot_registrations(self, *, post=False):
        if not self.server.pilot:
            return self.reply(HTTPStatus.NOT_FOUND)
        if not self.allowed_host():
            return self.reply(HTTPStatus.FORBIDDEN)
        session = self.session()
        if not session or session.enrollment_only:
            return self.reply(HTTPStatus.SEE_OTHER, location='/account' if session else '/login')
        path = self.server.database
        status, message, invite = HTTPStatus.OK, '', None
        if post:
            if not self.allowed_post_origin() or not session.can_manage:
                return self.reply(HTTPStatus.FORBIDDEN)
            try:
                form = self.read_form()
                csrf = form.get('csrf', '')
                if not csrf.isascii() or not secrets.compare_digest(csrf, session.csrf):
                    return self.reply(HTTPStatus.FORBIDDEN)
                operation = form.get('operation')
                if operation == 'invite':
                    invite = suite_pilot.issue(path, session.account, form.get('email', ''),
                                              preapprove=form.get('preapprove') == 'yes', purpose=form.get('purpose', ''))
                    status = HTTPStatus.CREATED
                else:
                    suite_pilot.review(path, session.account, form.get('request', ''), operation,
                                       commercial=self.server.commercial)
                    return self.reply(HTTPStatus.SEE_OTHER, location='/pilot')
            except (ValueError, sqlite3.IntegrityError) as error:
                status = HTTPStatus.BAD_REQUEST
                message = 'The registration could not be saved.' if isinstance(error, sqlite3.IntegrityError) else str(error)
        content = customer_views.pilot_admin(suite_pilot.requests(path), session, message=message, invite=invite,
                                              origin=self.server.pilot_customer_origin, commercial=self.server.commercial,
                                              volumes=suite_pilot.VOLUMES)
        return self.reply(status, self.pilot_layout(session, content))

    def do_POST(self):
        with self.server.mutations:
            if self.server.commercial and self.path == '/billing':
                return self.reply(HTTPStatus.NOT_FOUND)
            if self.device_peer and self.path in staff_device.ROUTES:
                return staff_device.handle(self)
            if self.path == '/access/network':
                return self.network_access(post=True)
            if self.path == '/client-plans':
                return self.client_plans(post=True)
            if self.path == '/server':
                return self.server_page(post=True)
            if self.path == '/pilot':
                return self.pilot_registrations(post=True)
            return super().do_POST()

    def do_GET(self):
        url = urlsplit(self.path)
        if self.device_peer and self.path in staff_device.ROUTES:
            return staff_device.handle(self)
        if url.path == '/access/network/enrollment.exe':
            return self.network_access(download=True)
        if url.path == '/access/network':
            return self.network_access()
        if url.path == '/client-plans' or (self.server.commercial and url.path == '/billing'):
            return self.client_plans()
        if url.path == '/pilot':
            return self.pilot_registrations()
        if url.path == '/server':
            return self.server_page()
        if url.path not in ('/reports', '/reports/export'):
            return super().do_GET()
        if not self.allowed_host():
            return self.reply(HTTPStatus.FORBIDDEN)
        session = self.session()
        if session is None:
            return self.reply(HTTPStatus.SEE_OTHER, location='/login')
        if session.enrollment_only:
            return self.reply(HTTPStatus.SEE_OTHER, location='/account')
        query = parse_qs(url.query)
        try:
            days = report_period(query)
            tenant = query.get('tenant', [''])[0].strip()
            rows = suite_reports.summarize(self.server.database, tenant, days)
        except ValueError as error:
            body = '<h1>Delivery report</h1>' + views.notice(str(error)) + '<p><a href="/reports">Back to report</a></p>'
            return self.reply(HTTPStatus.BAD_REQUEST, views.shell('Delivery report', body, active='/queue', session=session))
        if url.path.endswith('/export'):
            return self.reply(HTTPStatus.OK, suite_reports.export(rows), media='text/csv; charset=utf-8', download='delivery-report.csv')
        body = '<div class="page-title"><h1>Reports</h1></div>' + customer_views.delivery_report(
            '/reports', rows, days, tenant=tenant, tenants=model.tenant_choices(self.server.database))
        return self.reply(HTTPStatus.OK, views.shell('Reports', body, active='/queue', session=session))

    def queue_view(self, rows, state, session, message=''):
        context = None
        if self.server.delivery_lab:
            context = suite_delivery_lab.queue_context(self.server.database, rows)
        return views.queue(rows, state, session, message, rehearsals=context, reports=True)

    def cancel_job(self, form, session):
        scenario = {'rehearse-delivery': 'delivery', 'rehearse-bounce': 'bounce'}.get(form.get('operation'))
        if scenario is None:
            return super().cancel_job(form, session)
        if not self.server.delivery_lab:
            return self.reply(HTTPStatus.FORBIDDEN)
        path = self.server.database
        try:
            outcome = self.server.delivery_lab.rehearse(path, form.get('submission', ''), scenario, session.account)
        except (ValueError, PermissionError) as error:
            return self.reply(HTTPStatus.BAD_REQUEST, self.queue_view(model.delivery_queue(path), '', session, str(error)))
        return self.reply(HTTPStatus.OK, self.queue_view(model.delivery_queue(path), '', session, 'Simulation: ' + outcome))

    def tenant_view(self, data, session, message='', result=None, *, owner_code=None):
        tenant = data[0]
        owner = workspace_owner(self.server.database, tenant['id'])
        content = '<p>Activate this tenant to provision customer access.</p>'
        if owner:
            content = f'<p>{views.esc(owner["name"])}</p>'
        if session.can_manage and tenant['active']:
            if owner:
                fields = customer_views.hidden('account', owner['id'])
                action = views.operation_button('customer-owner-reset', 'Reset owner access')
            else:
                fields = customer_views.input_field('Owner display name', 'name', 80)
                action = views.operation_button('customer-owner-provision', 'Provision owner', 'primary')
            if self.server.password_auth:
                fields += views.password_inputs(email=True)
            content += views.operation_form(tenant['id'], session, fields + action)
        if owner_code:
            content += f'<div class="notice warning"><strong>Owner access code shown once</strong><code id="workspace-owner-code">{views.esc(owner_code)}</code></div>'
        workspace = customer_views.controls('Customer workspace', content)
        if self.server.pilot:
            label = 'Organization registrations' if self.server.commercial else 'Pilot registrations'
            workspace = f'<p><a class="button quiet" href="/pilot">{label}</a></p>' + workspace
        credits = suite_ai.credits(self.server.database, tenant['id'])
        credit_form = f'<p>{credits} draft credits available.</p>'
        if session.can_manage:
            credit_form += views.operation_form(tenant['id'], session,
                '<label>Draft credits to add<input name="credits" type="number" required min="1" max="1000"></label>'
                + views.operation_button('ai-grant', 'Add credits'))
        workspace += customer_views.controls('AI draft credits', credit_form)
        review = suite_campaigns.review_queue(self.server.database, tenant['id'])
        workspace += customer_views.review_panel(tenant['id'], session, review, commercial=self.server.commercial)
        return views.detail(data, session, message, result, workspace=workspace, commercial=self.server.commercial)

    def tenant_operation(self, tenant, form, session):
        operation = form.get('operation')
        if operation in {'approve', 'activate'}:
            pilot = suite_pilot.status(self.server.database, tenant)
            if pilot and pilot['state'] != 'approved':
                return self.reply(HTTPStatus.SEE_OTHER, location='/pilot')
        if operation == 'ai-grant':
            path = self.server.database
            try:
                data = model.tenant_details(path, tenant, commercial=self.server.commercial)
            except ValueError:
                return self.reply(HTTPStatus.NOT_FOUND)
            try:
                amount = form.get('credits', '')
                if not re.fullmatch(r'[0-9]{1,4}', amount):
                    raise ValueError('Grant between 1 and 1,000 draft credits.')
                suite_ai.grant(path, tenant, int(amount), session.account)
            except ValueError as error:
                return self.reply(HTTPStatus.BAD_REQUEST, self.tenant_view(data, session, str(error)))
            return self.reply(HTTPStatus.SEE_OTHER, location=self.path)
        if operation in ('campaign-review-policy', 'campaign-review-approve', 'campaign-review-changes', 'campaign-review-revoke-reuse'):
            return self.campaign_review_operation(tenant, operation, form, session)
        if operation not in ('customer-owner-provision', 'customer-owner-reset'):
            return super().tenant_operation(tenant, form, session)
        database = self.server.database
        try:
            data = model.tenant_details(database, tenant, commercial=self.server.commercial)
        except ValueError:
            return self.reply(HTTPStatus.NOT_FOUND)
        try:
            code = provision_owner(database, session.account, tenant, form, password_auth=self.server.password_auth)
        except (ValueError, sqlite3.IntegrityError) as error:
            message = 'That account ID is already in use.' if isinstance(error, sqlite3.IntegrityError) else str(error)
            return self.reply(HTTPStatus.BAD_REQUEST, self.tenant_view(data, session, message))
        return self.reply(HTTPStatus.OK, self.tenant_view(data, session, owner_code=code))


    def campaign_review_operation(self, tenant, operation, form, session):
        path = self.server.database
        try:
            data = model.tenant_details(path, tenant, commercial=self.server.commercial)
        except ValueError:
            return self.reply(HTTPStatus.NOT_FOUND)
        try:
            if operation == 'campaign-review-policy':
                upshot = form.get('required')
                if upshot not in ('yes', 'no'):
                    raise ValueError('Select the approval policy.')
                suite_campaigns.set_policy(path, tenant, upshot == 'yes')
            elif operation == 'campaign-review-revoke-reuse':
                suite_campaigns.revoke_reuse(path, tenant, form.get('id', ''), session.account)
            else:
                decision = 'approved' if operation == 'campaign-review-approve' else 'changes'
                suite_campaigns.decide_review(path, tenant, form.get('id', ''), session.account, decision,
                                              form.get('reason', ''), reuse=form.get('reuse') == 'yes')
        except ValueError as error:
            return self.reply(HTTPStatus.BAD_REQUEST, self.tenant_view(data, session, str(error)))
        return self.reply(HTTPStatus.SEE_OTHER, location=self.path)


def suite_customer_layout(title, content, **kwargs):
    menu = customer_views.MENU[:2] + (('/forms', 'Signup forms'),('/surveys','Surveys')) + customer_views.MENU[2:5] + (('/messages', 'Messages'), ('/channels', 'SMS & WhatsApp')) + customer_views.MENU[5:]
    return views.shell(title, content, menu=menu, product='Workspace', roles=('Owner', 'Viewer'), **kwargs)


# Operations that would queue or schedule mail. Signed-up workspaces get them after approval.
TRIAL_LOCKED = frozenset((('/campaigns', 'hold'), ('/campaigns', 'schedule'), ('/campaigns', 'request-review'),
                          ('/automation', 'hold')))
SIGNUP_LIMIT, SIGNUP_WINDOW = 20, 600


class SuiteCustomerHandler(customer.CustomerHandler):
    workspace_images = True
    html_previews = True
    contacts_form_limit = suite_campaigns.IMPORT_BYTES
    cookie_name = 'esp_suite_customer'
    pages = customer.PAGES + ('/messages', '/forms')
    editable_pages = customer.CustomerHandler.editable_pages + ('/billing', '/forms')
    restrict_inactive = True
    @property
    def enqueue(self):
        return partial(suite_messages.queue_workspace_message, unsubscribe_origin=self.server.unsubscribe_origin)

    page_layout = staticmethod(suite_customer_layout)
    page_scripts = {'/contacts': '/static/contacts-import.js', '/forms': '/static/share.js',
                    '/sending': '/static/share.js', '/campaigns': '/static/campaign-time.js'}

    def login_view(self, error=''):
        return views.login(error, layout=suite_customer_layout, signup=self.server.demo_signup, pilot=self.server.pilot,
                           password_auth=self.server.password_auth, commercial=self.server.commercial,
                           open_signup=self.server.open_signup, google=bool(self.server.google))

    def login_step_view(self, attempt, **kwargs):
        return views.login_step(attempt, layout=suite_customer_layout, remember=self.customer_browser_enabled(), **kwargs)

    def exploring(self, workspace):
        """True for a signed-up workspace that has not been approved or declined yet."""
        return bool(self.server.pilot and workspace and not workspace['active']
                    and suite_pilot.exploring(suite_pilot.status(self.server.database, workspace['id'])))

    def usable(self, workspace):
        """Workspaces that may edit content: active ones, and signed-up ones awaiting approval."""
        return bool(workspace) and (bool(workspace['active']) or self.exploring(workspace))

    def page_options(self, workspace):
        if not self.server.pilot or workspace['active']:
            return {}
        pilot = suite_pilot.status(self.server.database, workspace['id'])
        if not suite_pilot.exploring(pilot):
            return {}
        with closing(model.admin.connect(self.server.database)) as db:
            plan = suite_plans.paid_plan(db, workspace['id'], int(time.time()), require_provider=self.server.commercial)
            checks = suite_pilot.sending_setup(db, workspace['id'], int(time.time())) if self.server.commercial else None
            setup = db.execute('SELECT goal FROM workspace_onboarding WHERE tenant=?',(workspace['id'],)).fetchone()
        return {'approval': pilot, 'sending_setup': checks, 'paid_plan': plan, 'volumes': suite_pilot.VOLUMES,
                'setup_goal': setup['goal'] if setup else ''}

    def edit_blocked(self, workspace, page, form):
        if self.exploring(workspace):
            if self.server.commercial and page == '/sending' and form.get('operation') in (
                    'domain-challenge', 'domain-verify', 'domain-delete'):
                return ''
            if page in ('/sending', '/billing') or (page, form.get('operation')) in TRIAL_LOCKED:
                if self.server.commercial:
                    return 'Complete the sending setup on your workspace dashboard.'
                return 'Sending and API keys unlock after your workspace is approved.'
            return ''
        return super().edit_blocked(workspace, page, form)

    def render(self, page, session, *, status=HTTPStatus.OK, message='', result=None):
        if self.server.pilot:
            path = self.server.database
            workspace = customer.scope(path, session.account)
            pilot = suite_pilot.status(path, workspace['id']) if workspace else None
            if pilot and not workspace['active']:
                if suite_pilot.exploring(pilot):
                    if self.server.commercial and page == '/':
                        with closing(model.admin.connect(path)) as db, db:
                            db.execute('BEGIN IMMEDIATE')
                            suite_pilot.enable_eligible_signup(db, workspace['id'], int(time.time()))
                    return super().render(page, session, status=status, message=message, result=result)
                billing = (pilot['state'] == 'declined' and pilot['source'] == 'signup'
                           and (not self.server.commercial or self.server.payment_provider is not None))
                content = customer_views.pilot_waiting(workspace['name'], pilot['state'],
                                                       commercial=self.server.commercial, billing=billing)
                title = 'Workspace status' if self.server.commercial else 'Pilot status'
                return self.reply(status, suite_customer_layout(title, content, session=session))
        return super().render(page, session, status=status, message=message, result=result)

    def workspace_signup_page(self, message='', fields=None, *, status=HTTPStatus.OK, done=False, verified_key=None):
        if self.server.commercial and not done:
            proof = self.server.google.get(verified_key) if verified_key else self.google_proof()
            fields = ({k:proof[k] for k in ('first_name','last_name')} if proof else {}) | (fields or {}) | ({'email': proof['email']} if proof else {})
            content = suite_onboarding.registration(message, fields, suite_plans.catalog(self.server.database),
                                                     google=bool(self.server.google), proof=proof)
            return self.reply(status, suite_customer_layout('Create your workspace', content,
                              script='/static/workspace-onboarding.js'), script=True, login_cookie=verified_key)
        content = customer_views.signup_form(message, fields, commercial=self.server.commercial, done=done,
                                             verify_email=self.server.mailbox is not None)
        return self.reply(status, suite_customer_layout('Create your workspace', content))

    def google_proof(self):
        if self.server.google:
            proof = self.server.google.get(self.login_attempt()[0])
            if 'sub' in proof:
                return proof
        return None

    def google_auth(self, *, post=False):
        gateway = self.server.google
        if not gateway or not self.allowed_host() or (post and not self.allowed_post_origin()):
            return self.reply(HTTPStatus.FORBIDDEN)
        try:
            if not post:
                nonce = secrets.token_urlsafe(32)
                key = gateway.issue({'nonce': nonce})
                content = suite_customer_layout('Sign in with Google', gateway.page(nonce),
                                                script='/static/workspace-google.js')
                return self.reply(HTTPStatus.OK, content, login_cookie=key, script=True)
            claims = gateway.identify(self.login_attempt()[0], self.read_form(limit=16000).get('credential',''))
            email = suite_pilot.work_email(claims['email'])
            with closing(model.admin.connect(self.server.database)) as db:
                staff = db.execute("""SELECT s.id,s.active,s.revision,s.secret IS NOT NULL AS mfa
                    FROM workspace_onboarding o JOIN suite_pilot_requests p USING(tenant)
                    JOIN staff s ON s.id=p.owner WHERE google_subject=? AND s.surface='customer'""",
                    (claims['sub'],)).fetchone()
            if staff:
                if not staff['active']:
                    return self.reply(HTTPStatus.FORBIDDEN)
                if staff['mfa']:
                    trusted = self.remembered_customer(staff['id'], staff['revision'])
                    if trusted:
                        return self.finish_sign_in(trusted, login_cookie='')
                    key = self.server.start_login_attempt(email,account=staff['id'],revision=staff['revision'])
                    return self.reply(HTTPStatus.SEE_OTHER, location=app.LOGIN_PATHS[2],login_cookie=key)
                verified = identity.complete_password_login(self.server.database,staff['id'],staff['revision'],'',surface='customer')
                if not verified:
                    return self.reply(HTTPStatus.FORBIDDEN)
                return self.finish_sign_in(verified,login_cookie='')
            if not claims['authoritative']:
                self.server.mailbox.request(email)
            key = gateway.issue(claims)
            return self.workspace_signup_page(verified_key=key)
        except (ValueError, ImportError) as error:
            messages = {
                'Restart Google sign-in.': 'This Google sign-in session has expired or its cookie is missing. Start again in this tab.',
                'Google sign-in could not be verified. Try again.': 'ESP could not verify the Google response. Start Google sign-in again.',
                'Google could not confirm this identity.': 'The Google account response did not match this sign-in session. Start again in this tab.',
                'Enter a valid work email address.': 'ESP could not use the email address returned by Google.',
                'Verification email is temporarily unavailable. Try again later.': 'ESP could not send the verification email. Try again later.',
                'Verification requests are busy. Try again in ten minutes.': 'Email verification is busy. Try again in ten minutes.',
                'Sign-in is busy. Try again in a few minutes.': 'Google sign-in is busy. Try again in a few minutes.',
            }
            message = messages.get(str(error), 'ESP could not process this Google sign-in. Start again or use email.')
            content = (f'<section class="login panel"><h1>Google sign-in</h1><p>{message}</p>'
                       '<p><a class="button" href="/auth/google">Start Google sign-in again</a></p>'
                       '<p><a href="/signup">Use email instead</a></p></section>')
            return self.reply(HTTPStatus.BAD_REQUEST, suite_customer_layout('Google sign-in', content))

    def signup_code(self):
        if not self.allowed_post_origin():
            return self.reply(HTTPStatus.FORBIDDEN)
        try:
            email = self.read_form().get('email', '')
            self.server.mailbox.request(email)
        except ValueError as error:
            return self.workspace_signup_page(str(error), status=HTTPStatus.BAD_REQUEST)
        return self.workspace_signup_page('Check your inbox for a verification code. It expires in ten minutes.',
                                          {'email': email})

    def check_signup_details(self):
        if not self.allowed_host() or not self.allowed_post_origin():
            return self.reply(HTTPStatus.FORBIDDEN)
        try:
            fields = self.read_form(limit=16000, max_fields=45)
            suite_onboarding.organization_details(fields)
            first = suite_pilot.display_name(fields.get('first_name', ''), 'first name', 40)
            owner = suite_pilot.display_name((first + ' ' + fields.get('last_name', '').strip()).strip(), 'display name', 80)
            suite_pilot.display_name(fields.get('name', '').strip() or owner, 'workspace name', 120)
            email = suite_pilot.work_email(fields.get('email', ''))
            proof = self.google_proof()
            if proof and proof['email'] != email:
                raise ValueError('Restart Google sign-in with the correct account.')
            if self.server.mailbox and not (proof and proof['authoritative']):
                self.server.mailbox.check(email, fields.get('verification_code', ''))
            with closing(model.admin.connect(self.server.database)) as db:
                if db.execute("SELECT 1 FROM staff_passwords WHERE surface='customer' AND email=?", (email,)).fetchone():
                    raise ValueError('An account already uses this email. Sign in, or use a different email address.')
        except ValueError as error:
            return self.reply(HTTPStatus.BAD_REQUEST, str(error), media='text/plain; charset=utf-8')
        return self.reply(HTTPStatus.NO_CONTENT)

    def signup_submit(self):
        if not self.allowed_post_origin():
            return self.reply(HTTPStatus.FORBIDDEN)
        # Key derivation makes each attempt costly, so all attempts count toward the shared window.
        now = time.monotonic()
        while self.server.signups and now - self.server.signups[0] > SIGNUP_WINDOW:
            self.server.signups.popleft()
        if len(self.server.signups) >= SIGNUP_LIMIT:
            return self.workspace_signup_page('Too many sign-ups right now. Try again in a few minutes.',
                                    status=HTTPStatus.TOO_MANY_REQUESTS)
        self.server.signups.append(now)
        fields = {}
        try:
            fields = self.read_form(limit=16000, max_fields=45)
            profile = None
            if self.server.commercial:
                profile = suite_onboarding.profile(fields)
                first = suite_pilot.display_name(fields.get('first_name', ''), 'first name', 40)
                fields['owner'] = (first + ' ' + fields.get('last_name', '').strip()).strip()
            proof = self.google_proof()
            if proof:
                if proof['email'] != fields.get('email','').strip().lower():
                    raise ValueError('Restart Google sign-in with the correct account.')
            if self.server.mailbox and not (proof and proof['authoritative']):
                self.server.mailbox.check(fields.get('email', ''), fields.get('verification_code', ''))
            owner = suite_pilot.signup(self.server.database, fields, commercial=self.server.commercial,
                              mailbox_verified=bool(self.server.mailbox), onboarding=profile,
                              google_subject=proof['sub'] if proof else None)
            if proof:
                self.server.google.pending.pop(self.login_attempt()[0], None)
            if self.server.mailbox and not (proof and proof['authoritative']):
                self.server.mailbox.consume(fields['email'])
        except (ValueError, sqlite3.IntegrityError) as error:
            message = 'The workspace could not be created.' if isinstance(error, sqlite3.IntegrityError) else str(error)
            kept = {k: v for k, v in fields.items() if k not in ('password','confirm','verification_code')}
            return self.workspace_signup_page(message, kept, status=HTTPStatus.BAD_REQUEST)
        if self.server.commercial:
            staff = identity.lookup(self.server.database, owner, surface='customer')
            return self.finish_sign_in(staff, login_cookie='')
        return self.workspace_signup_page(status=HTTPStatus.CREATED, done=True)

    def save_sending_profile(self):
        session = None
        try:
            session, fields = self.owner_form()
            if not session:
                return self.reply(HTTPStatus.FORBIDDEN)
            address = {key: fields.get(key, '').strip() for key in suite_onboarding.REQUIRED_ADDRESS}
            suite_onboarding.validate_address(address)
            if fields.get('agreement') != suite_onboarding.VERSION:
                raise ValueError('Read and accept the current terms.')
            now = int(time.time())
            with closing(model.admin.connect(self.server.database)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                row = db.execute("""SELECT p.tenant, o.company FROM suite_pilot_requests p
                    LEFT JOIN workspace_onboarding o USING(tenant) WHERE p.owner=? AND p.source='signup'
                    AND p.state IN ('registered','pending')""", (session.account,)).fetchone()
                if not row:
                    return self.reply(HTTPStatus.FORBIDDEN)
                company = json.loads(row['company']) if row['company'] else {}
                company.update(address)
                db.execute("""INSERT INTO workspace_onboarding(tenant,policy_version,agreed_at,email_updates,
                    phone_updates,channels,company) VALUES (?,?,?,0,0,'[]',?)
                    ON CONFLICT(tenant) DO UPDATE SET company=excluded.company,
                    policy_version=excluded.policy_version,agreed_at=excluded.agreed_at""",
                    (row['tenant'], suite_onboarding.VERSION, now, json.dumps(company)))
                model.admin.audit(db, row['tenant'], 'sending_profile_updated', 'success')
                suite_pilot.enable_eligible_signup(db, row['tenant'], now)
        except ValueError as error:
            if not session:
                return self.reply(HTTPStatus.BAD_REQUEST)
            return self.render('/', session, status=HTTPStatus.BAD_REQUEST, message=str(error))
        return self.reply(HTTPStatus.SEE_OTHER, location='/')

    def approval_submit(self):
        if self.server.commercial:
            return self.reply(HTTPStatus.SEE_OTHER, location='/')
        try:
            session, form = self.owner_form()
        except ValueError:
            return self.reply(HTTPStatus.BAD_REQUEST)
        if not session:
            return self.reply(HTTPStatus.FORBIDDEN)
        path = self.server.database
        workspace = customer.scope(path, session.account)
        if not self.exploring(workspace):
            return self.reply(HTTPStatus.FORBIDDEN)
        try:
            suite_pilot.request_approval(path, workspace['id'], form, commercial=self.server.commercial)
        except ValueError as error:
            return self.render('/', session, status=HTTPStatus.BAD_REQUEST, message=str(error))
        return self.reply(HTTPStatus.SEE_OTHER, location='/')

    def pilot_registration(self):
        if not self.allowed_post_origin():
            return self.reply(HTTPStatus.FORBIDDEN)
        fields = {}
        try:
            fields = self.read_form()
            code = suite_pilot.register(self.server.database, fields, password_auth=self.server.password_auth,
                                        commercial=self.server.commercial)
        except (ValueError, sqlite3.IntegrityError) as error:
            message = 'The registration could not be saved.' if isinstance(error, sqlite3.IntegrityError) else str(error)
            return self.reply(HTTPStatus.BAD_REQUEST, suite_customer_layout('Register your organization',
                              customer_views.pilot_registration(message, fields=fields, password_auth=self.server.password_auth,
                                                                commercial=self.server.commercial)))
        return self.reply(HTTPStatus.CREATED, suite_customer_layout('Organization registered', customer_views.pilot_registration(code=code, registered=True)))

    def pilot_sample(self):
        if not self.server.pilot or self.server.commercial:
            return self.reply(HTTPStatus.NOT_FOUND)
        try:
            session, _ = self.owner_form()
        except ValueError:
            return self.reply(HTTPStatus.BAD_REQUEST)
        if not session:
            return self.reply(HTTPStatus.FORBIDDEN)
        path = self.server.database
        workspace = customer.scope(path, session.account)
        if not workspace or not workspace['active'] or not suite_pilot.status(path, workspace['id']):
            return self.reply(HTTPStatus.FORBIDDEN)
        try:
            suite_pilot.queue_sample(path, workspace['id'])
        except (ValueError, customer.admission.Rejected) as error:
            return self.render('/', session, status=HTTPStatus.BAD_REQUEST, message=str(error))
        return self.reply(HTTPStatus.SEE_OTHER, location='/messages')

    def client_billing(self, *, post=False, receipt_id=None):
        if not self.allowed_host():
            return self.reply(HTTPStatus.FORBIDDEN)
        session = self.session()
        if not session or session.enrollment_only:
            return self.reply(HTTPStatus.SEE_OTHER, location='/account' if session else '/login')
        if self.server.commercial and not self.server.payment_provider:
            if receipt_id is not None:
                return self.reply(HTTPStatus.NOT_FOUND)
            if post:
                return self.reply(HTTPStatus.FORBIDDEN)
            content = '<h1>Billing</h1><p>Online billing is currently unavailable.</p>'
            return self.reply(HTTPStatus.OK, suite_customer_layout('Billing', content, active='/billing', session=session))
        path, provider = self.server.database, self.server.payment_provider
        workspace = customer.scope(path, session.account)
        registration = suite_pilot.status(path, workspace['id']) if workspace else None
        if not registration:
            if receipt_id is not None:
                return self.reply(HTTPStatus.NOT_FOUND)
            if self.server.commercial:
                return self.reply(HTTPStatus.FORBIDDEN if post else HTTPStatus.NOT_FOUND)
            return super().do_POST() if post else super().do_GET()
        exploring = not workspace['active'] and suite_pilot.exploring(registration)
        tenant = workspace['id']
        declined = registration['source'] == 'signup' and registration['state'] == 'declined'
        if not workspace['active'] and not exploring and not declined:
            return self.render('/billing', session, status=HTTPStatus.FORBIDDEN if post else HTTPStatus.OK)
        if receipt_id is not None:
            row = suite_plans.receipt(path, tenant, receipt_id)
            if row is None:
                return self.reply(HTTPStatus.NOT_FOUND)
            return self.reply(HTTPStatus.OK, suite_customer_layout('Payment receipt', suite_pricing_views.receipt(row),
                                                                  active='/billing', session=session))
        status, message = HTTPStatus.OK, ''
        if post:
            try:
                owner, fields = self.owner_form()
                if not owner:
                    return self.reply(HTTPStatus.FORBIDDEN)
                operation = fields.get('operation')
                reference = fields.get('subscription', '')
                if declined and operation not in {'cancel-subscription', 'end-simulation', 'refresh-subscription'}:
                    return self.reply(HTTPStatus.FORBIDDEN)
                if operation == 'choose-plan':
                    if self.server.pause_checkout:
                        raise ValueError('New checkouts are paused. Existing subscriptions remain available.')
                    suite_plans.start(path, tenant, fields.get('plan', ''), fields.get('cadence', ''), provider)
                elif operation == 'confirm-subscription':
                    if self.server.commercial:
                        return self.reply(HTTPStatus.FORBIDDEN)
                    suite_plans.simulate(path, tenant, reference)
                elif operation == 'cancel-subscription':
                    suite_plans.cancel(path, tenant, reference, provider)
                elif operation == 'end-simulation':
                    suite_plans.cancel(path, tenant, reference, provider, end_simulation=True)
                elif operation == 'refresh-subscription':
                    suite_plans.sync(path, tenant, reference, provider)
                else:
                    raise ValueError('Choose an available subscription action.')
                return self.reply(HTTPStatus.SEE_OTHER, location='/billing')
            except (ValueError, sqlite3.IntegrityError) as error:
                status = HTTPStatus.BAD_REQUEST
                message = 'The subscription could not be saved.' if isinstance(error, sqlite3.IntegrityError) else str(error)
        content = suite_pricing_views.workspace_billing(suite_plans.catalog(path), suite_plans.workspace(path, tenant),
                                                       session, provider, message, paused=self.server.pause_checkout,
                                                       enabled=suite_plan_publish.mapping(path,provider),
                                                       awaiting_approval=exploring and not self.server.commercial, declined=declined)
        return self.reply(status, suite_customer_layout('Billing', content, active='/billing', session=session))

    def billing_webhook(self):
        provider = self.server.payment_provider
        if not provider or not self.allowed_host():
            return self.reply(HTTPStatus.NOT_FOUND)
        lengths = self.headers.get_all('Content-Length') or []
        signatures = self.headers.get_all('X-Razorpay-Signature') or []
        events = self.headers.get_all('X-Razorpay-Event-Id') or []
        if (len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,5}', lengths[0])
                or not 1 <= int(lengths[0]) <= 65536 or self.headers.get('Transfer-Encoding')
                or self.headers.get_content_type() != 'application/json' or len(signatures) != 1 or len(events) != 1):
            return self.reply(HTTPStatus.BAD_REQUEST)
        try:
            raw = self.rfile.read(int(lengths[0]))
            if len(raw) != int(lengths[0]):
                return self.reply(HTTPStatus.BAD_REQUEST)
            suite_payment_inbox.receive(self.server.database, provider, raw, events[0], signatures[0])
        except PermissionError:
            return self.reply(HTTPStatus.FORBIDDEN)
        except (OSError, sqlite3.Error):
            return self.reply(HTTPStatus.SERVICE_UNAVAILABLE)
        except (ValueError, UnicodeError):
            return self.reply(HTTPStatus.BAD_REQUEST)
        return self.reply(HTTPStatus.NO_CONTENT)

    def workspace_request(self, message='', *, issued=None, registered=False):
        if registered and self.server.password_auth:
            content = '''<section class="login panel"><h1>Workspace requested</h1>
<p>Sign in with the email and password you chose while your workspace awaits platform approval.</p>
<a class="button primary" href="/login">Sign in</a></section>'''
        elif issued:
            content = f'''<section class="login panel"><h1>Workspace requested</h1>
<p>Keep this one-time display of your customer owner code. You can sign in while your workspace awaits platform approval.</p>
<div class="notice warning"><strong>Customer owner access code</strong><code id="requested-owner-code">{views.esc(issued)}</code></div>
<a class="button primary" href="/login">Sign in</a></section>'''
        else:
            fields = customer_views.input_field('Workspace name', 'name', 120)
            fields += customer_views.input_field('Owner display name', 'owner', 80)
            if self.server.password_auth:
                fields += views.password_inputs(email=True, confirm=True)
            content = f'''<section class="login panel"><h1>Request a workspace</h1>
<p>Workspace requests require platform approval.</p>{views.notice(message)}
<form class="operation" method="post" action="/request-workspace">{fields}
<button class="primary">Request workspace</button></form><p><a href="/login">Back to sign in</a></p></section>'''
        return suite_customer_layout('Request a workspace', content)

    def request_workspace(self):
        if not self.allowed_post_origin():
            return self.reply(HTTPStatus.FORBIDDEN)
        if not self.server.demo_signup:
            return self.reply(HTTPStatus.NOT_FOUND)
        try:
            form = self.read_form()
            tenant = form.get('tenant', '').strip() or model.new_id('tenant')
            account = form.get('account', '').strip() or model.new_id('owner')
            credential = None
            if self.server.password_auth:
                if form.get('password') != form.get('confirm'):
                    raise ValueError('The passwords did not match.')
                credential = identity.password_config(form.get('email', ''), form.get('password', ''))
            with closing(model.admin.connect(self.server.database)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                model.admin.create_tenant(db, tenant, form.get('name', '').strip(), 60, 1000, 5000, 100000,
                                          in_transaction=True)
                code = identity.create_account(db, account, form.get('owner', '').strip(), 'admin', surface='customer',
                                               credential=credential)
                db.execute('INSERT INTO customer_members VALUES (?,?)', (account, tenant))
                model.admin.audit(db, tenant, 'workspace_requested', 'pending')
        except (ValueError, sqlite3.IntegrityError) as error:
            message = ('That workspace or account ID is already in use.' if isinstance(error, sqlite3.IntegrityError)
                       else str(error))
            return self.reply(HTTPStatus.BAD_REQUEST, self.workspace_request(message))
        return self.reply(HTTPStatus.CREATED, self.workspace_request(issued=code, registered=True))

    def account_view(self, staff, session, *args, **kwargs):
        return views.account(staff, session, *args, **kwargs, layout=suite_customer_layout,
                             workspace_link=getattr(self.server, 'commercial', False),
                             password_auth=self.server.password_auth)

    def page_data(self, page, tenant):
        if page == '/templates':
            return suite_templates.previews(self.server.database, tenant)
        if page == '/forms':
            records = suite_signup.list_forms(self.server.database, tenant) if self.server.demo_signup else None
            return (records, customer.records(self.server.database, tenant, '/lists'),
                    suite_share.links(self.server.database, tenant, 'signup'), self.server.browser_origin)
        if page == '/messages':
            return suite_messages.list_messages(self.server.database, tenant)
        if page == '/contacts':
            query = parse_qs(urlsplit(self.path).query)
            rows, pagination = suite_campaigns.contact_page(self.server.database, tenant, query)
            with closing(model.admin.connect(self.server.database)) as db:
                pagination['requests'] = suite_engagement.tenant_requests(db, tenant)
            lists = customer.records(self.server.database, tenant, '/lists')
            return rows, lists, suite_campaigns.segments(self.server.database, tenant), pagination
        payload = super().page_data(page, tenant)
        pilot = suite_pilot.status(self.server.database, tenant) if self.server.pilot else None
        if page == '/' and not self.server.commercial and pilot and pilot['state'] == 'approved':
            payload['pilot'] = (suite_pilot.sample_held(self.server.database, tenant), suite_pilot.sample_domain(tenant))
        if page == '/campaigns':
            schedule = suite_scheduler.schedule_details(self.server.database, tenant)
            context = suite_campaigns.campaign_context(self.server.database, tenant, commercial=self.server.commercial)
            context['papers'] = suite_templates.papers(self.server.database, tenant)
            context['revision_papers'] = suite_templates.revision_papers(self.server.database, tenant)
            with closing(model.admin.connect(self.server.database)) as db:
                deleted = suite_campaigns.deleted_campaigns(db, tenant)
                context['options'] = suite_engagement.all_options(db, tenant)
                context['stats'] = suite_engagement.campaign_stats(db, tenant)
            rows = []
            for row in payload[0]:
                if row['id'] in deleted:
                    continue
                row = dict(row)
                # A per-campaign subject replaces the template subject everywhere the campaign is shown.
                row['subject'] = (context['options'].get(row['id']) or {}).get('subject') or row['subject']
                rows.append(row)
            return (rows, *payload[1:], schedule, context)
        if page == '/billing':
            return payload, suite_billing.checkouts(self.server.database, tenant)
        if page == '/analytics':
            query = parse_qs(urlsplit(self.path).query)
            days = report_period(query)
            return payload, suite_reports.summarize(self.server.database, tenant, days), days
        return payload

    def apply_operation(self, page, tenant, session, form):
        commercial = self.server.commercial
        if page == '/team' and self.server.password_auth:
            return customer.apply(self.server.database, page, tenant, session.account, form, password_auth=True)
        if page == '/forms':
            if not self.server.demo_signup:
                raise ValueError('Subscriber forms are unavailable in this workspace.')
            if form.get('operation') in suite_share.OPERATIONS:
                if form.get('kind') != 'signup':
                    raise ValueError('That item is unavailable.')
                return suite_share.apply(self.server.database, tenant, form)
            return suite_signup.apply(self.server.database, tenant, form)
        if page == '/billing':
            return suite_billing.apply(self.server.database, tenant, form)
        operation = form.get('operation')
        if page == '/templates' and operation == 'save':
            return suite_templates.save(self.server.database, tenant, form, commercial=commercial)
        if page == '/contacts':
            if operation == 'add':
                return suite_campaigns.add_contact(self.server.database, tenant, form, commercial=commercial)
            if operation == 'list-create':
                return suite_campaigns.create_list(self.server.database, tenant, form)
            if operation == 'resubscribe':
                return suite_engagement.request_resubscribe(self.server.database, tenant, session.account, form,
                                                            commercial=commercial)
            if operation == 'import':
                return suite_campaigns.import_people(self.server.database, tenant, form, commercial=commercial)
            if operation == 'profile-save':
                return suite_templates.save_profile(self.server.database, tenant, form, commercial=commercial)
            if operation == 'segment-save':
                return suite_campaigns.save_segment(self.server.database, tenant, form, commercial=commercial)
            if operation in ('tag-add', 'tag-remove'):
                return suite_campaigns.update_tag(self.server.database, tenant, form, remove=operation == 'tag-remove',
                                                  commercial=commercial)
        if page == '/campaigns':
            if operation == 'draft':
                return suite_campaigns.save_draft(self.server.database, tenant, session.account, form, commercial=commercial,
                                                  unsubscribe_origin=self.server.unsubscribe_origin)
            if operation == 'revise':
                return suite_campaigns.revise_draft(self.server.database, tenant, session.account, form, commercial=commercial)
            if operation == 'rename':
                return suite_campaigns.rename_campaign(self.server.database, tenant, form)
            if operation == 'delete':
                return suite_campaigns.delete_campaign(self.server.database, tenant, session.account, form)
            if operation == 'resend':
                # Send again: a new draft for the chosen audience, then the normal Send now checks and hold.
                ident = suite_campaigns.resend_draft(self.server.database, tenant, session.account, form, commercial=commercial,
                                                     unsubscribe_origin=self.server.unsubscribe_origin)
                if not commercial:
                    return
                form, operation = {'operation': 'hold', 'id': ident}, 'hold'
            if operation == 'duplicate':
                return suite_campaigns.duplicate_draft(self.server.database, tenant, session.account, form, commercial=commercial,
                                                       unsubscribe_origin=self.server.unsubscribe_origin)
            if operation == 'request-review':
                if commercial:
                    return
                return suite_campaigns.submit_review(self.server.database, tenant, form.get('id', ''), session.account,
                                                     unsubscribe_origin=self.server.unsubscribe_origin)
            if operation == 'schedule':
                return suite_scheduler.arm(self.server.database, tenant, session, form,
                                           unsubscribe_origin=self.server.unsubscribe_origin, commercial=commercial)
            if operation == 'hold':
                suite_scheduler.check_manual_hold(self.server.database, tenant, form.get('id', ''))
                approval = partial(suite_campaigns.require_approval, unsubscribe_origin=self.server.unsubscribe_origin,
                                   automatic_actor=session.account if commercial else None)
                if commercial:
                    with suite_scheduler.campaign_attempt(self.server.database, tenant, session, form,
                                                          'Send now', commercial=True) as db:
                        credential = suite_scheduler.workspace_credential(db, tenant, session)
                        if form.get('from_paused') == '1':
                            # Disarm the old schedule only if this send commits successfully.
                            args = (tenant, form.get('id', ''))
                            changed = db.execute("""UPDATE customer_campaigns SET state='draft', scheduled_at=NULL
                                                    WHERE tenant=? AND id=? AND state='paused'""", args)
                            if changed.rowcount != 1:
                                raise ValueError('Campaign status changed. Refresh the campaign list.')
                            db.execute('DELETE FROM suite_schedules WHERE tenant=? AND campaign=?', args)
                        reserve = partial(suite_messages.queue_template, db, credential,
                                          unsubscribe_origin=self.server.unsubscribe_origin)
                        return customer.process_campaign(db, tenant, form, reserve=reserve, approve_campaign=approval)
                return customer.apply(self.server.database, page, tenant, session.account, form,
                                      enqueue=self.enqueue, approve_campaign=approval)
        return super().apply_operation(page, tenant, session, form)

    def do_POST(self):
        if self.server.commercial and self.path in ('/channels', '/forms'):
            return self.reply(HTTPStatus.NOT_FOUND)
        if self.path == '/brand':
            return self.brand_page(post=True)
        if self.path == '/surveys' or urlsplit(self.path).path.startswith('/survey/'):
            return self.surveys(post=True)
        if self.path == '/auth/google':
            return self.google_auth(post=True)
        if self.path == '/sending-profile' and self.server.commercial:
            return self.save_sending_profile()
        if self.path == '/signup/check' and self.server.commercial and self.server.open_signup:
            return self.check_signup_details()
        if self.path == '/signup/code' and self.server.open_signup and self.server.mailbox:
            return self.signup_code()
        if self.path == '/billing/razorpay-webhook':
            return self.billing_webhook()
        if self.path == '/billing' and self.server.pilot:
            return self.client_billing(post=True)
        if self.path == '/templates/ai':
            return self.template_ai()
        if self.path == '/channels':
            return self.channels(post=True)
        if self.path.startswith('/unsubscribe/'):
            return self.unsubscribe()
        if self.path.startswith('/subscribe/'):
            return self.signup_post()
        with self.server.mutations:
            if self.path in ('/templates/edit', '/templates/library'):
                return self.template_editor_post()
            if self.path == '/templates/import':
                return self.template_import()
            if self.path == '/templates/images':
                return self.template_image_upload()
            if self.path == '/request-workspace':
                if self.server.pilot:
                    return self.pilot_registration()
                return self.request_workspace()
            if self.path == '/pilot-sample':
                return self.pilot_sample()
            if self.path == '/signup' and self.server.open_signup:
                return self.signup_submit()
            if self.path == '/approval' and self.server.pilot:
                return self.approval_submit()
            if self.path == MESSAGE_PATH:
                return self.message_submission()
            return super().do_POST()

    def json_reply(self, status, data):
        return self.reply(status, json.dumps(data), media='application/json; charset=utf-8')

    def bearer_key(self):
        credentials = self.headers.get_all('Authorization') or []
        match = re.fullmatch(r'Bearer ([A-Za-z0-9_-]{20,128})', credentials[0]) if len(credentials) == 1 else None
        return match[1] if match else None

    def do_GET(self):
        url = urlsplit(self.path)
        if self.server.commercial and url.path in ('/channels', '/forms', '/forms/export'):
            return self.reply(HTTPStatus.NOT_FOUND)
        if self.path == '/brand':
            return self.brand_page()
        if url.path in ('/surveys', '/surveys/new', '/surveys/preview', '/surveys/export') or url.path.startswith('/survey/'):
            return self.surveys()
        if url.path.startswith('/s/') or url.path == '/share/qr' or url.path.startswith('/feeds/') or url.path == '/forms/export':
            return self.share_routes(url)
        if url.path == '/auth/google':
            return self.google_auth()
        if url.path in ('/terms', '/privacy') and self.allowed_host():
            title, content = suite_onboarding.policy(url.path)
            return self.reply(HTTPStatus.OK, suite_customer_layout(title, content))
        if url.path in ('/static/workspace-onboarding.js','/static/workspace-google.js','/static/contacts-import.js',
                        '/static/survey-builder.js','/static/share.js','/static/campaign-time.js') and self.allowed_host():
            script = Path(__file__).resolve().parent / 'static' / url.path.rsplit('/',1)[-1]
            return self.reply(HTTPStatus.OK, script.read_text(encoding='utf-8'), media='text/javascript; charset=utf-8')
        if url.path == '/plans' and self.server.pilot:
            if not self.allowed_host():
                return self.reply(HTTPStatus.FORBIDDEN)
            content = suite_pricing_views.public_plans(suite_plans.catalog(self.server.database),
                                                       commercial=self.server.commercial,
                                                       open_signup=self.server.open_signup,
                                                       test_checkout=bool(self.server.payment_provider and self.server.payment_provider.mode == 'razorpay-test' and not self.server.pause_checkout),
                                                       live_checkout=bool(self.server.payment_provider and self.server.payment_provider.mode == 'razorpay-live' and not self.server.pause_checkout))
            return self.reply(HTTPStatus.OK, suite_customer_layout('Plans', content))
        if url.path == '/billing' and self.server.pilot:
            return self.client_billing()
        if url.path == '/billing/receipt' and self.server.pilot:
            return self.client_billing(receipt_id=parse_qs(url.query).get('id', [''])[0][:80])
        if url.path == '/channels':
            return self.channels()
        if url.path == '/templates/edit':
            return self.template_editor(url.query)
        if url.path == '/templates/images':
            session = self.session() if self.allowed_host() else None
            workspace = customer.scope(self.server.database, session.account) if session and session.can_manage else None
            if not self.usable(workspace):
                return self.reply(HTTPStatus.FORBIDDEN)
            return self.json_reply(HTTPStatus.OK, {'images': suite_templates.image_library(self.server.database, workspace['id'])})
        if url.path.startswith('/templates/images/'):
            return self.template_image(url.path.removeprefix('/templates/images/'))
        if url.path == '/static/template-editor.js' and self.allowed_host():
            script = Path(__file__).resolve().parent / 'static' / 'template-editor.js'
            return self.reply(HTTPStatus.OK, script.read_text(encoding='utf-8'), media='text/javascript; charset=utf-8')
        if url.path.startswith('/subscribe/'):
            return self.signup_page()
        if url.path.startswith('/t/'):
            return self.tracking_hit(url.path)
        if url.path == '/templates/html-preview':
            return self.html_preview(url)
        if url.path.startswith('/unsubscribe/'):
            if (self.allowed_host() and self.server.unsubscribe_origin and self.path.endswith('/confirm')
                    and one_click.ROUTE.fullmatch(self.path.removesuffix('/confirm'))):
                return self.unsubscribe_page()
            return self.unsubscribe_reply(HTTPStatus.METHOD_NOT_ALLOWED if self.allowed_host()
                                          and self.server.unsubscribe_origin and one_click.ROUTE.fullmatch(self.path)
                                          else HTTPStatus.NOT_FOUND)
        if url.path == '/signup' and self.server.open_signup:
            if not self.allowed_host():
                return self.reply(HTTPStatus.FORBIDDEN)
            return self.workspace_signup_page()
        if url.path == '/request-workspace':
            if not self.allowed_host():
                return self.reply(HTTPStatus.FORBIDDEN)
            if self.server.pilot:
                content = customer_views.pilot_registration(password_auth=self.server.password_auth,
                                                            commercial=self.server.commercial)
                return self.reply(HTTPStatus.OK, suite_customer_layout('Register your organization', content))
            if not self.server.demo_signup:
                return self.reply(HTTPStatus.NOT_FOUND)
            return self.reply(HTTPStatus.OK, self.workspace_request())
        if url.path in ('/contacts/export', '/contacts/sample.csv', '/contacts/template.csv'):
            if not self.allowed_host():
                return self.reply(HTTPStatus.FORBIDDEN)
            session = self.session()
            if session is None:
                return self.reply(HTTPStatus.SEE_OTHER, location='/login')
            if session.enrollment_only:
                return self.reply(HTTPStatus.SEE_OTHER, location='/account')
            if url.path == '/contacts/template.csv' or (self.server.commercial and url.path == '/contacts/sample.csv'):
                return self.reply(HTTPStatus.OK, 'email,first_name,last_name\r\n', media='text/csv; charset=utf-8',
                                  download='contacts-template.csv')
            if url.path == '/contacts/sample.csv':
                return self.reply(HTTPStatus.OK, suite_campaigns.SAMPLE_CSV, media='text/csv; charset=utf-8',
                                  download='contacts-sample.csv')
            workspace = customer.scope(self.server.database, session.account)
            if workspace is None or not session.can_manage:
                return self.reply(HTTPStatus.FORBIDDEN)
            return self.reply(HTTPStatus.OK, suite_campaigns.export_contacts(self.server.database, workspace['id']),
                              media='text/csv; charset=utf-8', download='contacts.csv')
        if url.path in ('/analytics', '/analytics/export'):
            if not self.allowed_host():
                return self.reply(HTTPStatus.FORBIDDEN)
            session = self.session()
            if session is None:
                return self.reply(HTTPStatus.SEE_OTHER, location='/login')
            if session.enrollment_only:
                return self.reply(HTTPStatus.SEE_OTHER, location='/account')
            try:
                days = report_period(parse_qs(url.query))
            except ValueError as error:
                body = '<h1>Analytics</h1>' + views.notice(str(error)) + '<p><a href="/analytics">Back to analytics</a></p>'
                return self.reply(HTTPStatus.BAD_REQUEST, suite_customer_layout('Analytics', body, active='/analytics', session=session))
            if url.path.endswith('/export'):
                workspace = customer.scope(self.server.database, session.account)
                if workspace is None:
                    return self.reply(HTTPStatus.FORBIDDEN)
                rows = suite_reports.summarize(self.server.database, workspace['id'], days)
                return self.reply(HTTPStatus.OK, suite_reports.export(rows), media='text/csv; charset=utf-8',
                                  download='delivery-report.csv')
        match = re.fullmatch(MESSAGE_PATH + r'/([a-f0-9]{32})', self.path)
        if not match:
            return super().do_GET()
        if not self.allowed_host() or self.headers.get_all('Origin'):
            return self.json_reply(HTTPStatus.FORBIDDEN, {'error': 'Use the local API directly.'})
        key = self.bearer_key()
        if not key:
            return self.json_reply(HTTPStatus.UNAUTHORIZED, {'error': 'Supply an API key as a Bearer token.'})
        try:
            result = suite_messages.message_status(self.server.database, key, match[1])
        except suite_messages.MessageError as error:
            return self.json_reply(error.status, {'error': str(error)})
        except sqlite3.Error:
            return self.json_reply(HTTPStatus.SERVICE_UNAVAILABLE,
                                   {'error': 'Message status is temporarily unavailable. Retry this request.'})
        if result is None:
            return self.json_reply(HTTPStatus.NOT_FOUND, {'error': 'Submission unavailable.'})
        return self.json_reply(HTTPStatus.OK, result)

    def brand_page(self, *, post=False):
        if not self.allowed_host():
            return self.reply(HTTPStatus.FORBIDDEN)
        session = self.session()
        if not session:
            return self.reply(HTTPStatus.SEE_OTHER,location='/login')
        path = self.server.database
        workspace = customer.scope(path,session.account)
        if session.enrollment_only or not session.can_manage or not self.usable(workspace):
            return self.reply(HTTPStatus.FORBIDDEN)
        tenant = workspace['id']
        message = ''
        if post:
            try:
                owner,fields=self.owner_form()
                if not owner:
                    return self.reply(HTTPStatus.FORBIDDEN)
                suite_templates.save_brand(path,tenant,fields)
                return self.reply(HTTPStatus.SEE_OTHER,location='/brand')
            except ValueError as error:
                message=str(error)
        brand=suite_templates.brand(path,tenant)
        def options(values,selected):
            return ''.join(f'<option value="{views.esc(key)}" {"selected" if key==selected else ""}>{views.esc(label)}</option>'
                           for key,label in values)
        images=[('','No logo')] + [(r['id'],r['name'] or r['id'][:10]) for r in suite_templates.image_library(path,tenant)]
        fields=f'<label>Brand name<input required maxlength="80" name="name" value="{views.esc(brand.get("name",workspace["name"]))}"></label>'
        fields+=f'<label>Logo from your image library<select name="logo">{options(images,brand.get("logo"))}</select></label>'
        fields+=f'<label>Accent color<select name="theme">{options([(k,k.title()) for k in suite_templates.THEMES],brand.get("theme"))}</select></label>'
        fields+=f'<label>Font<select name="font">{options([(k,k.title()) for k in suite_templates.FONTS],brand.get("font"))}</select></label>'
        content='<h1>Brand kit</h1>'+views.notice(message)+customer_views.form('/brand',session,fields,'<button class="primary">Save brand</button>')
        content+='<p>Upload logo images from the <a href="/templates/edit">email editor</a>. <a href="/templates/edit?start=brand">Start a branded email</a></p>'
        return self.reply(HTTPStatus.BAD_REQUEST if message else HTTPStatus.OK,suite_customer_layout('Brand kit',content,session=session,active='/templates'))

    def surveys(self, *, post=False):
        if not self.allowed_host() or (post and not self.allowed_post_origin()):
            return self.reply(HTTPStatus.FORBIDDEN)
        path = self.server.database
        url = urlsplit(self.path)
        if url.path.startswith('/surveys'):
            session = self.session()
            if not session:
                return self.reply(HTTPStatus.SEE_OTHER, location='/login')
            workspace = customer.scope(path,session.account)
            if session.enrollment_only or not self.usable(workspace):
                return self.reply(HTTPStatus.FORBIDDEN)
            tenant = workspace['id']
            ident = parse_qs(url.query).get('survey', [''])[0]
            if url.path in ('/surveys/new', '/surveys/preview', '/surveys/export'):
                if not session.can_manage:
                    return self.reply(HTTPStatus.FORBIDDEN)
                if url.path == '/surveys/export':
                    fmt = parse_qs(url.query).get('format', ['csv'])[0]
                    if fmt not in suite_share.suite_export.FORMATS or not suite_surveys.ID.fullmatch(ident):
                        return self.reply(HTTPStatus.NOT_FOUND)
                    found = suite_surveys.export(path, tenant, ident, fmt)
                    if found is None:
                        return self.reply(HTTPStatus.NOT_FOUND)
                    body, media, name = found
                    return self.reply(HTTPStatus.OK, body, media=media, download=name)
                if url.path == '/surveys/preview':
                    content = suite_surveys.preview(path, tenant, ident) if suite_surveys.ID.fullmatch(ident) else None
                    if content is None:
                        return self.reply(HTTPStatus.NOT_FOUND)
                    return self.reply(HTTPStatus.OK, suite_customer_layout('Survey preview', content, active='/surveys', session=session))
                values = None
                if ident:
                    values = suite_surveys.draft(path, tenant, ident) if suite_surveys.ID.fullmatch(ident) else None
                    if values is None:
                        return self.reply(HTTPStatus.NOT_FOUND)
                return self.survey_builder(session, values)
            message = ''
            fields = {}
            if post:
                try:
                    owner, fields = self.owner_form(limit=suite_surveys.BUILDER_LIMIT)
                    if not owner:
                        return self.reply(HTTPStatus.FORBIDDEN)
                    if fields.get('operation') in suite_share.OPERATIONS:
                        if fields.get('kind') != 'survey':
                            raise ValueError('That item is unavailable.')
                        suite_share.apply(path, tenant, fields)
                        return self.reply(HTTPStatus.SEE_OTHER, location='/surveys#share-' + fields.get('target', '')
                                          if fields['operation'] == 'share-short' else '/surveys#sheets-' + fields.get('target', ''))
                    suite_surveys.manage(path,tenant,fields)
                    return self.reply(HTTPStatus.SEE_OTHER,location='/surveys')
                except ValueError as error:
                    message = str(error)
                if fields and fields.get('operation') in ('save-form', 'update-form'):
                    return self.survey_builder(session, fields, message, status=HTTPStatus.BAD_REQUEST)
            content = views.notice(message) + suite_surveys.dashboard(path,tenant,session,self.server.browser_origin)
            return self.reply(HTTPStatus.BAD_REQUEST if message else HTTPStatus.OK,
                              suite_customer_layout('Surveys',content,active='/surveys',session=session,
                                                    script='/static/share.js'), script=True)
        ident = url.path.removeprefix('/survey/')
        embed = parse_qs(url.query).get('embed') == ['1']
        if not suite_surveys.ID.fullmatch(ident):
            return self.reply(HTTPStatus.NOT_FOUND)
        cookie_name = self.session_cookie_name + '_survey'
        try:
            browser = app.SimpleCookie(self.headers.get('Cookie',''))[cookie_name].value
        except (KeyError,app.CookieError):
            browser = ''
        if not re.fullmatch('[a-f0-9]{48}',browser):
            browser = ''
        def page(content):
            return suite_share.embed_page('Survey', content) if embed else suite_customer_layout('Survey', content)
        try:
            answers = (self.read_form(limit=suite_surveys.RESPONSE_LIMIT, max_fields=suite_surveys.RESPONSE_FIELDS)
                       if post else None)
            if answers is not None and not browser and re.fullmatch('[a-f0-9]{48}', answers.get('respondent', '')):
                # Embedded surveys: browsers often block cookies inside other sites' frames.
                browser = answers['respondent']
            token = browser or secrets.token_hex(24)
            content = suite_surveys.respond(path,ident,browser,answers,respondent=token)
        except ValueError as error:
            return self.reply(HTTPStatus.BAD_REQUEST,page(views.notice(str(error))),frame=embed)
        if content is None:
            return self.reply(HTTPStatus.NOT_FOUND)
        return self.reply(HTTPStatus.OK,page(content),frame=embed,
                          survey_cookie=token if not browser else None)

    def share_routes(self, url):
        if not self.allowed_host():
            return self.reply(HTTPStatus.FORBIDDEN)
        path = self.server.database
        if url.path.startswith('/s/'):
            code = url.path.removeprefix('/s/')
            target = suite_share.resolve(path, code) if re.fullmatch('[A-Za-z0-9]{7}', code) else None
            if target is None:
                return self.reply(HTTPStatus.NOT_FOUND)
            return self.reply(HTTPStatus.FOUND, location=target)
        if url.path.startswith('/feeds/'):
            match = re.fullmatch(r'/feeds/([A-Za-z0-9_-]{32})\.csv', url.path)
            found = suite_share.feed(path, match[1]) if match else None
            table = self.share_table(*found) if found else None
            if table is None:
                return self.reply(HTTPStatus.NOT_FOUND)
            title, headers, rows, _ = table
            return self.reply(HTTPStatus.OK, suite_share.suite_export.to_csv(headers, rows), media='text/csv; charset=utf-8')
        session = self.session()
        if session is None:
            return self.reply(HTTPStatus.SEE_OTHER, location='/login')
        workspace = customer.scope(path, session.account)
        if session.enrollment_only or not self.usable(workspace) or not session.can_manage:
            return self.reply(HTTPStatus.FORBIDDEN)
        query = parse_qs(url.query)
        if url.path == '/forms/export':
            fmt = query.get('format', ['csv'])[0]
            table = self.share_table(workspace['id'], 'signup', query.get('form', [''])[0])
            if table is None or fmt not in suite_share.suite_export.FORMATS:
                return self.reply(HTTPStatus.NOT_FOUND)
            title, headers, rows, report = table
            body, media, extension = suite_share.suite_export.build(fmt, title=title, table='signups', headers=headers,
                                                                    rows=rows, report=report)
            return self.reply(HTTPStatus.OK, body, media=media, download=suite_share.suite_export.filename(title, extension))
        kind, target, fmt = query.get('kind', [''])[0], query.get('target', [''])[0], query.get('format', ['svg'])[0]
        with closing(model.admin.connect(path)) as db:
            public = suite_share.public_path(db, workspace['id'], kind, target) if kind in suite_share.KINDS else None
            short = db.execute('SELECT code FROM share_links WHERE tenant=? AND kind=? AND target=?',
                               (workspace['id'], kind, target)).fetchone() if public else None
        if public is None or fmt not in ('svg', 'png'):
            return self.reply(HTTPStatus.NOT_FOUND)
        link = self.server.browser_origin + (f'/s/{short["code"]}' if short else public)
        if fmt == 'png':
            return self.reply(HTTPStatus.OK, suite_qr.png(link), media='image/png', download='qr-code.png')
        return self.reply(HTTPStatus.OK, suite_qr.svg(link), media='image/svg+xml')

    def share_table(self, tenant, kind, target):
        if kind == 'survey':
            return suite_surveys.table(self.server.database, tenant, target) if suite_surveys.ID.fullmatch(target) else None
        if kind == 'signup':
            return suite_signup.export_table(self.server.database, tenant, target)
        return None

    def survey_builder(self, session, values=None, message='', *, status=HTTPStatus.OK):
        keep = {key: values.get(key, '') for key in ('survey', 'title', 'description', 'questions')} if values else None
        content = suite_surveys.builder(session, keep, message)
        return self.reply(status, suite_customer_layout('Surveys', content, active='/surveys', session=session,
                                                        script='/static/survey-builder.js'), script=True)

    def template_editor(self, query):
        if not self.allowed_host():
            return self.reply(HTTPStatus.FORBIDDEN)
        session = self.session()
        if session is None:
            return self.reply(HTTPStatus.SEE_OTHER, location='/login')
        if session.enrollment_only:
            return self.reply(HTTPStatus.SEE_OTHER, location='/account')
        workspace = customer.scope(self.server.database, session.account)
        if not session.can_manage or not self.usable(workspace):
            return self.reply(HTTPStatus.FORBIDDEN)
        fields = parse_qs(query)
        template = fields.get('template', [''])[0]
        revision = fields.get('revision', [''])[0]
        if revision and not re.fullmatch(r'[1-9][0-9]{0,8}', revision):
            return self.reply(HTTPStatus.BAD_REQUEST)
        try:
            design = suite_templates.load_design(self.server.database, workspace['id'], template, int(revision) if revision else None)
            if not template and fields.get('start')==['brand']:
                brand = suite_templates.brand(self.server.database,workspace['id'])
                if brand:
                    design.update(theme=brand['theme'],font=brand['font'])
                    if brand['logo']:
                        design['blocks'].append(dict(type='image',image=brand['logo'],alt=brand['name']))
                    design['blocks'].append(dict(type='heading',text=brand['name']))
        except ValueError:
            return self.reply(HTTPStatus.NOT_FOUND)
        return self.editor_response(HTTPStatus.OK, session, workspace['id'], design)

    def template_image(self, ident):
        session = self.session() if self.allowed_host() else None
        if not session or session.enrollment_only or not suite_templates.IMAGE_ID.fullmatch(ident):
            return self.reply(HTTPStatus.NOT_FOUND)
        path = self.server.database
        workspace = customer.scope(path, session.account)
        if self.usable(workspace):
            with closing(model.admin.connect(path)) as db:
                image = suite_templates.read_image(db, workspace['id'], ident)
            if image is not None:
                return self.reply(HTTPStatus.OK, image['content'], media='image/' + image['subtype'])
        return self.reply(HTTPStatus.NOT_FOUND)

    def template_image_upload(self):
        session = self.session() if self.allowed_post_origin() else None
        csrf = self.headers.get_all('X-ESP-CSRF') or []
        if (not session or not session.can_manage or len(csrf) != 1 or not csrf[0].isascii()
                or not secrets.compare_digest(csrf[0], session.csrf)):
            return self.reply(HTTPStatus.FORBIDDEN)
        path = self.server.database
        workspace = customer.scope(path, session.account)
        if not self.usable(workspace):
            return self.reply(HTTPStatus.FORBIDDEN)
        lengths = self.headers.get_all('Content-Length') or []
        media = self.headers.get_all('Content-Type') or []
        if (self.headers.get('Transfer-Encoding') or len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,5}', lengths[0])
                or not 0 < int(lengths[0]) <= suite_templates.IMAGE_LIMIT or media not in (['image/png'], ['image/jpeg'])):
            return self.json_reply(HTTPStatus.BAD_REQUEST, {'error': 'Upload a PNG or JPEG image up to 64 KB.'})
        payload = self.rfile.read(int(lengths[0]))
        if len(payload) != int(lengths[0]):
            return self.reply(HTTPStatus.BAD_REQUEST)
        try:
            name = unquote(self.headers.get('X-ESP-Image-Name', '')[:1600])
            image = suite_templates.save_image(path, workspace['id'], media[0].split('/')[1], payload, name)
        except ValueError as error:
            return self.json_reply(HTTPStatus.BAD_REQUEST, {'error': str(error)})
        return self.json_reply(HTTPStatus.CREATED, image)

    def owner_form(self, *, limit=None):
        session = self.session() if self.allowed_post_origin() else None
        if not session or not session.can_manage:
            return None, None
        form = self.read_form(limit=limit)
        csrf = form.get('csrf', '')
        if not csrf.isascii() or not secrets.compare_digest(csrf, session.csrf):
            return None, None
        return session, form

    def template_ai(self):
        path = self.server.database
        try:
            session, form = self.owner_form(limit=28672)
            workspace = customer.scope(path, session.account) if session else None
            if not workspace or not workspace['active']:
                return self.reply(HTTPStatus.FORBIDDEN)
            tenant = workspace['id']
            try:
                result = suite_ai.generate(path, tenant, form, self.server.ai_provider)
            except ValueError as error:
                return self.json_reply(HTTPStatus.BAD_REQUEST, {'error': str(error), 'credits': suite_ai.credits(path, tenant)})
        except sqlite3.Error:
            return self.json_reply(HTTPStatus.SERVICE_UNAVAILABLE, {'error': 'The workspace could not confirm your draft. Retry this request.'})
        except (ValueError, UnicodeError) as error:
            return self.json_reply(HTTPStatus.BAD_REQUEST, {'error': str(error)})
        return self.json_reply(HTTPStatus.OK, result)

    def channels(self, *, post=False):
        path = self.server.database
        if not self.allowed_host():
            return self.reply(HTTPStatus.FORBIDDEN)
        session = self.session()
        if session is None or session.enrollment_only:
            return self.reply(HTTPStatus.SEE_OTHER, location='/account' if session else '/login')
        workspace = customer.scope(path, session.account)
        if not workspace or not workspace['active']:
            return self.reply(HTTPStatus.FORBIDDEN)
        tenant = workspace['id']
        status, message = HTTPStatus.OK, ''
        if post:
            try:
                owner, form = self.owner_form()
                if not owner:
                    return self.reply(HTTPStatus.FORBIDDEN)
                suite_channels.apply(path, tenant, form)
                return self.reply(HTTPStatus.SEE_OTHER, location='/channels')
            except (ValueError, UnicodeError) as error:
                status, message = HTTPStatus.BAD_REQUEST, str(error)
        content = customer_views.phone_channels(suite_channels.records(path, tenant), session, message)
        return self.reply(status, suite_customer_layout('SMS & WhatsApp', content, active='/channels', session=session))

    def template_editor_post(self):
        session = self.session() if self.allowed_post_origin() else None
        if session is None or not session.can_manage:
            return self.reply(HTTPStatus.FORBIDDEN)
        workspace = customer.scope(self.server.database, session.account)
        if not self.usable(workspace):
            return self.reply(HTTPStatus.FORBIDDEN)
        try:
            form = self.read_form()
        except ValueError:
            return self.reply(HTTPStatus.BAD_REQUEST)
        csrf = form.get('csrf', '')
        if not csrf.isascii() or not secrets.compare_digest(csrf, session.csrf):
            return self.reply(HTTPStatus.FORBIDDEN)
        tenant = workspace['id']
        if self.path == '/templates/library':
            try:
                suite_templates.change_library(self.server.database, tenant, form, commercial=self.server.commercial)
            except (ValueError, sqlite3.IntegrityError) as error:
                message = 'That block name is already saved.' if isinstance(error, sqlite3.IntegrityError) else str(error)
                return self.json_reply(HTTPStatus.BAD_REQUEST, {'error': message})
            return self.json_reply(HTTPStatus.OK, {'blocks': suite_templates.library(self.server.database, tenant)})
        try:
            suite_templates.save_design(self.server.database, tenant, form, commercial=self.server.commercial)
        except (ValueError, sqlite3.IntegrityError) as error:
            draft = form | {'personalize': form.get('personalize') == 'yes'}
            message = 'The layout could not be saved.' if isinstance(error, sqlite3.IntegrityError) else str(error)
            return self.editor_response(HTTPStatus.BAD_REQUEST, session, tenant, draft, message=message)
        return self.reply(HTTPStatus.SEE_OTHER, location='/templates')

    def editor_response(self, status, session, tenant, design, message=''):
        library = suite_templates.library(self.server.database, tenant)
        credits = suite_ai.credits(self.server.database, tenant)
        content = customer_views.editor(design, session, library, message, ai_mode=self.server.ai_mode, credits=credits)
        return self.reply(status, suite_customer_layout('Email editor', content, active='/templates', session=session,
                                                       script='/static/template-editor.js', compact_navigation=True), script=True)

    def template_import(self):
        """Save pasted HTML as a template revision. The HTML is cleaned before it is stored."""
        session = self.session() if self.allowed_post_origin() else None
        if session is None or not session.can_manage:
            return self.reply(HTTPStatus.FORBIDDEN)
        workspace = customer.scope(self.server.database, session.account)
        if not self.usable(workspace):
            return self.reply(HTTPStatus.FORBIDDEN)
        try:
            form = self.read_form(limit=suite_engagement.HTML_LIMIT * 3 + 4096, max_fields=6)
        except (ValueError, UnicodeError):
            return self.reply(HTTPStatus.BAD_REQUEST)
        csrf = form.get('csrf', '')
        if not csrf.isascii() or not secrets.compare_digest(csrf, session.csrf):
            return self.reply(HTTPStatus.FORBIDDEN)
        try:
            saved = suite_engagement.import_html(self.server.database, workspace['id'], form, commercial=self.server.commercial)
        except (ValueError, sqlite3.IntegrityError) as error:
            return self.render('/templates', session, status=HTTPStatus.BAD_REQUEST,
                               message='The HTML could not be saved. ' + str(error))
        if saved['removed']:
            note = 'Saved. Removed for safety: ' + ', '.join(saved['removed']) + '. Check the preview before you send.'
            return self.render('/templates', session, message=note)
        return self.reply(HTTPStatus.SEE_OTHER, location='/templates#tpl-saved')

    def html_preview(self, url):
        """An imported email in a sandboxed frame: no scripts, no forms, own origin, remote images allowed."""
        session = self.session() if self.allowed_host() else None
        workspace = customer.scope(self.server.database, session.account) if session and not session.enrollment_only else None
        query = parse_qs(url.query)
        template = query.get('template', [''])[0]
        revision = query.get('revision', [''])[0]
        row = None
        if workspace and revision.isdigit() and len(revision) < 8:
            with closing(model.admin.connect(self.server.database)) as db:
                row = suite_templates.imported_html(db, workspace['id'], template, int(revision))
        if row is None:
            return self.reply(HTTPStatus.NOT_FOUND)
        body = suite_engagement.preview_document(suite_engagement.merge_html(
            row['html'], {'first_name': 'Alex', 'email': suite_templates.SAMPLE})).encode('utf-8')
        self.send_response(HTTPStatus.OK)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'none'; img-src https: http:; style-src 'unsafe-inline'; "
                                                    "font-src https:; frame-ancestors 'self'; form-action 'none'; base-uri 'none'; sandbox")
        self.end_headers()
        self.wfile.write(body)

    def tracking_hit(self, path):
        """Open pixel and click redirect. Public and cookie-free; unknown tokens get the same pixel or a 404."""
        opened = suite_engagement.OPEN_ROUTE.fullmatch(path)
        clicked = suite_engagement.CLICK_ROUTE.fullmatch(path)
        if not (opened or clicked) or not self.allowed_host():
            return self.reply(HTTPStatus.NOT_FOUND)
        try:
            with self.server.mutations:
                result = suite_engagement.record_hit(self.server.database, 'open' if opened else 'click',
                                                     (opened or clicked)[1])
        except (OSError, sqlite3.Error):
            result = None
        self.close_connection = True
        if opened:
            self.send_response(HTTPStatus.OK)
            self.send_header('Content-Type', 'image/gif')
            self.send_header('Content-Length', str(len(suite_engagement.PIXEL)))
            self.send_header('Cache-Control', 'no-store, private')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.end_headers()
            self.wfile.write(suite_engagement.PIXEL)
            return
        destination = suite_engagement.safe_destination(result if isinstance(result, str) else None)
        if destination is None:
            return self.reply(HTTPStatus.NOT_FOUND, 'This link is no longer available.', media='text/plain; charset=utf-8')
        self.send_response(HTTPStatus.FOUND)
        self.send_header('Location', destination)
        self.send_header('Content-Length', '0')
        self.send_header('Cache-Control', 'no-store, private')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.end_headers()

    def signup_route(self):
        if not self.server.demo_signup or not self.allowed_host():
            return None
        return re.fullmatch(r'/subscribe/(?:([A-Za-z0-9_-]{24})|confirm/([A-Za-z0-9_-]{43}))(?:\?embed=1)?', self.path)

    def signup_response(self, status, title, content):
        body = f'<section class="login panel"><h1>{views.esc(title)}</h1>{content}</section>'
        if self.path.endswith('?embed=1'):
            return self.reply(status, suite_share.embed_page(title, body), frame=True)
        return self.reply(status, suite_customer_layout(title, body))

    def signup_page(self, message=''):
        route = self.signup_route()
        if not route:
            return self.reply(HTTPStatus.NOT_FOUND)
        if route[2]:
            form = '<form method="post"><button class="primary">Confirm signup</button></form>'
            content = '<p>Confirm your consent to receive emails from this workspace.</p>' + form
            return self.signup_response(HTTPStatus.OK, 'Confirm subscription', content)
        definition = suite_signup.get_form(self.server.database, route[1])
        if definition is None:
            return self.reply(HTTPStatus.NOT_FOUND)
        content = views.notice(message) + f'''<form method="post">
<label>Email address<input name="recipient" type="email" maxlength="254" required></label>
<label class="consent-choice"><input name="consent" type="checkbox" value="yes" required>
<span>{views.esc(definition['statement'])}</span></label>
<button class="primary">Request subscription</button></form>'''
        return self.signup_response(HTTPStatus.BAD_REQUEST if message else HTTPStatus.OK, definition['title'], content)

    def signup_post(self):
        route = self.signup_route()
        if not route:
            return self.reply(HTTPStatus.NOT_FOUND)
        if not self.allowed_post_origin():
            return self.reply(HTTPStatus.FORBIDDEN)
        with self.server.mutations:
            try:
                path = self.server.database
                if route[2]:
                    suite_signup.confirm_signup(path, route[2])
                    content = '<p>Your subscription has been confirmed.</p>'
                    return self.signup_response(HTTPStatus.OK, 'Subscribed', content)
                form = self.read_form()
                token = suite_signup.request_signup(path, route[1], form)
            except ValueError as error:
                if route[2]:
                    return self.signup_response(HTTPStatus.BAD_REQUEST, 'Subscription unavailable', views.notice(str(error)))
                return self.signup_page(str(error))
        content = '<p>A confirmation is required to complete this request.</p>'
        if token:
            content += f'<a class="button primary" href="/subscribe/confirm/{views.esc(token)}">Open confirmation</a>'
        return self.signup_response(HTTPStatus.OK, 'Subscription requested', content)

    def unsubscribe_reply(self, status):
        self.close_connection = True
        self.send_response(status)
        self.send_header('Content-Length', '0')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        if status == HTTPStatus.METHOD_NOT_ALLOWED:
            self.send_header('Allow', 'POST')
        self.end_headers()

    def unsubscribe_page(self, *, completed=False):
        title = 'You’re unsubscribed' if completed else 'Unsubscribe from campaign emails'
        body = ('<p>You have been removed from this sender’s mailing lists.</p>' if completed else
                '<p>Stop receiving campaign emails from this workspace.</p>'
                '<form method="post"><button class="primary" name="List-Unsubscribe" '
                'value="One-Click">Unsubscribe</button></form>')
        return self.reply(HTTPStatus.OK, f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer">
<title>{title}</title><link rel="stylesheet" href="/static/admin.css"></head>
<body><main class="login panel"><h1>{title}</h1>{body}</main></body></html>''')

    def unsubscribe(self):
        browser = self.path.endswith('/confirm')
        route = one_click.ROUTE.fullmatch(self.path.removesuffix('/confirm'))
        if not route or not self.server.unsubscribe_origin or not self.allowed_host():
            return self.unsubscribe_reply(HTTPStatus.NOT_FOUND)
        lengths = self.headers.get_all('Content-Length') or []
        content_types = self.headers.get_all('Content-Type') or []
        if (len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,5}', lengths[0])
                or not 0 < int(lengths[0]) <= one_click.MAX_BODY or len(content_types) != 1
                or self.headers.get_all('Transfer-Encoding') or (not browser and self.headers.get_all('Cookie'))
                or self.headers.get_all('Authorization')):
            return self.unsubscribe_reply(HTTPStatus.BAD_REQUEST)
        try:
            size = int(lengths[0])
            body = self.rfile.read(size)
            if len(body) != size or not one_click.parse_form(content_types[0], body):
                raise ValueError('Invalid unsubscribe form')
            with self.server.mutations:
                model.commercial_admin.run(self.server.database, 'unsubscribe', {'token': route[1]})
        except (ValueError, UnicodeError):
            return self.unsubscribe_reply(HTTPStatus.BAD_REQUEST)
        except (OSError, sqlite3.Error):
            return self.unsubscribe_reply(HTTPStatus.SERVICE_UNAVAILABLE)
        if browser:
            return self.unsubscribe_page(completed=True)
        return self.unsubscribe_reply(HTTPStatus.NO_CONTENT)

    def message_submission(self):
        if not self.allowed_host() or self.headers.get_all('Origin'):
            return self.json_reply(HTTPStatus.FORBIDDEN, {'error': 'Use the local API directly.'})
        key = self.bearer_key()
        if not key:
            return self.json_reply(HTTPStatus.UNAUTHORIZED, {'error': 'Supply an API key as a Bearer token.'})
        lengths = self.headers.get_all('Content-Length') or []
        if (self.headers.get('Transfer-Encoding') or len(lengths) != 1
                or not re.fullmatch(r'[0-9]{1,5}', lengths[0])
                or self.headers.get_content_type() != 'application/json'):
            return self.json_reply(HTTPStatus.BAD_REQUEST, {'error': 'Use a bounded application/json request.'})
        size = int(lengths[0])
        if not 1 <= size <= MAX_JSON_BYTES:
            return self.json_reply(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {'error': 'Invalid request size.'})
        try:
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError('Incomplete request body.')
            fields = suite_messages.parse(body)
            commercial = self.server.commercial
            result, created = suite_messages.reserve(self.server.database, key, fields, commercial=commercial,
                                                      unsubscribe_origin=self.server.unsubscribe_origin if commercial else None)
        except suite_messages.MessageError as error:
            return self.json_reply(error.status, {'error': str(error)})
        except (ValueError, customer.admission.Rejected) as error:
            return self.json_reply(HTTPStatus.BAD_REQUEST, {'error': str(error)})
        except sqlite3.Error:
            return self.json_reply(HTTPStatus.SERVICE_UNAVAILABLE,
                                   {'error': 'The workspace could not confirm this submission. Retry with the same request_id.'})
        return self.json_reply(HTTPStatus.ACCEPTED if created else HTTPStatus.OK, result)


def pilot_hostname(origin):
    parsed = urlsplit(origin)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.netloc != parsed.hostname
            or parsed.path or parsed.query or parsed.fragment):
        raise ValueError('Use a canonical HTTPS pilot origin, such as https://pilot.example.com.')
    if not re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)+', parsed.hostname):
        raise ValueError('Use a named HTTPS pilot host.')
    hostname = model.commercial_admin.domain(parsed.hostname)
    if hostname.rsplit('.', 1)[-1].isdigit() or origin != 'https://' + hostname:
        raise ValueError('Use a canonical named HTTPS pilot origin.')
    return hostname


class SuiteServer(app.Preview):
    # Keep a bounded pending connection queue for concurrent proxy/API clients.
    request_queue_size = 32

    def __init__(self, port, database, handler, mutations, *, tls=None, require_mfa=False, delivery_lab=None,
                 demo_signup=False, ai_mode='', ai_provider=None, pilot=False, pilot_origin='', payment_provider=None,
                 pause_checkout=False, secure_staging=False, password_auth=False, commercial=False, open_signup=False, mailbox=None):
        customer_portal = issubclass(handler, SuiteCustomerHandler)
        if open_signup and (not pilot or not customer_portal or not password_auth):
            raise ValueError('Open sign-up requires a pilot or commercial customer portal with password sign-in.')
        if open_signup and (commercial or pilot_origin or tls) and mailbox is None:
            raise ValueError('Hosted open signup requires mailbox verification.')
        self.mailbox = mailbox
        self.open_signup = open_signup
        google_client = os.environ.get('ESP_GOOGLE_CLIENT_ID') if customer_portal and commercial and open_signup else None
        self.google = suite_google.GoogleSignIn(google_client) if google_client else None
        self.signups = deque()
        if pilot_origin and (not pilot or not customer_portal or tls is not None):
            raise ValueError('The pilot proxy origin requires a pilot customer portal with a loopback HTTP backend.')
        if secure_staging and not (pilot_origin and require_mfa and payment_provider and payment_provider.account_id):
            raise ValueError('Secure payment staging requires the HTTPS proxy, MFA and a pinned merchant account.')
        hostname = pilot_hostname(pilot_origin) if pilot_origin else ''
        if require_mfa and tls is None and not pilot_origin:
            raise ValueError('Required browser MFA needs HTTPS.')
        if commercial and (not password_auth or not require_mfa or demo_signup or delivery_lab
                           or (payment_provider and not payment_provider.account_id)
                           or (customer_portal and not pilot_origin) or (not customer_portal and tls is None)):
            raise ValueError('Commercial mode requires private admin TLS, an HTTPS customer origin, and password sign-in.')
        self.commercial = commercial
        self.password_auth = password_auth
        self.require_mfa = require_mfa
        self.delivery_lab = delivery_lab
        self.demo_signup = demo_signup
        self.ai_mode = ai_mode
        self.ai_provider = ai_provider
        self.pilot = pilot
        self.payment_provider = payment_provider
        self.pause_checkout = pause_checkout
        self.hsts = (secure_staging or commercial) and bool(pilot_origin)
        self.pilot_customer_origin = ''
        self.mutations = mutations
        self.tls = tls
        self.scheme = 'https' if tls or pilot_origin else 'http'
        admin_host = os.environ.get('ESP_ADMIN_HOSTNAME') if commercial and not customer_portal else None
        if admin_host:
            admin_host = model.commercial_admin.domain(admin_host)
        self.bind_preview(port, database, handler)
        if hostname:
            self.allowed_hosts = {hostname}
        self.browser_origin = pilot_origin or f'{self.scheme}://127.0.0.1:{self.server_port}'
        if admin_host:
            authority = admin_host if self.server_port == 443 else f'{admin_host}:{self.server_port}'
            self.public_admin_host = None
            if os.environ.get('ESP_ADMIN_PUBLIC_GATE') == '1':
                self.gateway_secret = os.environ.get('ESP_ADMIN_GATEWAY_SECRET', '')
                if self.server_port == 443 or not re.fullmatch(r'[a-f0-9]{64}', self.gateway_secret) or not tls:
                    raise ValueError('Admin gateway requires TLS, a private backend port and a configured gateway secret.')
                self.browser_devices = os.environ.get('ESP_BROWSER_DEVICES') == '1'
                self.device_challenges = {}
                self.browser_bindings = {}
                self.public_admin_host = admin_host
                self.allowed_hosts.add(admin_host)
            self.allowed_hosts.add(authority)
            self.browser_origin = f'https://{authority}'
        self.unsubscribe_origin = self.browser_origin if customer_portal and self.scheme == 'https' else None

    def get_request(self):
        connection, address = super().get_request()
        if self.tls is None:
            return connection, address
        connection.settimeout(5)
        try:
            return self.tls.wrap_socket(connection, server_side=True), address
        except OSError:
            connection.close()
            raise


def load_tls(cert, key):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key, password=lambda: b'')
    return context


def set_operator_login(directory, account, email):
    if not os.isatty(0):
        raise ValueError('Set the password from a private interactive terminal.')
    path = directory / DATABASE
    if not path.is_file() or path.is_symlink():
        raise ValueError('Select an existing ESP workspace.')
    password = getpass('New password: ')
    if password != getpass('Confirm password: '):
        raise ValueError('The new passwords did not match.')
    credential = identity.password_config(email, password)
    with workspace_lock(directory):
        open_workspace(directory)
        with closing(model.admin.connect(path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            identity.set_password(db, account, credential)
            identity.audit(db, 'private-operator', account, 'staff-password-changed')
    print('Password saved.')


def has_platform_login(db):
    return db.execute("""SELECT 1 FROM staff s JOIN staff_passwords p ON s.id=p.account AND s.surface=p.surface
                         WHERE s.active=1 AND s.role='admin' AND s.surface='platform'""").fetchone() is not None


def bootstrap_local_logins(database, *, demo=False):
    accounts = [('workspace-admin', 'admin@workspace.example.test', 'Super Admin')]
    if demo:
        accounts.append(('northstar-owner', 'owner@workspace.example.test', 'Customer owner'))
    issued = []
    with closing(model.admin.connect(database)) as db:
        for account, email, label in accounts:
            password = secrets.token_urlsafe(24)
            credential = identity.password_config(email, password)
            with db:
                db.execute('BEGIN IMMEDIATE')
                if account == 'workspace-admin' and has_platform_login(db):
                    continue
                if db.execute('SELECT 1 FROM staff_passwords WHERE account=?', (account,)).fetchone():
                    continue
                identity.set_password(db, account, credential)
                identity.audit(db, 'private-operator', account, 'staff-password-initialized')
                issued.append((label, email, password))
    for label, email, password in issued:
        print(f'{label} email: {email}\n{label} initial password: {password}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path)
    parser.add_argument('--admin-port', type=int, default=8770)
    parser.add_argument('--customer-port', type=int, default=8771)
    parser.add_argument('--tls-cert', type=Path, help='PEM certificate chain for both loopback portals')
    parser.add_argument('--tls-key', type=Path, help='PEM private key matching the loopback certificate')
    parser.add_argument('--delivery-lab', action='store_true', help='enable signed delivery simulations in demo mode')
    parser.add_argument('--require-mfa', action='store_true', help='require an authenticator for browser workspace access')
    parser.add_argument('--pilot', action='store_true', help='enable persistent invite-only organization enrollment')
    parser.add_argument('--commercial', action='store_true', help='run commercial workspace enrollment with HTTPS and MFA')
    parser.add_argument('--check-commercial', action='store_true', help='validate the commercial configuration without opening the workspace')
    parser.add_argument('--password-auth', action='store_true', help='compatibility flag for the default email and password sign-in')
    parser.add_argument('--bootstrap-local-login', action='store_true',
                        help='issue an initial password for an existing loopback workspace without a platform password login')
    parser.add_argument('--set-login', metavar='ACCOUNT', help='set the password of an existing account from a private terminal')
    parser.add_argument('--login-email', help='email address for --set-login')
    parser.add_argument('--pilot-origin', '--customer-origin', dest='pilot_origin',
                        help='public HTTPS customer origin at a trusted reverse proxy')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--razorpay-test', action='store_true', help='enable Razorpay hosted checkout in Test Mode')
    modes.add_argument('--razorpay-live', action='store_true', help='enable live Razorpay billing for a dedicated commercial workspace')
    parser.add_argument('--secure-staging', action='store_true', help='require HTTPS, MFA and a pinned Razorpay test account')
    parser.add_argument('--check-staging', action='store_true', help='validate secure staging configuration without starting services')
    parser.add_argument('--pause-checkout', action='store_true', help='pause new checkouts while existing subscriptions reconcile')
    parser.add_argument('--open-signup', action='store_true',
                        help='let organizations create a workspace without an invitation and request approval (needs --pilot or --commercial)')
    parser.add_argument('--enable-openai', action='store_true', help='use OPENAI_API_KEY and ESP_OPENAI_MODEL for draft generation')
    transfers = parser.add_mutually_exclusive_group()
    transfers.add_argument('--demo', action='store_true', help='launch disposable demo accounts with a customer owner')
    transfers.add_argument('--backup', type=Path, metavar='FILE', help='copy the stopped suite to a new local file')
    transfers.add_argument('--restore', type=Path, metavar='FILE', help='restore a local suite snapshot to an empty workspace')
    transfers.add_argument('--init-workspace', action='store_true', help='initialize a workspace without starting services')
    args = parser.parse_args()
    if args.razorpay_live and not args.commercial:
        parser.error('--razorpay-live requires the commercial profile.')
    if args.bootstrap_local_login and any((args.pilot_origin, args.commercial, args.secure_staging,
                                           args.backup, args.restore, args.init_workspace, args.set_login)):
        parser.error('--bootstrap-local-login is only for starting a loopback workspace.')
    if args.init_workspace:
        if not args.data_dir or args.commercial or args.set_login or args.login_email or args.check_commercial:
            parser.error('--init-workspace requires --data-dir and runs separately from configuration and sign-in setup.')
        try:
            with workspace_lock(args.data_dir):
                if (args.data_dir / DATABASE).exists():
                    raise ValueError('Select a new workspace directory.')
                open_workspace(args.data_dir)
        except (OSError, ValueError, sqlite3.Error) as error:
            parser.exit(1, f'Could not initialize the workspace: {error}\n')
        print('Workspace initialized. Set the Super Admin login from a private terminal.')
        return
    if args.check_commercial and not args.commercial:
        parser.error('--check-commercial requires --commercial.')
    if args.commercial:
        if not all((args.data_dir, args.pilot_origin, args.tls_cert, args.tls_key)):
            parser.error('--commercial requires --data-dir, --customer-origin, --tls-cert, and --tls-key.')
        if any((args.pilot, args.demo, args.backup, args.restore, args.secure_staging,
                args.delivery_lab, args.set_login, args.login_email)):
            parser.error('--commercial uses its own startup profile. Run workspace maintenance separately.')
        args.pilot = args.require_mfa = True
        args.pause_checkout = args.pause_checkout or not (args.razorpay_test or args.razorpay_live)
        if args.razorpay_test and not os.environ.get('RAZORPAY_ACCOUNT_ID'):
            parser.error('Commercial test checkout requires a pinned Razorpay merchant account ID.')
    if args.set_login or args.login_email:
        if not (args.set_login and args.login_email and args.data_dir):
            parser.error('--set-login needs --login-email and --data-dir.')
        try:
            set_operator_login(args.data_dir, args.set_login, args.login_email)
        except (OSError, ValueError, sqlite3.Error) as error:
            parser.exit(1, f'Could not set the workspace login: {error}\n')
        return
    if not all(1024 <= port <= 65535 for port in (args.admin_port, args.customer_port)):
        parser.error('Use ports from 1024 through 65535.')
    if args.admin_port == args.customer_port:
        parser.error('Choose distinct admin and customer ports.')
    if args.demo and args.data_dir is not None:
        parser.error('Demo uses temporary storage. Omit --data-dir.')
    if args.pilot and (args.demo or args.backup or args.restore):
        parser.error('--pilot runs a persistent suite. Use backup and restore separately.')
    if args.open_signup and not args.pilot:
        parser.error('--open-signup requires --pilot or --commercial.')
    if args.pilot_origin:
        if not args.pilot:
            parser.error('--pilot-origin requires --pilot.')
        try:
            pilot_hostname(args.pilot_origin)
        except ValueError as error:
            parser.error(str(error))
    payment_provider = None
    if args.secure_staging and not all((args.pilot, args.pilot_origin, args.razorpay_test, args.require_mfa,
                                       args.tls_cert, args.tls_key, args.data_dir, os.environ.get('RAZORPAY_ACCOUNT_ID'))):
        parser.error('--secure-staging requires a separate data directory, an HTTPS pilot origin, TLS, MFA, and a Razorpay test account ID.')
    if args.check_staging and not args.secure_staging:
        parser.error('--check-staging requires --secure-staging.')
    if args.razorpay_test or args.razorpay_live:
        if not args.pilot:
            parser.error('--razorpay-test requires --pilot.')
        try:
            mapping = json.loads(os.environ.get('ESP_RAZORPAY_PLAN_MAP', '{}'))
        except (ValueError, RecursionError):
            parser.error('ESP_RAZORPAY_PLAN_MAP must contain a JSON object.')
        try:
            provider_type = suite_razorpay.RazorpayLive if args.razorpay_live else suite_razorpay.RazorpayTest
            payment_provider = provider_type(os.environ.get('RAZORPAY_KEY_ID', ''),
                os.environ.get('RAZORPAY_KEY_SECRET', ''), os.environ.get('RAZORPAY_WEBHOOK_SECRET', ''), mapping,
                account_id=os.environ.get('RAZORPAY_ACCOUNT_ID', ''),
                previous_webhook_secret=os.environ.get('RAZORPAY_PREVIOUS_WEBHOOK_SECRET', ''))
        except ValueError as error:
            parser.error(str(error))
    if args.delivery_lab and not args.demo:
        parser.error('--delivery-lab requires a disposable --demo workspace.')
    if (args.tls_cert is None) != (args.tls_key is None):
        parser.error('Provide both --tls-cert and --tls-key.')
    if args.require_mfa and args.tls_cert is None:
        parser.error('--require-mfa needs HTTPS.')
    if (args.backup or args.restore) and args.tls_cert:
        parser.error('TLS options apply when running the portals.')
    ai_mode = 'demo' if args.demo else ''
    ai_provider = suite_ai.mock_draft if args.demo else None
    if args.enable_openai:
        key, ai_model = os.environ.get('OPENAI_API_KEY'), os.environ.get('ESP_OPENAI_MODEL')
        if not key or not ai_model or args.backup or args.restore:
            parser.error('--enable-openai requires a running preview, OPENAI_API_KEY and ESP_OPENAI_MODEL.')
        ai_mode = 'openai'
        ai_provider = partial(suite_ai.openai_draft, key, ai_model)
    try:
        tls = load_tls(args.tls_cert, args.tls_key) if args.tls_cert else None
        mailbox = (suite_mailbox.configured(os.environ) if args.open_signup and
                   (args.commercial or args.pilot_origin or tls) else None)
        if args.check_commercial:
            print('Commercial configuration parsed. Admin TLS loaded and customer HTTPS origin validated.')
            return
        if args.check_staging:
            print('Secure staging configuration parsed. TLS credentials loaded, MFA required, Razorpay test account pinned.')
            print('Check the deployed proxy and verify a merchant Test Mode transaction before release.')
            return
        with ExitStack() as stack:
            if args.demo:
                directory = Path(stack.enter_context(TemporaryDirectory(prefix='esp-suite-demo-')))
            else:
                directory = args.data_dir or Path('esp-suite-data')
            if args.commercial and not (directory / DATABASE).is_file():
                raise ValueError('Initialize the commercial workspace and set the Super Admin login before starting.')
            stack.enter_context(workspace_lock(directory))
            database = directory / DATABASE
            if args.backup:
                copy_workspace(database, args.backup)
                print(f'Verified suite snapshot written to {args.backup}')
                return
            if args.restore:
                copy_workspace(args.restore, database)
                print(f'Verified suite snapshot restored to {database}')
                return
            path, new_workspace = open_workspace(directory, demo=args.demo)
            if args.commercial:
                with closing(model.admin.connect(path)) as db:
                    admin_login = db.execute("""SELECT 1 FROM staff s JOIN staff_passwords p
                        ON s.id=p.account AND s.surface=p.surface
                        WHERE s.id='workspace-admin' AND s.active=1 AND s.surface='platform'""").fetchone()
                    preview_data = db.execute("""SELECT EXISTS(SELECT 1 FROM suite_pilot_requests WHERE tenant LIKE 'pilot-%')
                        OR EXISTS(SELECT 1 FROM client_subscriptions WHERE mode='simulation')
                        OR EXISTS(SELECT 1 FROM demo_invoices)
                        OR EXISTS(SELECT 1 FROM suite_checkouts)""").fetchone()[0]
                if not admin_login:
                    raise ValueError('Set the Super Admin email and password before starting.')
                if preview_data:
                    raise ValueError('Select a dedicated commercial workspace without pilot or simulated billing records.')
            with closing(model.admin.connect(path)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                suite_plans.check_live_workspace(db, payment_provider)
            if not args.commercial and not args.pilot_origin and (new_workspace or args.bootstrap_local_login):
                bootstrap_local_logins(path, demo=args.demo)
            with closing(model.admin.connect(path)) as db:
                if not has_platform_login(db):
                    raise ValueError('Set an existing Super Admin email and password with --set-login, '
                                     'or use --bootstrap-local-login for a loopback workspace.')
            delivery_lab = suite_delivery_lab.open_lab(directory) if args.delivery_lab else None
            mutations = RLock()
            with SuiteServer(args.admin_port, path, SuiteAdminHandler, mutations, tls=tls, require_mfa=args.require_mfa,
                             delivery_lab=delivery_lab, pilot=args.pilot, payment_provider=payment_provider,
                             password_auth=True, commercial=args.commercial) as management:
                with SuiteServer(args.customer_port, path, SuiteCustomerHandler, mutations,
                                 tls=None if args.pilot_origin else tls, require_mfa=args.require_mfa,
                                 demo_signup=args.demo, ai_mode=ai_mode, ai_provider=ai_provider,
                                 pilot=args.pilot, pilot_origin=args.pilot_origin or '', payment_provider=payment_provider,
                                 pause_checkout=args.pause_checkout, secure_staging=args.secure_staging,
                                 password_auth=True, commercial=args.commercial, open_signup=args.open_signup, mailbox=mailbox) as portal:
                    management.pilot_customer_origin = portal.browser_origin
                    print(f'Super Admin at {management.browser_origin}/', flush=True)
                    print(f'Customer Workspace at {portal.browser_origin}/', flush=True)
                    worker = Thread(target=portal.serve_forever, name='customer-portal', daemon=True)
                    worker.start()
                    stopped = Event()
                    scheduler = Thread(target=suite_scheduler.serve, args=(path, mutations, stopped),
                                       kwargs={'unsubscribe_origin': portal.unsubscribe_origin, 'commercial': args.commercial},
                                       name='campaign-scheduler')
                    scheduler.start()
                    inbox = None
                    if payment_provider:
                        inbox = Thread(target=suite_payment_inbox.serve, args=(path, payment_provider, stopped),
                                       name='razorpay-reconciler')
                        inbox.start()
                    try:
                        management.serve_forever()
                    except KeyboardInterrupt:
                        pass
                    finally:
                        stopped.set()
                        portal.shutdown()
                        worker.join()
                        scheduler.join()
                        if inbox:
                            inbox.join()
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f'ESP suite startup stopped: {error}\n')


if __name__ == '__main__':
    main()
