"""Verify client billing, invoice price snapshots and Razorpay Test Mode webhooks."""

from contextlib import ExitStack, closing
from hashlib import sha256
from http.client import HTTPConnection
import hmac
import json
from pathlib import Path
import re
import socket
from tempfile import TemporaryDirectory
from threading import RLock, Thread
import time

import model
import suite
from verify_customer import Browser


SECRET = 'isolated webhook secret'
PREVIOUS = 'isolated previous hook secret'
ACCOUNT = 'acc_testfixture01'
ORGANIZATION = 'Pilot Studios'
PROVIDER_SUB = 'sub_testfixture01'
PROVIDER_PLAN = 'plan_testfixture01'
PAYMENT = 'pay_testfixture01'
INVOICE = 'inv_testfixture01'


class Provider(suite.suite_razorpay.RazorpayTest):
    def __init__(self):
        super().__init__('rzp_test_fixture', 'test-api-secret', SECRET, {'growth.annual': PROVIDER_PLAN},
                         account_id=ACCOUNT, previous_webhook_secret=PREVIOUS)
        self.subscription = {}
        self.amount = 2499000
        self.payment_amount = self.amount
        self.amount_refunded = 0
        self.creates = 0
        self.reads = 0
        self.invoice_ready = True
        self.invoice_id = INVOICE
        self.invoice_period = None

    def request(self, method, route, data=None):
        if (method, route) == ('GET', '/plans/' + PROVIDER_PLAN):
            return {'id': PROVIDER_PLAN, 'interval': 1, 'period': 'yearly',
                    'item': {'amount': self.amount, 'currency': 'INR'}}
        if (method, route) == ('POST', '/subscriptions'):
            assert data['customer_notify'] is False and data['total_count'] == 1
            self.creates += 1
            self.subscription = {'id': PROVIDER_SUB, 'plan_id': data['plan_id'], 'notes': data['notes'],
                                 'quantity': 1, 'status': 'created', 'short_url': 'https://rzp.io/rzp/testLink'}
            return self.subscription.copy()
        if (method, route) == ('GET', '/subscriptions/' + PROVIDER_SUB):
            self.reads += 1
            return self.subscription.copy()
        if (method, route) == ('GET', '/payments/' + PAYMENT):
            return {'id': PAYMENT, 'status': 'captured', 'amount': self.payment_amount, 'currency': 'INR',
                    'invoice_id': INVOICE, 'amount_refunded': self.amount_refunded}
        if (method, route) == ('GET', '/invoices?subscription_id=' + PROVIDER_SUB + '&payment_id=' + PAYMENT):
            if not self.invoice_ready:
                return {'items': []}
            return {'items': [{'id': self.invoice_id, 'payment_id': PAYMENT, 'amount_paid': self.payment_amount,
                             'currency': 'INR', 'status': 'paid', 'billing_end': self.invoice_period}]}
        if (method, route) == ('POST', '/subscriptions/' + PROVIDER_SUB + '/cancel'):
            assert data['cancel_at_cycle_end'] == 1
            return self.subscription.copy()
        raise AssertionError((method, route))


def identity(path, port, email):
    invitation = suite.suite_pilot.issue(path, 'workspace-admin', email)
    access = suite.suite_pilot.register(path, {'email': email, 'invite': invitation, 'pilot_held': 'yes',
                                                'name': ORGANIZATION, 'owner': 'Client Owner'})
    with closing(model.admin.connect(path)) as db:
        row = db.execute('SELECT id,tenant FROM suite_pilot_requests WHERE email=?', (email,)).fetchone()
    suite.suite_pilot.review(path, 'workspace-admin', row['id'], 'approve')
    browser = Browser(port)
    browser.login(access)
    return browser, row['tenant']


def signed_event(port, entity, event_id, *, signature=None, kind='subscription.charged', account=ACCOUNT, secret=SECRET):
    content = {'subscription': {'entity': entity}, 'payment': {'entity': {'id': PAYMENT}}}
    if kind == 'refund.processed':
        content = {'refund': {'entity': {'payment_id': PAYMENT}}}
    payload = {'event': kind, 'account_id': account, 'payload': content}
    raw = json.dumps(payload).encode()
    dig = signature or hmac.new(secret.encode(), raw, sha256).hexdigest()
    with closing(HTTPConnection('127.0.0.1', port, timeout=5)) as conn:
        conn.request('POST', '/billing/razorpay-webhook', raw, {'Content-Type': 'application/json',
                     'X-Razorpay-Signature': dig, 'X-Razorpay-Event-Id': event_id})
        with conn.getresponse() as response:
            response.read()
            return response.status


def exercise(path, admin_server, customer_server, gateway_server, proxy, provider, admin_codes):
    platform = Browser(admin_server.server_port)
    platform.login(admin_codes[0])
    auditor = Browser(admin_server.server_port)
    auditor.login(admin_codes[1])
    guest = Browser(customer_server.server_port)
    assert guest.request('/plans')[0] == 200 and '₹49,990' in guest.request('/plans')[1]
    assert guest.request('/billing')[0] == 303
    owner, tenant = identity(path, customer_server.server_port, 'owner@local.example.test')
    rival, _ = identity(path, customer_server.server_port, 'other@local.example.test')
    assert 'Free plan' in owner.request('/billing')[1]
    customer_server.pause_checkout = True
    assert owner.post('/billing', 'choose-plan', plan='starter', cadence='monthly')[0] == 400
    assert 'New checkouts are paused' in owner.request('/billing')[1]
    customer_server.pause_checkout = False
    assert owner.post('/billing', 'choose-plan', plan='starter', cadence='monthly')[0] == 303
    with closing(model.admin.connect(path)) as db:
        row = suite.suite_plans.current(db, tenant)
        reference = row['id']
        assert row['amount'] == 1000 and row['recipients'] == 10000

    edit = {'id': 'starter', 'name': 'Starter', 'description': 'Small lists', 'monthly': '1299',
            'annual': '12990', 'recipients': '12000', 'listed': 'yes'}
    assert auditor.post('/client-plans', 'save-plan', **edit)[0] == 403
    assert platform.post('/client-plans', 'save-plan', **edit)[0] == 303
    assert '₹1,299' in guest.request('/plans')[1]
    assert rival.post('/billing', 'confirm-subscription', subscription=reference)[0] == 400
    assert owner.post('/billing', 'confirm-subscription', subscription=reference)[0] == 303
    assert owner.post('/billing', 'confirm-subscription', subscription=reference)[0] == 303
    code, markup = owner.request('/billing')
    assert code == 200 and 'Standard plan' in markup and 'of 10,000 held recipients' in markup
    assert '₹10' in markup and 'test-' + reference not in rival.request('/billing')[1]
    receipt = '/billing/receipt?id=test-' + reference
    assert 'Test payment receipt' in owner.request(receipt)[1] and rival.request(receipt)[0] == 404
    assert owner.post('/billing', 'cancel-subscription', subscription=reference)[0] == 303
    assert 'Cancellation is scheduled' in owner.request('/billing')[1]
    assert owner.post('/billing', 'end-simulation', subscription=reference)[0] == 303
    assert 'Free plan' in owner.request('/billing')[1]
    with closing(model.admin.connect(path)) as db, db:
        db.execute('INSERT INTO v18_usage VALUES (?,?,?,?)', (tenant, int(time.time()), 2500, 'api'))
    csrf = re.search(r'name="csrf" value="([^"]+)', owner.request('/')[1])[1]
    assert owner.request('/pilot-sample', {'csrf': csrf})[0] == 400
    with closing(model.admin.connect(path)) as db:
        assert db.execute('SELECT COUNT(*) FROM client_payments').fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM suite_message_data').fetchone()[0] == 0

    gateway, tenant = identity(path, gateway_server.server_port, 'owner@gateway.example.test')
    assert gateway.post('/billing', 'choose-plan', plan='growth', cadence='monthly')[0] == 400
    provider.amount -= 1
    assert gateway.post('/billing', 'choose-plan', plan='growth', cadence='annual')[0] == 400
    provider.amount += 1
    assert gateway.post('/billing', 'choose-plan', plan='growth', cadence='annual')[0] == 303
    assert gateway.post('/billing', 'choose-plan', plan='growth', cadence='annual')[0] == 303
    assert provider.creates == 1 and 'https://rzp.io/rzp/testLink' in gateway.request('/billing')[1]
    provider.invoice_period = int(time.time()) + 86400
    provider.subscription.update(status='active', current_end=provider.invoice_period)
    entity = provider.subscription.copy()
    reference = entity['notes']['esp_reference']
    assert gateway.post('/billing', 'refresh-subscription', subscription=reference)[0] == 303
    assert 'Awaiting verified test payment' in gateway.request('/billing')[1]
    now = int(time.time()) + 2
    port = gateway_server.server_port
    def drain(stamp=now):
        return suite.suite_payment_inbox.process_one(path, provider, stamp)

    assert signed_event(gateway_server.server_port, entity, 'charge1', signature='0' * 64) == 403
    assert signed_event(port, entity, 'charge1', account='acc_unrelated01') == 403
    reads = provider.reads
    assert signed_event(port, entity, 'charge1') == 204
    assert signed_event(port, entity, 'charge1') == 204
    assert provider.reads == reads and 'Free plan' in gateway.request('/billing')[1]
    assert signed_event(port, entity | {'quantity': 2}, 'charge1') == 400

    provider.invoice_ready = False
    assert drain()
    assert not drain()
    assert 'Pending' in platform.request('/client-plans')[1]
    provider.invoice_ready = True
    provider.invoice_id = 'inv_wrongfixture01'
    assert drain(now + 20)
    assert 'The payment does not match its paid subscription invoice.' in platform.request('/client-plans')[1]
    assert 'Free plan' in gateway.request('/billing')[1]

    with closing(HTTPConnection('127.0.0.1', proxy.server_port, timeout=5)) as conn:
        conn.request('GET', '/login', headers={'Host': 'pilot.example.test'})
        with conn.getresponse() as result:
            assert result.status == 200 and result.getheader('Strict-Transport-Security') == 'max-age=31536000'
            result.read()
        conn.request('GET', '/login')
        with conn.getresponse() as result:
            assert result.status == 403 and not result.getheader('Strict-Transport-Security')
            result.read()
    assert auditor.post('/client-plans', 'retry-event', event='charge1')[0] == 403
    assert platform.post('/client-plans', 'retry-event', event='charge1')[0] == 303
    provider.invoice_id = INVOICE
    provider.payment_amount += 1
    assert drain(now + 22)
    assert 'charge does not match the agreed price' in platform.request('/client-plans')[1]
    provider.payment_amount -= 1
    assert platform.post('/client-plans', 'retry-event', event='charge1')[0] == 303
    assert drain(now + 24)
    assert signed_event(port, entity, 'charge2', secret=PREVIOUS) == 204
    assert drain(now + 26)
    assert 'Professional plan' in gateway.request('/billing')[1] and PAYMENT in gateway.request('/billing')[1]
    assert signed_event(port, entity, 'activation-late', kind='subscription.activated') == 204
    assert drain(now + 28)
    with closing(model.admin.connect(path)) as db:
        row = suite.suite_plans.current(db, tenant)
        assert row['state'] == 'active'
        assert db.execute('SELECT COUNT(*) FROM client_payments').fetchone()[0] == 2
    assert gateway.post('/billing', 'cancel-subscription', subscription=row['id'])[0] == 303
    assert 'Cancellation is scheduled' in gateway.request('/billing')[1]
    provider.amount_refunded = 50000
    assert signed_event(port, entity, 'refund1', kind='refund.processed') == 204
    assert signed_event(port, entity, 'refund1', kind='refund.processed') == 204
    assert drain(now + 30)
    assert 'Awaiting verified test payment' in gateway.request('/billing')[1]
    assert '₹500' in gateway.request('/billing/receipt?id=' + PAYMENT)[1]
    provider.amount_refunded = 25000
    assert signed_event(port, entity, 'refund-late', kind='refund.processed') == 204
    assert drain(now + 32)
    assert '₹500' in gateway.request('/billing/receipt?id=' + PAYMENT)[1]
    provider.amount_refunded = 0
    provider.subscription.update(current_end=provider.invoice_period + 86400)
    assert signed_event(port, entity, 'older-charge', kind='subscription.charged') == 204
    assert drain(now + 34)
    assert 'Awaiting verified test payment' in gateway.request('/billing')[1]
    provider.subscription.update(status='cancelled')
    assert signed_event(port, entity, 'cancelled', kind='subscription.cancelled') == 204
    assert drain(now + 36)
    assert 'Free plan' in gateway.request('/billing')[1]


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    try:
        suite.suite_razorpay.RazorpayTest('rzp_live_fixture', 'different', SECRET, {'growth.annual': PROVIDER_PLAN})
    except ValueError:
        pass
    else:
        raise AssertionError('Live key was accepted.')
    with TemporaryDirectory(prefix='esp-client-billing-') as folder, ExitStack() as stack:
        path, admin_codes = suite.open_workspace(Path(folder))
        lock, provider = RLock(), Provider()
        servers = [stack.enter_context(suite.SuiteServer(0, path, handler, lock, pilot=True, payment_provider=gateway))
                   for handler, gateway in ((suite.SuiteAdminHandler, provider), (suite.SuiteCustomerHandler, None),
                                            (suite.SuiteCustomerHandler, provider))]
        servers.append(stack.enter_context(suite.SuiteServer(0, path, suite.SuiteCustomerHandler, lock, pilot=True,
            payment_provider=provider, pilot_origin='https://pilot.example.test', require_mfa=True, secure_staging=True)))
        for server in servers:
            worker = Thread(target=server.serve_forever)
            worker.start()
            stack.callback(worker.join)
            stack.callback(server.shutdown)
        exercise(path, *servers, provider, admin_codes)
    print('PASS: scoped plans and receipts, durable signed payment intake, invoice and period verification, refunds, cancellation and replay')


if __name__ == '__main__':
    main()
