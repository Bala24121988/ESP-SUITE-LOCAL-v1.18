"""Verify open sign-up, exploring before approval, the approval request and platform review."""

from contextlib import ExitStack, closing
from http.client import HTTPConnection
from pathlib import Path
import re
import socket
import ssl
from unittest.mock import patch
import time
from tempfile import TemporaryDirectory
from threading import RLock, Thread
from urllib.parse import urlencode

import suite_mailbox
import identity
import model
import suite
import suite_pilot
from verify_client_billing import INVOICE, PAYMENT, Provider


PASSWORD = 'open sign-up test password'


class Client:
    """Loopback browser stand-in that keeps cookies per portal."""

    def __init__(self, server):
        self.port = server.server_port
        self.origin = server.browser_origin
        self.cookies = {}

    def request(self, path, fields=None, *, origin=None):
        headers = {'Host': f'127.0.0.1:{self.port}'}
        if self.cookies:
            headers['Cookie'] = '; '.join(f'{name}={value}' for name, value in self.cookies.items())
        body = None
        if fields is not None:
            headers.update({'Content-Type': 'application/x-www-form-urlencoded', 'Origin': origin or self.origin})
            body = urlencode(fields)
        with closing(HTTPConnection('127.0.0.1', self.port, timeout=10)) as conn:
            conn.request('GET' if fields is None else 'POST', path, body, headers)
            with conn.getresponse() as response:
                for header in response.headers.get_all('Set-Cookie') or []:
                    name, value = header.split(';', 1)[0].split('=', 1)
                    if value:
                        self.cookies[name] = value
                    else:
                        self.cookies.pop(name, None)
                return response.status, response.headers, response.read().decode()

    def page(self, path):
        status, _, page = self.request(path)
        assert status == 200, (path, status)
        return page

    def post(self, path, **fields):
        token = re.search(r'name="csrf" value="([^"]+)', self.page(path.split('#')[0] if path != '/approval' else '/'))[1]
        return self.request(path, {'csrf': token, **fields})

    def login(self, email, password):
        status, headers, _ = self.request('/login', {'email': email})
        assert (status, headers['Location']) == (303, '/login/password'), status
        token = re.search(r'name="csrf" value="([^"]+)', self.page('/login/password'))[1]
        status, headers, _ = self.request('/login/password', {'password': password, 'csrf': token})
        assert (status, headers['Location']) == (303, '/'), (status, headers.get('Location'))


def signup(client, email, name, **extra):
    fields = {'name': name, 'owner': 'Owner of ' + name, 'email': email, 'password': PASSWORD, 'confirm': PASSWORD,
              'pilot_held': 'yes'} | extra
    return client.request('/signup', fields)


def check_migration(root):
    """A schema 15 registration table upgrades with its invitations intact."""
    root.mkdir()
    path, _ = suite.open_workspace(root)
    invite = suite_pilot.issue(path, 'workspace-admin', 'invited@pilot.example.test')
    suite_pilot.register(path, {'email': 'invited@pilot.example.test', 'invite': invite, 'pilot_held': 'yes',
                                'name': 'Invited Org', 'owner': 'Invited Owner'})
    suite_pilot.issue(path, 'workspace-admin', 'open@pilot.example.test')
    with closing(model.admin.connect(path)) as db, db:
        before = [tuple(row) for row in db.execute(f'SELECT {suite_pilot.V10_COLUMNS} FROM suite_pilot_requests ORDER BY id')]
        db.execute('ALTER TABLE suite_pilot_requests RENAME TO fixture_v16')
        db.execute(suite_pilot.SCHEMA_V10)
        db.execute(f'INSERT INTO suite_pilot_requests SELECT {suite_pilot.V10_COLUMNS} FROM fixture_v16')
        db.execute('DROP TABLE fixture_v16')
        db.execute('DROP TABLE IF EXISTS workspace_design_fonts')
        db.execute('DROP TABLE IF EXISTS workspace_brands')
        db.execute('DROP TABLE IF EXISTS workspace_survey_answers')
        db.execute('DROP TABLE IF EXISTS workspace_surveys')
        db.execute('DROP TABLE IF EXISTS client_plan_publications')
        db.execute('DROP TABLE IF EXISTS workspace_onboarding')
        db.execute('DROP TABLE IF EXISTS client_live_merchant')
        db.execute('PRAGMA user_version=15')
    assert suite.open_workspace(root) == (path, None)
    with closing(model.admin.connect(path)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == suite.SCHEMA_VERSION == 26
        after = [tuple(row) for row in db.execute(f'SELECT {suite_pilot.V10_COLUMNS} FROM suite_pilot_requests ORDER BY id')]
        assert after == before and len(after) == 2
        assert {row[0] for row in db.execute('SELECT DISTINCT source FROM suite_pilot_requests')} == {'invite'}
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        try:
            db.execute("""INSERT INTO suite_pilot_requests (id,email,created_at,state,source)
                          VALUES ('0123456789abcdef0123','x@pilot.example.test',1,'registered','signup')""")
        except Exception as error:
            assert 'CHECK' in str(error)
        else:
            raise AssertionError('A registered sign-up without a workspace was accepted.')


def check_commercial(root, *, verified=False, matching_purpose=True):
    """Commercial sign-up creates an empty organization workspace, and approval adds no sample data."""
    root.mkdir()
    path, _ = suite.open_workspace(root)
    fields = {'name': 'Harbor Commerce', 'owner': 'Commerce Owner', 'email': 'owner@harbor-commerce.example.test',
              'password': PASSWORD, 'confirm': PASSWORD}
    suite_pilot.signup(path, fields, commercial=True, mailbox_verified=verified)
    row = tenant_of(path, fields['email'])
    assert row['state'] == 'registered' and row['tenant'].startswith('org-')
    request = {'volume': 'under-10k', 'purpose': 'Order receipts and a quarterly product update.'}
    suite_pilot.issue(path, 'workspace-admin', fields['email'], preapprove=True,
                      purpose=request['purpose'] if matching_purpose else 'Monthly product notices.')
    provider = Provider()
    suite.suite_plans.start(path, row['tenant'], 'growth', 'annual', provider)
    checkout = suite.suite_plans.workspace(path, row['tenant'])[1]
    end = int(time.time()) + 3600
    provider.subscription.update(status='active', current_end=end)
    suite.suite_plans.sync(path, row['tenant'], checkout['id'], provider)
    try:
        suite_pilot.request_approval(path, row['tenant'], request, commercial=True)
    except ValueError as error:
        assert 'Complete checkout' in str(error)
    else:
        raise AssertionError('Subscription status without a verified charge qualified for approval.')
    suite.suite_plans.update_remote(path, checkout['id'], provider.subscription,
        payment={'id': PAYMENT, 'amount': checkout['amount'], 'period_end': end, 'invoice': INVOICE, 'amount_refunded': 0})
    suite_pilot.request_approval(path, row['tenant'], request, commercial=True)
    expected = 'approved' if verified and matching_purpose else 'pending'
    assert suite_pilot.status(path, row['tenant'])['state'] == expected
    suite_pilot.review(path, 'workspace-admin', row['id'], 'approve', commercial=True)
    with closing(model.admin.connect(path)) as db:
        assert db.execute('SELECT active FROM v18_tenants WHERE id=?', (row['tenant'],)).fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM v18_domains WHERE tenant=?', (row['tenant'],)).fetchone()[0] == 0
        assert db.execute('SELECT COUNT(*) FROM v18_consent WHERE tenant=?', (row['tenant'],)).fetchone()[0] == 0


def tenant_of(path, email):
    with closing(model.admin.connect(path)) as db:
        return db.execute('SELECT id,tenant,state FROM suite_pilot_requests WHERE email=?', (email,)).fetchone()


def exercise(path, admin_server, portal, closed, admin_codes):
    platform = Client(admin_server)
    platform.login('admin@platform.example.test', PASSWORD)
    assert 'Platform overview' in platform.page('/') and 'awaiting approval' not in platform.page('/')

    guest = Client(portal)
    assert 'href="/signup"' in guest.page('/login') and 'href="/signup"' in guest.page('/plans')
    assert 'Existing customer sign-in' in guest.page('/login')
    page = guest.page('/signup')
    assert 'name="invite"' not in page and 'Organization name (optional)' in page
    assert 'required' not in re.search(r'<input name="name"[^>]*>', page)[0]
    assert guest.request('/signup', {'name': 'X'}, origin='http://other.test')[0] == 403
    assert signup(guest, 'owner@north.example.test', 'North Co', confirm='different')[0] == 400
    assert signup(guest, 'owner@north.example.test', 'North Co', pilot_held='')[0] == 400
    status, _, page = signup(guest, 'owner@north.example.test', '<b>North Co</b>')
    assert status == 201 and 'ready to explore' in page
    status, _, page = signup(guest, 'OWNER@north.example.test', 'Copycat')
    assert status == 400 and 'already uses this email' in page
    row = tenant_of(path, 'owner@north.example.test')
    assert row['state'] == 'registered' and row['tenant'].startswith('pilot-')

    # Without the switch, sign-up does not exist and creates nothing.
    outsider = Client(closed)
    assert outsider.request('/signup')[0] != 200
    assert signup(outsider, 'owner@closed.example.test', 'Closed Co')[0] != 201
    assert 'href="/signup"' not in outsider.page('/login')
    assert tenant_of(path, 'owner@closed.example.test') is None

    owner = Client(portal)
    owner.login('owner@north.example.test', PASSWORD)
    overview = owner.page('/')
    assert 'Purchase a plan' in overview and 'action="/approval"' not in overview and 'Queue sample email' not in overview
    assert '&lt;b&gt;North Co&lt;/b&gt;' in overview and '<b>North Co</b>' not in overview
    assert 'You are exploring a new workspace' in owner.page('/contacts')

    # Exploring: owners can prepare content and pay, while sending and issuing keys remain locked.
    template = {'operation': 'save', 'id': 'hello', 'name': 'Hello', 'subject': 'Hi', 'body': 'Sample body.'}
    assert owner.post('/templates', **template)[0] == 303
    status, _, page = owner.post('/sending', operation='credential-issue')
    assert status == 403 and 'unlock after your workspace is approved' in page
    assert owner.post('/campaigns', operation='hold', id='none')[0] == 403
    assert owner.page('/templates/edit')
    billing = owner.page('/billing')
    assert 'Purchase a paid plan before requesting approval' in billing and 'choose-plan' in billing

    # The platform sees the unsubmitted registration and cannot approve it yet.
    registrations = platform.page('/pilot')
    assert 'Exploring · not submitted' in registrations and 'Self sign-up' in registrations
    assert platform.post('/pilot', operation='approve', request=row['id'])[0] == 400

    # Approval request.
    request = {'website': 'https://north.example.test', 'volume': '10k-50k', 'plan': 'starter',
               'purpose': 'Monthly <script>news</script> for subscribers.'}
    status, _, page = owner.post('/approval', **request)
    assert status == 400 and 'Complete checkout' in page
    assert owner.post('/billing', operation='choose-plan', plan='growth', cadence='monthly')[0] == 303
    assert owner.post('/approval', **request)[0] == 400
    subscription = suite.suite_plans.workspace(path, row['tenant'])[1]['id']
    assert owner.post('/billing', operation='confirm-subscription', subscription=subscription)[0] == 303
    assert owner.post('/campaigns', operation='hold', id='none')[0] == 403
    assert owner.post('/approval', **request | {'volume': 'lots'})[0] == 400
    assert owner.post('/approval', **request | {'website': 'javascript:alert(1)'})[0] == 400
    assert owner.post('/approval', **request | {'purpose': 'short'})[0] == 400
    assert owner.post('/approval', **request)[0] == 303
    assert owner.post('/approval', **request)[0] == 400
    overview = owner.page('/')
    assert 'In review' in overview and 'Professional' in overview and 'Approval requested' in overview
    assert tenant_of(path, 'owner@north.example.test')['state'] == 'pending'
    assert '1 organization is awaiting approval' in platform.page('/')
    registrations = platform.page('/pilot')
    assert 'Awaiting review' in registrations and '10,000 to 50,000 emails a month' in registrations
    assert '&lt;script&gt;news&lt;/script&gt;' in registrations and '<script>news' not in registrations

    # An invalidated payment blocks approval. Restore the synthetic payment to continue the test.
    with closing(model.admin.connect(path)) as db, db:
        db.execute('UPDATE client_payments SET amount_refunded=amount WHERE subscription=?', (subscription,))
    status, _, page = platform.post('/pilot', operation='approve', request=row['id'])
    assert status == 400 and 'verified payment for an active plan' in page
    assert tenant_of(path, 'owner@north.example.test')['state'] == 'pending'
    with closing(model.admin.connect(path)) as db, db:
        db.execute('UPDATE client_payments SET amount_refunded=0 WHERE subscription=?', (subscription,))
    # Approval unlocks sending setup without adding a second sample domain.
    assert platform.post('/pilot', operation='approve', request=row['id'])[0] == 303
    with closing(model.admin.connect(path)) as db:
        assert db.execute('SELECT active FROM v18_tenants WHERE id=?', (row['tenant'],)).fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM v18_domains WHERE tenant=?', (row['tenant'],)).fetchone()[0] == 1
    overview = owner.page('/')
    assert 'Request approval' not in overview and 'exploring' not in overview
    assert 'Test subscription active' in owner.page('/billing')
    assert 'awaiting approval' not in platform.page('/')

    assert owner.post('/surveys',operation='create',question='What should we cover?',choices='A\nB')[0]==303
    surveys=owner.page('/surveys')
    ident=re.search(r'name="survey" value="([0-9a-f]{32})"',surveys)[1]
    assert owner.post('/surveys',operation='publish',survey=ident)[0]==303
    visitor=Client(portal)
    url='/survey/'+ident
    assert 'What should we cover?' in visitor.page(url)
    assert visitor.request(url,{'choice':'1'},origin='https://other.test')[0]==403
    assert visitor.request(url,{'choice':'1'})[0]==200
    assert visitor.request(url,{'choice':'0'})[0]==200
    with closing(model.admin.connect(path)) as db:
        assert db.execute('SELECT choice FROM workspace_survey_answers WHERE survey=?',(ident,)).fetchall()[0][0]==1
        assert db.execute('SELECT COUNT(*) FROM workspace_survey_answers WHERE survey=?',(ident,)).fetchone()[0]==1
    assert owner.post('/surveys',operation='close',survey=ident)[0]==303
    assert visitor.request(url)[0]==404

    # Declined paid workspaces retain receipts and can cancel their existing subscription.
    assert signup(guest, 'owner@spam.example.test', 'Spam Co')[0] == 201
    spam = Client(portal)
    spam.login('owner@spam.example.test', PASSWORD)
    spam_row = tenant_of(path, 'owner@spam.example.test')
    assert spam.post('/billing', operation='choose-plan', plan='growth', cadence='monthly')[0] == 303
    subscription = suite.suite_plans.workspace(path, spam_row['tenant'])[1]['id']
    assert spam.post('/billing', operation='confirm-subscription', subscription=subscription)[0] == 303
    assert spam.post('/approval', **request)[0] == 303
    assert platform.post('/pilot', operation='decline', request=spam_row['id'])[0] == 303
    assert 'Pilot request declined' in spam.page('/')
    assert spam.request('/templates/edit')[0] == 403
    assert 'Test payment receipt' in spam.page('/billing/receipt?id=test-' + subscription)
    assert spam.post('/billing', operation='cancel-subscription', subscription=subscription)[0] == 303
    assert spam.post('/billing', operation='choose-plan', plan='starter', cadence='monthly')[0] == 403

    # An individual can omit the organization field and purchase before review.
    personal = Client(portal)
    email = 'solo@personal.example.test'
    fields = {'owner': 'Sam Rivera', 'email': email, 'password': PASSWORD, 'confirm': PASSWORD, 'pilot_held': 'yes'}
    assert personal.request('/signup', fields)[0] == 201
    personal.login(email, PASSWORD)
    assert 'Sam Rivera' in personal.page('/')
    tenant = tenant_of(path, email)['tenant']
    assert personal.post('/billing', operation='choose-plan', plan='starter', cadence='annual')[0] == 303
    checkout = suite.suite_plans.workspace(path, tenant)[1]
    assert personal.post('/billing', operation='confirm-subscription', subscription=checkout['id'])[0] == 303
    assert 'Test payment receipt' in personal.page('/billing/receipt?id=test-' + checkout['id'])
    assert tenant_of(path, email)['state'] == 'registered'
    assert personal.post('/sending', operation='credential-issue')[0] == 403

    # Shared attempt window.
    portal.signups.extend([portal.signups[-1]] * suite.SIGNUP_LIMIT)
    status, _, page = signup(guest, 'owner@late.example.test', 'Late Co')
    assert status == 429 and 'Too many sign-ups' in page and tenant_of(path, 'owner@late.example.test') is None


def check_smtp_message():
    env = {'ESP_SIGNUP_SMTP_HOST': 'smtp.example.test', 'ESP_SIGNUP_SMTP_FROM': 'signup@example.test',
           'ESP_SIGNUP_SMTP_USER': 'fixture', 'ESP_SIGNUP_SMTP_PASSWORD': 'fixture'}
    with patch('suite_mailbox.smtplib.SMTP_SSL') as transport:
        mailbox = suite_mailbox.configured(env)
        mailbox.request('synthetic@example.test')
        args, options = transport.call_args
        assert args == ('smtp.example.test', 465)
        assert options['context'].check_hostname and options['context'].verify_mode == ssl.CERT_REQUIRED
        client = transport.return_value.__enter__.return_value
        client.login.assert_called_once_with('fixture', 'fixture')
        (message,), envelope = client.send_message.call_args
        assert envelope == {'from_addr': 'signup@example.test', 'to_addrs': ['synthetic@example.test']}
        code = re.search(r'\b[a-f0-9]{32}\b', message.get_content())[0]
        mailbox.check('synthetic@example.test', code)


def check_verification(path, server, delivered, now):
    client = Client(server)
    email = 'verified@personal.example.test'
    fields = {'owner': 'New Owner', 'email': email, 'password': PASSWORD, 'confirm': PASSWORD, 'pilot_held': 'yes'}
    assert 'Send verification code' in client.page('/signup')
    assert client.request('/signup', fields)[0] == 400
    assert tenant_of(path, email) is None
    assert client.request('/signup/code', {'email': email}, origin='https://other.test')[0] == 403
    status, _, body = client.request('/signup/code', {'email': email.upper()})
    assert status == 200 and len(delivered) == 1 and delivered[0][0] == email
    code = delivered[0][1]
    assert code not in body and client.request('/signup/code', {'email': email})[0] == 200 and len(delivered) == 1
    assert client.request('/signup', fields | {'email': 'other@example.test', 'verification_code': code})[0] == 400
    now[0] += server.mailbox.lifetime
    assert client.request('/signup', fields | {'verification_code': code})[0] == 400
    assert client.request('/signup/code', {'email': email})[0] == 200 and len(delivered) == 2
    fields['verification_code'] = delivered[1][1]
    assert client.request('/signup', fields | {'confirm': 'mismatch'})[0] == 400
    assert client.request('/signup', fields)[0] == 201
    assert 'current verification code' in client.request('/signup', fields)[2]
    client.login(email, PASSWORD)
    assert 'choose-plan' in client.page('/billing')
    server.mailbox.send_limit = 1
    assert client.request('/signup/code', {'email': 'new@example.test'})[0] == 400
    now[0] += server.mailbox.lifetime
    def unavailable(email, code):
        raise OSError('Synthetic mail outage')
    server.mailbox.deliver = unavailable
    assert 'temporarily unavailable' in client.request('/signup/code', {'email': 'new@example.test'})[2]
    assert 'new@example.test' not in server.mailbox.pending


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory(prefix='esp-open-signup-') as folder, ExitStack() as stack:
        root = Path(folder)
        check_smtp_message()
        check_migration(root / 'migration')
        check_commercial(root / 'commercial')
        check_commercial(root / 'verified', verified=True)
        check_commercial(root / 'different-purpose', verified=True, matching_purpose=False)
        (root / 'suite').mkdir()
        path, admin_codes = suite.open_workspace(root / 'suite')
        with closing(model.admin.connect(path)) as db, db:
            identity.set_password(db, 'workspace-admin', identity.password_config('admin@platform.example.test', PASSWORD))
        lock = RLock()
        servers = [stack.enter_context(suite.SuiteServer(0, path, handler, lock, pilot=True, password_auth=True,
                                                         open_signup=open_signup))
                   for handler, open_signup in ((suite.SuiteAdminHandler, False), (suite.SuiteCustomerHandler, True),
                                                (suite.SuiteCustomerHandler, False))]
        delivered, now = [], [1000]
        mailbox = suite_mailbox.MailboxVerification(lambda email, code: delivered.append((email, code)), lambda: now[0])
        verified = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteCustomerHandler, lock, pilot=True,
                                      password_auth=True, open_signup=True, mailbox=mailbox))
        for server in [*servers, verified]:
            worker = Thread(target=server.serve_forever)
            worker.start()
            stack.callback(worker.join)
            stack.callback(server.shutdown)
        try:
            suite.SuiteServer(0, path, suite.SuiteCustomerHandler, lock, pilot=False, open_signup=True)
        except ValueError:
            pass
        else:
            raise AssertionError('Open sign-up started without the pilot portal.')
        exercise(path, *servers, admin_codes)
        check_verification(path, verified, delivered, now)
        verified.commercial = True
        verified.mailbox.send_limit = 20
        verified.mailbox.deliver = lambda email, code: delivered.append((email, code))
        client = Client(verified)
        email = 'commercial-setup@example.test'
        status, _, page = client.request('/signup/code', {'email': email})
        assert status == 200 and all(text in page for text in ('/terms','/privacy','Your marketing channels',
                    'Choose your first goal','Company details','email audience','Choose a starting plan'))
        fields = dict(first_name='Lee',name='Fixture Co',email=email,password=PASSWORD,confirm=PASSWORD,
                      verification_code=delivered[-1][1],channel_email='yes',goal='send',city='Pune',
                      contact_range='1 to 500',plan_interest='starter')
        assert client.request('/signup',fields)[0] == 400 and tenant_of(path,email) is None
        fields['agreement'] = suite.suite_onboarding.VERSION
        assert client.request('/signup/check',fields)[0] == 400
        assert client.request('/signup',fields)[0] == 400
        fields['phone'] = '+1 (202) 555-0119'
        assert client.request('/signup/check',fields | {'verification_code':'wrong'})[0] == 400
        assert client.request('/signup/check',fields)[0] == 204
        address = dict(street='10 Example Road', city='Pune', postcode='411001', country='India')
        fields.update(address)
        for key in address:
            status, _, page = client.request('/signup', fields | {key: '   '})
            assert status == 400 and suite.suite_onboarding.COMPANY[key] + ' is required.' in page
        assert client.request('/signup',fields | {'plan_interest':'unknown'})[0] == 400
        verified.require_mfa = True
        status, headers, _ = client.request('/signup',fields)
        assert (status, headers['Location']) == (303, '/account')
        assert client.request('/')[1]['Location'] == '/account'
        assert 'Set up authenticator' in client.page('/account')
        status, _, account = client.post('/account', operation='mfa-start')
        assert status == 200
        secret = re.search('id="mfa-setup-key">([^<]+)', account)[1]
        status, _, recovery = client.post('/account', operation='mfa-confirm', factor=identity.otp(secret, int(time.time()) // 30))
        assert status == 200 and 'Open workspace' in recovery and 'one-time recovery codes' in recovery
        assert 'Fixture Co' in client.page('/')
        with closing(model.admin.connect(path)) as db:
            row = db.execute('SELECT o.*,p.preferred_plan FROM workspace_onboarding o JOIN suite_pilot_requests p USING(tenant) WHERE p.email=?',(email,)).fetchone()
            assert row['goal']=='send' and row['contact_range']=='1 to 500' and row['preferred_plan']=='starter'
            assert row['policy_version']==fields['agreement'] and row['email_updates']==0 and row['phone_updates']==0
            assert 'Pune' in row['company'] and 'email' in row['channels']
        tenant = row['tenant']
        dashboard = client.page('/')
        assert 'Sending setup' in dashboard and 'Request approval' not in dashboard
        assert client.post('/approval')[1]['Location'] == '/'
        with closing(model.admin.connect(path)) as db, db:
            db.execute("UPDATE workspace_onboarding SET company='{}' WHERE tenant=?", (tenant,))
        assert 'Save mailing address' in client.page('/')
        token = re.search(r'name="csrf" value="([^"]+)',client.page('/'))[1]
        assert client.request('/sending-profile', address | {'csrf':token})[0] == 400
        assert client.request('/sending-profile', address | {'csrf':token,'agreement':suite.suite_onboarding.VERSION})[0] == 303
        assert 'Save mailing address' not in client.page('/')
        status, _, challenge = client.post('/sending', operation='domain-challenge', domain='example.org')
        assert status == 200 and 'esp-verification=' in challenge
        assert client.post('/sending', operation='domain-delete', domain='example.org')[0] == 303
        assert 'value="example.org"' not in client.page('/sending')
        assert client.post('/sending', operation='domain-challenge', domain='example.org')[0] == 200
        with closing(model.admin.connect(path)) as db, db:
            db.execute("INSERT INTO v18_domains VALUES (?,?,?, ?,1)", (tenant,'example.org','fixture-proof',int(time.time())))
        client.page('/')
        assert suite_pilot.status(path, tenant)['state'] == 'approved'
        with closing(model.admin.connect(path)) as db, db:
            assert db.execute('SELECT required FROM suite_campaign_policy WHERE tenant=?',(tenant,)).fetchone()[0]
            db.execute('UPDATE v18_tenants SET active=0 WHERE id=?',(tenant,))
            suite_pilot.enable_eligible_signup(db, tenant, int(time.time()))
            assert not db.execute('SELECT active FROM v18_tenants WHERE id=?',(tenant,)).fetchone()[0]
        from unittest.mock import Mock
        verify = Mock()
        verified.google = suite.suite_google.GoogleSignIn('fixture.apps.googleusercontent.com',verify)
        assert 'Continue with Google' in client.page('/login')
        page = client.page('/auth/google')
        nonce = re.search(r'data-nonce="([^"]+)"',page)[1]
        client.cookies = {'g_state': '{"i_l":0}', **client.cookies}
        verify.return_value = dict(nonce=nonce,sub='fixture-google-sub',email_verified=True,
                                   iss='https://accounts.google.com',aud=verified.google.client_id,
                                   email='google-fixture@gmail.com',given_name='Ali')
        assert client.request('/auth/google',{'credential':'fixture'},origin='https://other.test')[0] == 403
        status, headers, setup = client.request('/auth/google',{'credential':'fixture'})
        assert status == 200 and headers.get('Location') is None
        assert 'id="workspace-onboarding"' in setup and 'Your organization' in setup
        assert 'value="google-fixture@gmail.com"' in setup and 'name="verification_code"' not in setup
        assert 'id="workspace-onboarding"' in client.page('/signup')
        google_fields = dict(address, first_name='Ali', phone='+12025550119', email='google-fixture@gmail.com', agreement=suite.suite_onboarding.VERSION)
        assert client.request('/signup',google_fields)[0] == 400
        google_fields.update(password=PASSWORD, confirm=PASSWORD)
        status, headers, _ = client.request('/signup',google_fields)
        assert (status, headers['Location']) == (303, '/account')
        assert 'Set up authenticator' in client.page('/account')
        page = client.page('/auth/google')
        status, _, error_page = client.request('/auth/google',{'credential':'fixture'})
        assert status == 400 and 'did not match this sign-in session' in error_page
        status, _, error_page = client.request('/auth/google',{'credential':'fixture'})
        assert status == 400 and 'session has expired' in error_page and 'Start Google sign-in again' in error_page
        page = client.page('/auth/google')
        client.cookies['g_state'] = client.cookies.pop('g_state')
        verify.return_value['nonce'] = re.search(r'data-nonce="([^"]+)"',page)[1]
        assert client.request('/auth/google',{'credential':'fixture'})[0] == 303
        assert client.request('/')[1]['Location'] == '/account'
        assert '/signup' in client.page('/privacy') and '/signup' in client.page('/terms')
    print('PASS: mailbox verification, expiry, replay, outage, verified login and billing, open sign-up, exploring limits, approval request, platform review, decline, throttling, commercial sign-up and v16 migration')


if __name__ == '__main__':
    main()
