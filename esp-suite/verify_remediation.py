"""Regression cases for held mail, test payment durability, credits and usage."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import hmac
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from time import time
import unittest
from unittest.mock import patch

import suite
import suite_ai
import suite_payment_inbox as inbox
import suite_pilot
import suite_plans
import model
from model import admin
from verify_client_billing import ACCOUNT, PAYMENT, SECRET, Provider
from verify_customer import Browser
from verify_local_baseline import running_portal


class Remediation(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='esp-remediation-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path, self.codes = suite.open_workspace(self.root, demo=True)
        self.tenant = 'northstar'
        self.form = {'request': 'a' * 32, 'brief': 'A synthetic draft', 'tone': 'Concise'}
        self.now = int(time())

    def test_local_workspace_labels_legacy_billing_and_sending_records(self):
        with closing(admin.connect(self.path)) as db, db:
            db.execute("UPDATE demo_plans SET name='Demo Starter' WHERE id='starter'")
            db.execute("""INSERT INTO v18_consent VALUES
                         ('northstar','legacy@sample.example.test','granted','Demo signup old-form',?)""", (self.now,))
        with running_portal(suite.SuiteAdminHandler, self.path) as port:
            operator = Browser(port)
            operator.login(self.codes[0])
            self.assertEqual(operator.post('/billing', 'plan-assign', tenant=self.tenant, plan='starter',
                                           cadence='monthly')[0], 303)
            self.assertEqual(operator.post('/billing', 'invoice-issue', tenant=self.tenant)[0], 303)
            _, page = operator.request('/billing')
            for label in ('Create plan', 'Assign plan', 'Payments are simulated', 'Record test payment', 'Starter'):
                self.assertIn(label, page)
            self.assertNotRegex(page, r'(?i)\bdemo\b')
            status, page = operator.post('/tenants/northstar', 'domain-challenge', domain='new.example.test')
            self.assertEqual(status, 200)
            self.assertIn('Verify locally', page)
            self.assertNotRegex(page, r'(?i)\bdemo\b')
            invoice = re.search(r'name="invoice" value="([^"]+)"', operator.request('/billing')[1])[1]
            self.assertEqual(operator.post('/billing', 'payment-simulate', invoice=invoice)[0], 303)
            _, page = operator.request('/audit')
            self.assertIn('Test payment recorded', page)
            self.assertNotRegex(page, r'(?i)\bdemo\b')
        with running_portal(suite.SuiteCustomerHandler, self.path) as port:
            owner = Browser(port)
            owner.login(self.codes[2])
            status, page = owner.request('/billing')
            self.assertEqual(status, 200)
            self.assertIn('<td>Starter</td>', page)
            for route in ('/billing', '/contacts', '/sending', '/forms'):
                status, page = owner.request(route)
                self.assertEqual(status, 200)
                self.assertNotRegex(page, r'(?i)\bdemo\b', route)
        with closing(admin.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT plan_name FROM demo_invoices WHERE id=?', (invoice,)).fetchone()[0],
                             'Demo Starter')

    def expire_request(self):
        fingerprint = sha256(json.dumps([self.form['brief'], self.form['tone']]).encode()).hexdigest()
        with closing(admin.connect(self.path)) as db, db:
            db.execute('UPDATE suite_ai_credits SET balance=0 WHERE tenant=?', (self.tenant,))
            db.execute("INSERT INTO suite_ai_requests VALUES (?,?,?,?,'pending',NULL)",
                       (self.tenant, self.form['request'], fingerprint, self.now - 301))

    def credit_state(self):
        with closing(admin.connect(self.path)) as db:
            state = db.execute('SELECT state FROM suite_ai_requests WHERE tenant=? AND id=?',
                               (self.tenant, self.form['request'])).fetchone()
            return (state['state'] if state else None), suite_ai.balance(db, self.tenant)

    def billing_setup(self, *, live=False):
        email = 'owner@billing.example.test'
        invite = suite_pilot.issue(self.path, 'workspace-admin', email)
        suite_pilot.register(self.path, {'email': email, 'invite': invite, 'name': 'Fixture Organization',
                                       'owner': 'Fixture Owner', 'pilot_held': 'yes'})
        registration = suite_pilot.requests(self.path)[0]
        suite_pilot.review(self.path, 'workspace-admin', registration['id'], 'approve')
        self.tenant = registration['tenant']
        self.provider = Provider()
        if live:
            gateway = suite.suite_razorpay.RazorpayLive('rzp_live_fixture', 'synthetic-api-secret',
                SECRET, self.provider.mapping, account_id=ACCOUNT)
            fixture = self.provider
            fixture.invoice_period = self.now + 3600
            transport = patch.object(gateway, 'request', side_effect=fixture.request)
            transport.start()
            self.addCleanup(transport.stop)
            self.provider = gateway
            with closing(admin.connect(self.path)) as db, db:
                suite_plans.check_live_workspace(db, gateway)
        suite_plans.start(self.path, self.tenant, 'growth', 'annual', self.provider)
        if live:
            self.provider.subscription = fixture.subscription
        self.provider.subscription.update(status='active', current_end=self.now + 3600)

    def test_server_side_plan_publication(self):
        gateway = suite.suite_razorpay.RazorpayLive('rzp_live_fixture', 'synthetic-api-secret',
                                                   SECRET, {}, account_id=ACCOUNT)
        publish = suite.suite_plan_publish.publish
        lookup = suite.suite_plan_publish.mapping
        inventory = []
        calls = []
        def transport(method, route, data=None):
            calls.append((method, route))
            if method == 'POST':
                plan = dict(data, id='plan_fixture123')
                inventory.append(plan)
                raise suite.suite_razorpay.ProviderError('Lost response')
            if '?' in route:
                return {'items': list(inventory)}
            return next(item for item in inventory if route.endswith(item['id']))
        with patch.object(gateway, 'request', side_effect=transport):
            with self.assertRaisesRegex(ValueError, 'price changed'):
                publish(self.path,'workspace-admin','starter','monthly','99900',gateway)
            with self.assertRaisesRegex(ValueError, 'Lost response'):
                publish(self.path,'workspace-admin','starter','monthly','1000',gateway)
            self.assertEqual(lookup(self.path,gateway), {})
            self.assertEqual(publish(self.path,'workspace-admin','starter','monthly','1000',gateway),'plan_fixture123')
            self.assertEqual(publish(self.path,'workspace-admin','starter','monthly','1000',gateway),'plan_fixture123')
            self.assertEqual(calls.count(('POST','/plans')),1)
            self.assertEqual(lookup(self.path,gateway)['starter.monthly'],'plan_fixture123')
            with closing(admin.connect(self.path)) as db,db:
                db.execute("UPDATE client_plans SET monthly=1100 WHERE id='starter'")
            self.assertEqual(lookup(self.path,gateway), {})
            inventory.append(dict(id='plan_manual123',period='monthly',interval=1,notes=[],
                                  item={'currency':'INR','amount':1100,'name':'Standard Monthly'}))
            self.assertEqual(publish(self.path,'workspace-admin','starter','monthly','1100',gateway),'plan_manual123')
            self.assertEqual(calls.count(('POST','/plans')),1)

    def test_live_billing_merchant_and_paid_period(self):
        self.billing_setup(live=True)
        with closing(admin.connect(self.path)) as db:
            for provider in (None, Provider()):
                with self.assertRaisesRegex(ValueError, 'pinned live merchant'):
                    suite_plans.check_live_workspace(db, provider)
            with patch.object(self.provider, 'account_id', 'acc_othermerchant'):
                with self.assertRaisesRegex(ValueError, 'pinned live merchant'):
                    suite_plans.check_live_workspace(db, self.provider)
            self.assertEqual(suite_plans.effective(db, self.tenant, self.now)['mode'], 'free')
            suite_plans.enforce(db, self.tenant, self.now)
        self.event('live-fixture-charge', 'subscription.charged')
        self.assertTrue(inbox.process_one(self.path, self.provider, self.now + 1))
        with closing(admin.connect(self.path)) as db:
            self.assertEqual(suite_plans.paid_plan(db, self.tenant, self.now)['mode'], 'razorpay-live')
            suite_plans.enforce(db, self.tenant, self.now)
        receipt = suite_plans.receipt(self.path, self.tenant, PAYMENT)
        self.assertIn('Razorpay Live Mode', suite.suite_pricing_views.receipt(receipt))
        self.assertNotIn('Test payment receipt', suite.suite_pricing_views.receipt(receipt))
        self.event('live-fixture-refund', 'refund.processed')
        with closing(admin.connect(self.path)) as db:
            self.assertEqual(suite_plans.effective(db, self.tenant, self.now)['mode'], 'free')
            suite_plans.enforce(db, self.tenant, self.now)

    def test_held_transport_reconciliation(self):
        import workspace_broker
        self.billing_setup(live=True)
        self.event('bridge-charge','subscription.charged')
        self.assertTrue(inbox.process_one(self.path,self.provider,self.now+1))
        with closing(admin.connect(self.path)) as db:
            key=admin.issue_key(db,self.tenant,'api')
        model.manage_credential(self.path,self.tenant,'credential-activate',credential=key['credential_id'])
        policy=self.root/'broker.sqlite'
        suite.copy_workspace(self.path,policy)
        domain=suite_pilot.sample_domain(self.tenant)
        fields=dict(request_id='bridge',sender='sender@'+domain,recipient='reader@'+domain,subject='Held',body='Fixture')
        record,_=suite.suite_messages.reserve(self.path,key['secret'],fields)
        ident=record['id']
        calls=[]
        def accept(secret,payload):
            calls.append(payload['id'])
            import base64
            with closing(admin.connect(policy)) as db,db:
                db.execute("""INSERT INTO v18_submissions(id,tenant,state,created_at,credential,channel,sender,recipient,content_hash)
                    VALUES(?,?,'reserved',1,?,'api',?,?,?)""",(ident,self.tenant,key['credential_id'],payload['sender'],
                    payload['recipient'],sha256(base64.b64decode(payload['message'])).hexdigest()))
                db.execute("INSERT INTO v18_dispatch(submission,state,created_at,updated_at) VALUES(?,'held',1,1)",(ident,))
        args=(self.path,policy,self.tenant,ident,key['secret'])
        with self.assertRaisesRegex(ValueError,'DNS verification'):
            workspace_broker.admit(*args,submit=accept)
        self.assertEqual(calls,[])
        with closing(admin.connect(self.path)) as db,db:
            db.execute("UPDATE v18_domains SET verification_hash=? WHERE tenant=? AND domain=?",
                       (sha256(b'isolated DNS proof fixture').hexdigest(),self.tenant,domain))
        with self.assertRaisesRegex(ValueError,'credential'):
            workspace_broker.admit(*args[:-1],'invalid',submit=accept)
        self.assertEqual(workspace_broker.admit(*args,submit=accept),'matched held reservation')
        self.assertEqual(workspace_broker.admit(*args,submit=accept),'already held by transport')
        self.assertEqual(calls,[ident])
        with closing(admin.connect(self.path)) as db,db:
            db.execute("UPDATE v18_consent SET status='revoked' WHERE tenant=?",(self.tenant,))
        with self.assertRaisesRegex(ValueError,'eligible'):
            workspace_broker.admit(*args,submit=accept)
        self.assertEqual(workspace_broker.sync_receipt(*args),'no confirmed receipt')
        with closing(admin.connect(policy)) as db,db:
            db.execute("UPDATE v18_submissions SET state='accepted',postal_id='71',postal_token=? WHERE id=?",
                       ('0123456789ABCDEF',ident))
            db.execute("UPDATE v18_dispatch SET state='accepted',postal_id='71' WHERE submission=?",(ident,))
        with self.assertRaisesRegex(ValueError,'credential'):
            workspace_broker.sync_receipt(self.path,policy,'other',ident,key['secret'])
        self.assertEqual(workspace_broker.sync_receipt(*args),'accepted')
        self.assertEqual(workspace_broker.sync_receipt(*args),'accepted')
        with closing(admin.connect(policy)) as db,db:
            db.execute("UPDATE v18_submissions SET state='delivered' WHERE id=?",(ident,))
        self.assertEqual(workspace_broker.sync_receipt(*args),'delivered')
        self.assertEqual(calls,[ident])

    def test_existing_test_ledger_cannot_become_live(self):
        self.billing_setup()
        gateway = suite.suite_razorpay.RazorpayLive('rzp_live_fixture', 'synthetic-api-secret',
            SECRET, self.provider.mapping, account_id=ACCOUNT)
        with closing(admin.connect(self.path)) as db:
            with self.assertRaisesRegex(ValueError, 'prior billing transactions'):
                suite_plans.check_live_workspace(db, gateway)

    def event(self, ident, kind, *, payment=PAYMENT):
        if kind == 'refund.processed':
            payload = {'refund': {'entity': {'payment_id': payment}}}
        else:
            payload = {'subscription': {'entity': self.provider.subscription}, 'payment': {'entity': {'id': payment}}}
        raw = json.dumps({'event': kind, 'account_id': ACCOUNT, 'payload': payload}).encode()
        signature = hmac.new(SECRET.encode(), raw, sha256).hexdigest()
        inbox.receive(self.path, self.provider, raw, ident, signature)

    def test_ai_expired_retry_commits_exactly_once(self):
        self.expire_request()
        with self.assertRaisesRegex(ValueError, 'credit was returned'):
            suite_ai.generate(self.path, self.tenant, self.form, suite_ai.mock_draft)
        self.assertEqual(self.credit_state(), ('refunded', 1))
        suite.open_workspace(self.root)
        with self.assertRaisesRegex(ValueError, 'credit was returned'):
            suite_ai.generate(self.path, self.tenant, self.form, suite_ai.mock_draft)
        self.assertEqual(self.credit_state(), ('refunded', 1))
        self.assertEqual(suite_ai.credits(self.path, 'papertrail'), 0)

    def test_ai_timeout_and_rollback(self):
        with closing(admin.connect(self.path)) as db, db:
            db.execute("""CREATE TRIGGER fixture_refund_failure BEFORE UPDATE ON suite_ai_requests
                        WHEN NEW.state='refunded' BEGIN SELECT RAISE(ABORT, 'fixture write failure'); END""")
        with patch('suite_ai.mock_draft', side_effect=TimeoutError):
            with self.assertRaises(sqlite3.IntegrityError):
                suite_ai.generate(self.path, self.tenant, self.form, suite_ai.mock_draft)
        self.assertEqual(self.credit_state(), ('pending', 9))
        with closing(admin.connect(self.path)) as db, db:
            db.execute('DROP TRIGGER fixture_refund_failure')
            db.execute('UPDATE suite_ai_requests SET created=?', (self.now - 301,))
        suite.open_workspace(self.root)
        self.assertEqual(suite_ai.credits(self.path, self.tenant), 10)
        self.assertEqual(self.credit_state(), ('refunded', 10))

    def test_ai_concurrent_last_credit(self):
        with closing(admin.connect(self.path)) as db, db:
            db.execute('UPDATE suite_ai_credits SET balance=1 WHERE tenant=?', (self.tenant,))

        def generate(ident):
            try:
                return suite_ai.generate(self.path, self.tenant, self.form | {'request': ident}, suite_ai.mock_draft)
            except ValueError as error:
                return str(error)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(generate, ('a' * 32, 'b' * 32)))
        self.assertEqual(sum(isinstance(result, dict) for result in results), 1)
        self.assertIn('No writing credits remain.', results)
        self.assertEqual(suite_ai.credits(self.path, self.tenant), 0)

    def test_ai_same_request_recovers_without_cross_tenant_credit(self):
        self.expire_request()

        def check(_):
            with self.assertRaisesRegex(ValueError, 'credit was returned'):
                suite_ai.generate(self.path, self.tenant, self.form, suite_ai.mock_draft)

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(check, range(2)))
        self.assertEqual(self.credit_state(), ('refunded', 1))
        with self.assertRaisesRegex(ValueError, 'No writing credits'):
            suite_ai.generate(self.path, 'papertrail', self.form, suite_ai.mock_draft)
        with self.assertRaisesRegex(ValueError, 'fresh request'):
            suite_ai.generate(self.path, self.tenant, self.form | {'request': 'invalid'}, suite_ai.mock_draft)
        self.assertEqual(self.credit_state(), ('refunded', 1))

    def test_refund_before_charge_is_durable(self):
        self.billing_setup()
        self.event('early-charge', 'subscription.charged')
        self.event('early-refund', 'refund.processed')
        with closing(admin.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT state FROM client_webhook_inbox WHERE id='early-refund'").fetchone()[0],
                             'pending')
        self.assertTrue(inbox.process_one(self.path, self.provider, self.now + 10))
        with closing(admin.connect(self.path)) as db:
            self.assertEqual(suite_plans.effective(db, self.tenant, self.now + 10)['mode'], 'free')
        suite.open_workspace(self.root)
        self.provider.amount_refunded = 50000
        self.assertTrue(inbox.process_one(self.path, self.provider, self.now + 11))
        self.event('early-refund', 'refund.processed')
        self.assertFalse(inbox.process_one(self.path, self.provider, self.now + 12))
        with closing(admin.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT amount_refunded FROM client_payments WHERE id=?', (PAYMENT,)).fetchone()[0],
                             50000)
            self.assertEqual(suite_plans.effective(db, self.tenant, self.now + 12)['mode'], 'free')
            self.assertIsNone(suite_plans.receipt(self.path, 'papertrail', PAYMENT))

    def test_refund_intake_and_application_rollback(self):
        self.billing_setup()
        with closing(admin.connect(self.path)) as db, db:
            db.execute("""CREATE TRIGGER fixture_inbox_failure BEFORE INSERT ON client_webhook_inbox
                        BEGIN SELECT RAISE(ABORT, 'fixture inbox failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.event('refund-fixture', 'refund.processed')
        with closing(admin.connect(self.path)) as db, db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM client_webhook_inbox').fetchone()[0], 0)
            db.execute('DROP TRIGGER fixture_inbox_failure')
        self.event('refund-fixture', 'refund.processed')
        self.event('charge-fixture', 'subscription.charged')
        self.provider.amount_refunded = self.provider.amount
        self.assertTrue(inbox.process_one(self.path, self.provider, self.now + 10))
        with closing(admin.connect(self.path)) as db, db:
            self.assertEqual(db.execute('SELECT amount_refunded FROM client_payments').fetchone()[0], self.provider.amount)
            db.execute("""CREATE TRIGGER fixture_result_failure BEFORE UPDATE ON client_webhook_inbox
                         WHEN NEW.state='complete' BEGIN SELECT RAISE(ABORT, 'fixture result failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            inbox.process_one(self.path, self.provider, self.now + 10)
        with closing(admin.connect(self.path)) as db, db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM client_webhooks WHERE id='refund-fixture'").fetchone()[0], 1)
            db.execute('DROP TRIGGER fixture_result_failure')
        self.assertTrue(inbox.process_one(self.path, self.provider, self.now + 11))
        with closing(admin.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT state FROM client_webhook_inbox WHERE id='refund-fixture'").fetchone()[0],
                             'complete')

    def test_free_allows_last_recipient_without_payment(self):
        self.billing_setup(live=True)
        with closing(admin.connect(self.path)) as db, db:
            db.execute("INSERT INTO v18_usage VALUES (?,?,2499,'api')",(self.tenant,self.now-1))
            suite_plans.enforce(db,self.tenant,self.now)
            db.execute("INSERT INTO v18_submissions(id,tenant,state,created_at) VALUES (?,?,'reserved',?)",
                       ('final-free-recipient',self.tenant,self.now))
            db.execute("INSERT INTO v18_usage VALUES (?,?,1,'api')",(self.tenant,self.now))
            self.assertTrue(suite_plans.reservation_within_plan(db,self.tenant,'final-free-recipient',self.now))
            with self.assertRaisesRegex(ValueError,'allowance'):
                suite_plans.enforce(db,self.tenant,self.now)
            suite_plans.enforce(db,self.tenant,self.now+2592000)

    def test_usage_query_plan_and_time_window(self):
        with closing(admin.connect(self.path)) as db, db:
            db.execute('DELETE FROM v18_usage')
            db.executemany("INSERT INTO v18_usage VALUES (?,?,?,'api')", [
                (self.tenant, self.now - 60, 10), (self.tenant, self.now - 59, 3), ('papertrail', self.now, 20)])
            query = 'SELECT SUM(recipients) FROM v18_usage WHERE tenant=? AND ts>?'
            args = self.tenant, self.now - 60
            self.assertEqual(db.execute(query, args).fetchone()[0], 3)
            plan = db.execute('EXPLAIN QUERY PLAN ' + query, args).fetchone()['detail']
            self.assertIn('COVERING INDEX v18_usage_tenant_ts_recipients', plan)

    def test_portals_allocate_ids_and_keep_existing_references(self):
        def records(sql, arguments=()):
            with closing(admin.connect(self.path)) as db:
                return [tuple(row) for row in db.execute(sql, arguments)]

        quotas = dict(rpm='60', hourly='100', daily='1000', monthly='5000')
        with running_portal(suite.SuiteAdminHandler, self.path) as port:
            operator = Browser(port)
            operator.login(self.codes[0])
            self.assertIn('href="/tenants?create=1"', operator.request('/tenants')[1])
            status, page = operator.request('/tenants?create=1')
            self.assertEqual(status, 200)
            self.assertIn('<h1>Create tenant</h1>', page)
            self.assertNotIn('Tenant ID<input', page)
            status, page = operator.post('/tenants', 'create', name='Keep my tenant', **(quotas | {'hourly': '1'}))
            self.assertEqual(status, 400)
            self.assertIn('Invalid quota hierarchy', page)
            self.assertIn('value="Keep my tenant"', page)
            for _ in range(2):
                self.assertEqual(operator.post('/tenants', 'create', name='Same name', **quotas)[0], 303)
            tenants = records("SELECT id FROM v18_tenants WHERE name='Same name'")
            self.assertEqual(len(set(tenants)), 2)
            self.assertTrue(all(ident.startswith('tenant-') for (ident,) in tenants))
            status, page = operator.request('/tenants/' + tenants[0][0])
            self.assertEqual(status, 200)
            self.assertIn('<h1>Same name</h1>', page)
            report = operator.request('/reports?tenant=' + tenants[0][0])[1]
            self.assertRegex(report, r'<option value="tenant-[a-f0-9]+" selected>Same name</option>')
            self.assertEqual(operator.post('/tenants/papertrail', 'customer-owner-provision', name='New owner')[0], 200)
            self.assertEqual(operator.post('/access', 'staff-create', name='New auditor', role='auditor')[0], 200)
            self.assertEqual(operator.post('/billing', 'plan-create', name='Fixture plan',
                                           monthly_price='10', annual_price='100')[0], 303)
        self.assertTrue(records("SELECT id FROM staff WHERE name='New owner'")[0][0].startswith('owner-'))
        self.assertTrue(records("SELECT id FROM staff WHERE name='New auditor'")[0][0].startswith('staff-'))
        self.assertTrue(records("SELECT id FROM demo_plans WHERE name='Fixture plan'")[0][0].startswith('plan-'))
        suite_plans.save_plan(self.path, 'workspace-admin', {'name': 'Test plan', 'description': 'Fixture',
                               'monthly': '10', 'annual': '100', 'recipients': '100', 'listed': 'yes'})
        self.assertTrue(records("SELECT id FROM client_plans WHERE name='Test plan'")[0][0].startswith('plan-'))

        recipient = 'reader@list.example.test'
        sender = 'news@northstar.example.test'
        issued = model.manage_credential(self.path, self.tenant, 'credential-issue', channel='api')
        model.manage_credential(self.path, self.tenant, 'credential-activate', credential=issued['credential_id'])
        with running_portal(suite.SuiteCustomerHandler, self.path, demo_signup=True) as port:
            owner = Browser(port)
            owner.login(self.codes[2])
            self.assertEqual(owner.post('/team', 'create', name='New viewer')[0], 200)
            csv = 'email,status,source\n{},granted,Fixture\n'
            self.assertEqual(owner.post('/contacts', 'import', name='Test audience', csv=csv.format(recipient))[0], 303)
            (audience,), = records("SELECT id FROM customer_lists WHERE tenant=? AND name='Test audience'", (self.tenant,))
            self.assertEqual(owner.post('/contacts', 'import', existing_list=audience,
                                        csv=csv.format('another@list.example.test'))[0], 303)
            self.assertEqual(records('SELECT COUNT(*) FROM customer_list_members WHERE tenant=? AND list=?',
                                     (self.tenant, audience)), [(2,)])
            fields = {'name': 'Test template', 'subject': 'Test', 'body': 'Held message'}
            self.assertEqual(owner.post('/templates', 'save', id='legacy-template', **(fields | {'name': 'Existing'}))[0], 303)
            self.assertEqual(owner.post('/templates', 'save', **fields)[0], 303)
            (template,), = records("SELECT id FROM customer_templates WHERE tenant=? AND name='Test template'", (self.tenant,))
            self.assertEqual(owner.post('/templates', 'save', id=template, **fields)[0], 303)
            self.assertEqual(records('SELECT revision FROM customer_templates WHERE tenant=? AND id=? ORDER BY revision',
                                     (self.tenant, template)), [(1,), (2,)])
            self.assertEqual(records("SELECT id FROM customer_templates WHERE tenant=? AND name='Existing'",
                                     (self.tenant,)), [('legacy-template',)])
            editor = owner.request('/templates/edit')[1]
            generated = re.search(r'type="hidden" name="id" value="(template-[a-f0-9]+)"', editor)[1]
            self.assertNotEqual(generated, template)
            blocks = json.dumps([{'type': 'text', 'text': 'Held visual content'}])
            self.assertEqual(owner.post('/templates/edit', 'save', id=generated, base_revision='0', name='Visual test',
                                        subject='Test', blocks=blocks)[0], 303)

            self.assertEqual(owner.post('/contacts', 'segment-save', name='Test segment', list=audience)[0], 303)
            (segment,), = records("SELECT id FROM suite_segments WHERE tenant=? AND name='Test segment'", (self.tenant,))
            self.assertEqual(owner.post('/campaigns', 'draft', name='Segment campaign', sender=sender,
                                        segment=segment, template=template)[0], 303)
            (campaign,), = records('SELECT campaign FROM suite_campaign_segments WHERE tenant=? AND segment=?',
                                    (self.tenant, segment))
            self.assertTrue(campaign.startswith('campaign-'))

            self.assertEqual(owner.post('/automation', 'create', name='Test workflow', trigger='welcome',
                                        template=template, sender=sender)[0], 303)
            (workflow,), = records("SELECT id FROM customer_workflows WHERE tenant=? AND label='Test workflow'", (self.tenant,))
            events = re.findall(r'type="hidden" name="event" value="([^"]+)"', owner.request('/automation')[1])
            self.assertEqual(len(set(events)), 2)
            for _ in range(2):
                self.assertEqual(owner.post('/automation', 'hold', event=events[0], workflow=workflow,
                                            recipient=recipient, key=issued['secret'])[0], 303)
            self.assertEqual(records('SELECT id FROM customer_events WHERE tenant=?', (self.tenant,)), [(events[0],)])

            self.assertEqual(owner.post('/forms', 'signup-form-create', title='Test signup',
                                        statement='Send me updates', list=audience)[0], 303)
            self.assertTrue(records('SELECT id FROM suite_signup_forms WHERE tenant=?', (self.tenant,))[0][0].startswith('form-'))
            self.assertEqual(owner.post('/channels', 'save-draft', channel='sms', phone='+12025550101',
                                        name='Test SMS', body='A held draft.')[0], 303)
            self.assertTrue(records('SELECT id FROM suite_channel_drafts WHERE tenant=?', (self.tenant,))[0][0].startswith('message-'))
            self.assertEqual(owner.request('/request-workspace', {'name': 'New workspace', 'owner': 'Signup owner'})[0], 201)
        self.assertTrue(records("SELECT id FROM staff WHERE name='Signup owner'")[0][0].startswith('owner-'))

    def test_malformed_provider_snapshot_does_not_stop_reconciliation(self):
        self.billing_setup()
        self.event('bad-snapshot', 'subscription.activated')
        self.provider.subscription['status'] = []
        self.assertTrue(inbox.process_one(self.path, self.provider, self.now + 10))
        with closing(admin.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT state FROM client_webhook_inbox WHERE id='bad-snapshot'").fetchone()[0],
                             'failed')
        self.provider.subscription['status'] = 'active'
        inbox.retry(self.path, 'bad-snapshot')
        self.assertTrue(inbox.process_one(self.path, self.provider, self.now + 11))
        with closing(admin.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT state FROM client_webhook_inbox WHERE id='bad-snapshot'").fetchone()[0],
                             'complete')

    def test_schema14_restore_carries_webhooks_and_usage(self):
        self.billing_setup()
        self.event('charge-v14', 'subscription.charged')
        with closing(admin.connect(self.path)) as db, db:
            db.execute('ALTER TABLE client_webhook_inbox RENAME TO fixture_v15')
            db.execute('DROP INDEX client_webhook_due')
            for statement in inbox.V12_SCHEMA:
                db.execute(statement)
            db.execute('INSERT INTO client_webhook_inbox SELECT * FROM fixture_v15')
            db.execute('DROP TABLE fixture_v15')
            db.execute('DROP INDEX v18_usage_tenant_ts_recipients')
            db.execute('DROP TABLE IF EXISTS workspace_design_fonts')
            db.execute('DROP TABLE IF EXISTS workspace_brands')
            db.execute('DROP TABLE IF EXISTS workspace_survey_answers')
            db.execute('DROP TABLE IF EXISTS workspace_surveys')
            db.execute('DROP TABLE IF EXISTS client_plan_publications')
            db.execute('DROP TABLE IF EXISTS workspace_onboarding')
            db.execute('DROP TABLE IF EXISTS client_live_merchant')
            db.execute('PRAGMA user_version=14')
            expected = [tuple(row) for row in db.execute('SELECT * FROM v18_usage ORDER BY rowid')]
        restored = self.root / 'restored'
        restored.mkdir()
        suite.copy_workspace(self.path, restored / suite.DATABASE)
        path, _ = suite.open_workspace(restored)
        suite.open_workspace(restored)
        with closing(admin.connect(path)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], suite.SCHEMA_VERSION)
            self.assertEqual([tuple(row) for row in db.execute('SELECT * FROM v18_usage ORDER BY rowid')], expected)
            self.assertEqual(db.execute('SELECT id FROM client_webhook_inbox').fetchone()[0], 'charge-v14')
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
