"""Verify commercial configuration and organization enrollment without network access."""

from contextlib import closing
from email import policy
from email.parser import BytesParser
from email.message import Message
from html import unescape
from http import HTTPStatus
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import RLock
import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, quote_plus, urlsplit

import customer
import customer_views
import identity
import model
import suite
import server_control
import suite_pilot
import views
from verify_suite_tls import make_certificate


def verify_authenticator_enrollment(path, account, surface, handler_type, origin):
    handler = handler_type.__new__(handler_type)
    handler.server = SimpleNamespace(database=path, browser_origin=origin, server_port=443, password_auth=True)
    handler.reply = Mock()
    session = SimpleNamespace(account=account, csrf='fixture-csrf', enrollment_only=True, can_manage=True, role='admin')
    staff = identity.lookup(path, account, surface=surface)
    secret = identity.start_mfa(path, account)
    handler.account_setup_reply(HTTPStatus.OK, staff, session)
    (_, page), options = handler.reply.call_args
    assert options == {'script': True} and '<script src="/static/authenticator-qr.js" defer>' in page
    assert f'<code id="mfa-setup-key">{secret}</code>' in page
    uri = urlsplit(unescape(re.search(r'data-uri="([^"]+)"', page)[1]))
    assert (uri.scheme, uri.netloc) == ('otpauth', 'totp')
    assert parse_qs(uri.query) == {'secret': [secret], 'issuer': ['MS Sketch ESP'], 'digits': ['6'], 'period': ['30']}
    factor = identity.otp(parse_qs(uri.query)['secret'][0], int(time.time()) // 30)
    assert len(identity.confirm_mfa(path, account, factor)) == 8
    assert identity.pending_mfa(path, account) is None
    staff = identity.lookup(path, account, surface=surface)
    handler.account_setup_reply(HTTPStatus.OK, staff, session)
    (_, page), options = handler.reply.call_args
    assert options == {'script': False} and secret not in page and 'mfa-qr-image' not in page


def cli(*args, error=None):
    result = subprocess.run([sys.executable, '-B', str(Path(suite.__file__)), *map(str, args)],
                            capture_output=True, text=True, check=False)
    if error is None:
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode != 0 and error in result.stderr, result.stderr


def verify_held_workflow(path, tenant, owner, rival):
    assertions = TestCase()
    management = suite.SuiteAdminHandler.__new__(suite.SuiteAdminHandler)
    management.server = SimpleNamespace(database=path, commercial=True)
    portal = suite.SuiteCustomerHandler.__new__(suite.SuiteCustomerHandler)
    portal.server = SimpleNamespace(database=path, commercial=True, password_auth=True,
                                    unsubscribe_origin='https://workspace.example.com')
    session = SimpleNamespace(account=owner)
    domain = 'mail.example.com'
    domain_fields = {'operation': 'domain-challenge', 'domain': domain}
    competing = management.change_configuration(rival, 'domain-challenge', domain_fields)
    challenge = portal.apply_operation('/sending', tenant, session, domain_fields)
    assert competing['value'] != challenge['value']
    assert model.tenant_details(path, tenant, commercial=True)[1][0]['domain'] == domain
    with closing(model.admin.connect(path)) as db:
        assert not db.execute('SELECT 1 FROM v18_domains').fetchone()
    proof = domain_fields | {'operation': 'domain-verify', 'proof': challenge['value']}
    with patch.object(model.commercial_admin, 'dns_txt', return_value=[]) as dns:
        with assertions.assertRaisesRegex(ValueError, 'DNS TXT proof not found'):
            portal.apply_operation('/sending', tenant, session, proof)
        dns.assert_called_once_with('_esp-verification.mail.example.com')
        dns.return_value = [challenge['value'], competing['value']]
        portal.apply_operation('/sending', tenant, session, proof)
        with assertions.assertRaisesRegex(ValueError, 'expired or used'):
            portal.apply_operation('/sending', tenant, session, proof)
        with assertions.assertRaisesRegex(ValueError, 'another workspace'):
            management.change_configuration(rival, 'domain-verify', proof | {'proof': competing['value']})
    expired_fields = domain_fields | {'domain': 'expired.example.com'}
    expired = management.change_configuration(rival, 'domain-challenge', expired_fields)
    with closing(model.admin.connect(path)) as db, db:
        db.execute('UPDATE suite_commercial_domain_challenges SET expires_at=0 WHERE tenant=? AND domain=?',
                   (rival, expired_fields['domain']))
    with patch.object(model.commercial_admin, 'dns_txt') as dns:
        with assertions.assertRaisesRegex(ValueError, 'expired or used'):
            management.change_configuration(rival, 'domain-verify', expired_fields | {'proof': expired['value']})
        dns.assert_not_called()
    with assertions.assertRaisesRegex(ValueError, 'synthetic domain'):
        model.manage_domain(path, rival, 'domain-challenge', domain)

    key = portal.apply_operation('/sending', tenant, session, {'operation': 'credential-issue', 'channel': 'api'})
    portal.apply_operation('/sending', tenant, session, {'operation': 'credential-activate', 'credential': key['credential_id']})
    sender, recipient = 'news@' + domain, 'reader@example.net'
    payload = {'request_id': 'held-smoke', 'sender': sender, 'recipient': recipient, 'subject': 'Fixture', 'body': 'Example.'}

    def submit():
        raw = json.dumps(payload).encode()
        portal.headers = Message()
        portal.headers['Content-Type'] = 'application/json'
        portal.headers['Content-Length'] = str(len(raw))
        portal.headers['Authorization'] = 'Bearer ' + key['secret']
        portal.rfile = BytesIO(raw)
        portal.allowed_host = Mock(return_value=True)
        portal.json_reply = Mock()
        portal.message_submission()
        return portal.json_reply.call_args.args

    assert submit()[0] == HTTPStatus.BAD_REQUEST
    portal.apply_operation('/contacts', tenant, session, {'operation': 'save', 'recipient': recipient,
                                                          'status': 'granted', 'source': 'Fixture consent'})
    status, result = submit()
    assert status == HTTPStatus.ACCEPTED and result['state'] == 'held'
    assert submit() == (HTTPStatus.OK, result)
    portal.apply_operation('/templates', tenant, session, {'operation': 'save', 'id': 'fixture', 'name': 'Fixture',
        'subject': 'Fixture', 'body': 'Example.', 'button': 'Read', 'action_url': 'https://www.example.com/'})
    suite.suite_campaigns.set_policy(path, tenant, True)
    draft = {'operation': 'draft', 'id': 'campaign', 'name': 'Campaign',
             'sender': sender, 'recipient': recipient, 'template': 'fixture'}
    portal.apply_operation('/campaigns', tenant, session, draft)
    session.can_manage = True
    session.csrf = 'fixture'
    session.revision = identity.lookup(path, owner, surface='customer')['revision']
    portal.server.pilot = False
    data = portal.page_data('/campaigns', tenant)
    page, _ = customer_views.campaigns(data, session, integrated=True, commercial=True)
    assert 'Request approval' not in page and 'Queue campaign' not in page
    assert 'value="hold">Send now</button>' in page and '>Send later</summary>' in page
    assert 'class="campaign-controls"' in page and 'href="#campaign-' not in page
    assert 'name="time_zone"' in page and 'value="schedule">Schedule</button>' in page
    assert 'Asia/Kolkata' in page and 'America/New_York' in page
    convert = suite.customer.schedule_timestamp
    assert convert('2026-12-23T22:01', 'Asia/Kolkata') == convert('2026-12-23T16:31', 'UTC')
    for invalid in ('2026-03-08T02:30', '2026-11-01T01:30'):
        with assertions.assertRaises(ValueError):
            convert(invalid, 'America/New_York')
    with assertions.assertRaises(ValueError):
        convert('2026-12-23T22:01', 'Unknown/Zone')
    assert 'name="key"' not in page and 'API key' not in page
    queue = {'operation': 'hold', 'id': 'campaign'}
    stale = SimpleNamespace(account=owner, revision=session.revision + 1)
    with assertions.assertRaisesRegex(ValueError, 'authorization'):
        portal.apply_operation('/campaigns', tenant, stale, queue)
    with assertions.assertRaisesRegex(ValueError, 'authorization'):
        portal.apply_operation('/campaigns', rival, session, queue)
    portal.apply_operation('/campaigns', tenant, session, queue)
    portal.apply_operation('/campaigns', tenant, session, queue)
    portal.apply_operation('/campaigns', tenant, session, draft | {'id': 'repeat'})
    suite.suite_campaigns.submit_review(path, tenant, 'repeat', owner)
    due_minute = (int(time.time()) + 3600) // 60 * 60
    schedule = {'operation': 'schedule', 'id': 'repeat', 'time_zone': 'Asia/Kolkata',
                'scheduled_at': time.strftime('%Y-%m-%dT%H:%M', time.gmtime(due_minute + 19800))}
    with assertions.assertRaisesRegex(ValueError, 'authorization'):
        portal.apply_operation('/campaigns', tenant, stale, schedule)
    portal.apply_operation('/campaigns', tenant, session, schedule)
    data = portal.page_data('/campaigns', tenant)
    page, _ = customer_views.campaigns(data, session, integrated=True, commercial=True)
    display_key = page.split('class="campaign-time" data-zone-key="', 1)[1].split('"', 1)[0]
    assert display_key and f'name="time_zone" data-zone-key="{display_key}"' in page
    with closing(model.admin.connect(path)) as db:
        assert db.execute("SELECT scheduled_at FROM customer_campaigns WHERE tenant=? AND id='repeat'",
                          (tenant,)).fetchone()[0] == due_minute
        assert db.execute("""SELECT count(*) FROM suite_campaign_reviews WHERE tenant=?
                             AND campaign IN ('campaign','repeat') AND state='approved'
                             AND reviewed_by IS NULL""", (tenant,)).fetchone()[0] == 2
    suite.suite_campaigns.decide_review(path, tenant, 'repeat', owner, 'changes', '')
    with assertions.assertRaisesRegex(ValueError, 'rejected'):
        portal.apply_operation('/campaigns', tenant, session, schedule)
    for trigger in ('welcome', 'confirmation'):
        portal.apply_operation('/automation', tenant, session, {'operation': 'create', 'id': trigger, 'name': trigger,
            'trigger': trigger, 'template': 'fixture', 'sender': sender})
        event = {'operation': 'hold', 'event': trigger, 'workflow': trigger, 'recipient': recipient, 'key': key['secret']}
        portal.apply_operation('/automation', tenant, session, event)
        portal.apply_operation('/automation', tenant, session, event)
    portal.apply_operation('/automation', tenant, session, {'operation': 'hold', 'event': 'receipt', 'sender': sender,
        'recipient': recipient, 'template': 'fixture', 'key': key['secret']})
    with closing(model.admin.connect(path)) as db:
        assert [tuple(row) for row in db.execute('SELECT state,attempts,count(*) FROM v18_dispatch GROUP BY state,attempts')] == [('held', 0, 5)]
        messages = db.execute("""SELECT CASE WHEN e.id IS NOT NULL THEN e.id
                         WHEN c.campaign IS NOT NULL THEN 'campaign' ELSE 'api' END AS kind,m.message
                         FROM suite_message_data m LEFT JOIN customer_events e ON e.submission=m.submission
                         LEFT JOIN customer_campaign_recipients c ON c.submission=m.submission""").fetchall()
        for kind, raw in messages:
            mime = BytesParser(policy=policy.default).parsebytes(raw)
            links = mime.get_all('List-Unsubscribe', [])
            # Every stored message carries one Date and one Message-ID on the sender's domain.
            ids = mime.get_all('Message-ID', [])
            assert len(mime.get_all('Date', [])) == 1 and len(ids) == 1, kind
            assert ids[0].startswith('<') and ids[0].endswith('@' + str(mime['From']).rsplit('@', 1)[-1].rstrip('>') + '>'), kind
            if kind in {'api', 'campaign', 'welcome'}:
                assert len(links) == 1 and links[0].startswith('<https://workspace.example.com/unsubscribe/'), kind
                assert mime.get_all('List-Unsubscribe-Post', []) == ['List-Unsubscribe=One-Click'], kind
            else:
                assert not links and not mime.get_all('List-Unsubscribe-Post'), kind
        assert db.execute('SELECT COUNT(*) FROM v18_optout').fetchone()[0] == 3
    assert sum(row[2] for row in suite.suite_reports.summarize(path, tenant, 7)) == 5
    assert not any(row[1] for row in suite.suite_reports.summarize(path, rival, 7))
    model.manage_credential(path, tenant, 'credential-revoke', credential=key['credential_id'])
    dashboard = customer_views.overview(portal.page_data('/', tenant), integrated=True, commercial=True)
    assert 'Activate an API key' not in dashboard
    portal.apply_operation('/campaigns', tenant, session, draft | {'id': 'due'})
    portal.apply_operation('/campaigns', tenant, session, schedule | {'id': 'due'})
    assert suite.suite_scheduler.process_due(path, int(time.time()) + 3700, commercial=True,
                                            unsubscribe_origin=portal.server.unsubscribe_origin) == 1
    portal.apply_operation('/campaigns', tenant, session, draft | {'id': 'denied', 'recipient': 'unknown@example.net'})
    with assertions.assertRaisesRegex((ValueError, suite.customer.admission.Rejected), 'consent'):
        portal.apply_operation('/campaigns', tenant, session, {'operation': 'hold', 'id': 'denied'})
    with closing(model.admin.connect(path)) as db:
        assert db.execute("SELECT state FROM customer_campaigns WHERE tenant=? AND id='due'", (tenant,)).fetchone()[0] == 'queued'
        assert not db.execute("SELECT 1 FROM suite_campaign_reviews WHERE tenant=? AND campaign='denied'", (tenant,)).fetchone()
        assert db.execute('SELECT count(*) FROM v18_credentials WHERE tenant=? AND keyhash IS NULL', (tenant,)).fetchone()[0] == 1
        assert model.admin.authenticate(db, '', 'api') is None
    assert [row['id'] for row in model.tenant_details(path, tenant, commercial=True)[3]] == [key['credential_id']]
    for campaign in ('resume', 'edit'):
        portal.apply_operation('/campaigns', tenant, session, draft | {'id': campaign})
        portal.apply_operation('/campaigns', tenant, session, schedule | {'id': campaign})
        portal.apply_operation('/campaigns', tenant, session, {'operation': 'pause', 'id': campaign})
    data = portal.page_data('/campaigns', tenant)
    page, _ = customer_views.campaigns(data, session, integrated=True, commercial=True)
    assert 'name="from_paused" value="1"' in page and 'id="edit-resume"' in page and 'value="revise"' in page
    resume = queue | {'id': 'resume', 'from_paused': '1'}
    portal.apply_operation('/campaigns', tenant, session, resume)
    with assertions.assertRaisesRegex(ValueError, 'status changed'):
        portal.apply_operation('/campaigns', tenant, session, resume)
    portal.apply_operation('/campaigns', tenant, session, draft | {'id': 'edit', 'operation': 'revise', 'name': 'Edited'})
    portal.apply_operation('/campaigns', tenant, session, {'operation': 'cancel', 'id': 'edit'})
    # Rename changes only the internal name; Duplicate starts a fresh draft through the normal draft checks.
    portal.apply_operation('/campaigns', tenant, session, {'operation': 'rename', 'id': 'resume', 'name': 'Renamed'})
    with assertions.assertRaisesRegex(ValueError, 'Campaign unavailable'):
        portal.apply_operation('/campaigns', rival, session, {'operation': 'rename', 'id': 'resume', 'name': 'Taken'})
    portal.apply_operation('/campaigns', tenant, session, {'operation': 'duplicate', 'id': 'resume'})
    with closing(model.admin.connect(path)) as db:
        original = db.execute("SELECT * FROM customer_campaigns WHERE tenant=? AND id='resume'", (tenant,)).fetchone()
        copy = db.execute("SELECT * FROM customer_campaigns WHERE tenant=? AND name='Copy of Renamed'", (tenant,)).fetchone()
        assert original['name'] == 'Renamed' and original['state'] == 'queued'
        assert copy['state'] == 'draft' and (copy['template'], copy['sender']) == (original['template'], original['sender'])
        assert db.execute('SELECT count(*) FROM customer_campaign_recipients WHERE tenant=? AND campaign=?',
                          (tenant, copy['id'])).fetchone()[0] == 1
    page, _ = customer_views.campaigns(portal.page_data('/campaigns', tenant), session, integrated=True, commercial=True)
    assert all(marker in page for marker in ('id="new-email"', 'id="create"', 'value="rename"', 'value="duplicate"'))
    assert all(f'id="{kind}-resume"' in page for kind in ('view', 'edit', 'resend')) and 'value="delete"' in page
    # Send again builds a new draft for the chosen audience; Delete hides a campaign and keeps its records.
    with assertions.assertRaisesRegex(ValueError, 'Choose who should receive'):
        suite.suite_campaigns.resend_draft(path, tenant, owner, {'id': 'resume', 'audience_mode': 'list'}, commercial=True)
    with assertions.assertRaisesRegex(ValueError, 'Campaign unavailable'):
        suite.suite_campaigns.resend_draft(path, rival, owner, {'id': 'resume', 'audience_mode': 'person', 'recipient': 'x@example.net'})
    with closing(model.admin.connect(path)) as db:
        target = db.execute("SELECT recipient FROM customer_campaign_recipients WHERE tenant=? AND campaign='resume'",
                            (tenant,)).fetchone()[0]
    again = suite.suite_campaigns.resend_draft(path, tenant, owner, {'id': 'resume', 'audience_mode': 'person', 'recipient': target},
                                               commercial=True)
    with assertions.assertRaisesRegex(ValueError, 'Campaign unavailable'):
        portal.apply_operation('/campaigns', rival, session, {'operation': 'delete', 'id': again})
    portal.apply_operation('/campaigns', tenant, session, {'operation': 'delete', 'id': again})
    with assertions.assertRaisesRegex(ValueError, 'Campaign unavailable'):
        portal.apply_operation('/campaigns', tenant, session, {'operation': 'delete', 'id': again})
    with closing(model.admin.connect(path)) as db:
        state, name = db.execute('SELECT state,name FROM customer_campaigns WHERE tenant=? AND id=?', (tenant, again)).fetchone()
        assert state == 'cancelled' and name == 'Resend of Renamed'
        assert suite.suite_campaigns.deleted_campaigns(db, tenant) == {again}
    assert all(row['id'] != again for row in portal.page_data('/campaigns', tenant)[0])
    # Audience lists: create, add a contact to several lists at once, and filter contacts by list.
    portal.apply_operation('/contacts', tenant, session, {'operation': 'list-create', 'name': 'VIP Guests'})
    with assertions.assertRaisesRegex(ValueError, 'already exists'):
        portal.apply_operation('/contacts', tenant, session, {'operation': 'list-create', 'name': 'vip guests'})
    portal.apply_operation('/contacts', tenant, session, {'operation': 'list-create', 'name': 'Partners'})
    person = {'operation': 'add', 'recipient': 'lists.reader@example.net', 'consent': 'yes', 'first_name': 'Lee', 'last_name': ''}
    with assertions.assertRaisesRegex(ValueError, 'list unavailable'):
        portal.apply_operation('/contacts', tenant, session, person | {'in-list-missing-list': 'yes'})
    with assertions.assertRaisesRegex(ValueError, 'up to 5'):
        portal.apply_operation('/contacts', tenant, session, person | {f'in-list-extra-{index}': 'yes' for index in range(6)})
    portal.apply_operation('/contacts', tenant, session, person | {'in-list-vip-guests': 'yes', 'in-list-partners': 'yes'})
    with assertions.assertRaisesRegex(ValueError, 'list unavailable'):
        portal.apply_operation('/contacts', rival, session, person | {'in-list-vip-guests': 'yes'})
    rows, pages = suite.suite_campaigns.contact_page(path, tenant, {'list': ['vip-guests']})
    assert [row['recipient'] for row in rows] == ['lists.reader@example.net'] and pages['list'] == 'vip-guests'
    assert sorted(json.loads(rows[0]['lists'])) == ['Partners', 'VIP Guests']
    assert suite.suite_campaigns.contact_page(path, rival, {'list': ['vip-guests']})[1]['list'] == ''
    stats = pages['stats']
    assert stats['total'] == stats['granted'] + stats['withdrawn'] + stats['suppressed'] and stats['granted'] >= 1
    audience_page = customer_views.audience(rows, customer.records(path, tenant, '/lists'), [], pages,
                                            SimpleNamespace(can_manage=True, csrf='x'), commercial=True)
    assert all(marker in audience_page for marker in ('id="create-list"', 'name="in-list-partners"', 'value="list-create"',
                                                      'id="update-consent"', '<option value="vip-guests" selected>', 'class="aud-stats"', 'Subscribed'))
    # Stalled delivery: operators get a warning and customers see a delayed note instead of a silent Queued.
    with closing(model.admin.connect(path)) as db, db:
        db.execute("UPDATE v18_dispatch SET created_at=created_at-3600,updated_at=updated_at-3600 WHERE state='held'")
        db.execute("UPDATE customer_campaigns SET recorded_at=recorded_at-3600 WHERE tenant=? AND id='resume'", (tenant,))
    stats = model.overview(path)[0]
    assert stats['stalled'] >= 1 and stats['oldest_held'] < time.time() - 3000
    operator = SimpleNamespace(can_manage=True, csrf='x', role='owner', account=owner, enrollment_only=False)
    assert 'Delivery is stalled' in views.overview(model.overview(path), operator, commercial=True)
    assert 'Delivery is stalled' not in views.overview(model.overview(path), operator, commercial=False)
    delayed, _ = customer_views.campaigns(portal.page_data('/campaigns', tenant), session, integrated=True, commercial=True)
    assert any(item['outcome'] == 'held' for item in portal.page_data('/campaigns', tenant)[-1]['delivery']['resume'])
    assert 'Delivery delayed' in delayed and 'please don’t resend' in delayed
    assert 'id="sender-options"' in page and f'<option value="{sender}">' in page and f'value="{sender}"' in page
    assert 'list="sender-options"' in page and '<span class="bl-domain">' in page
    with closing(model.admin.connect(path)) as db:
        choices = suite.suite_campaigns.sender_choices(db, tenant)
        assert choices['domains'] == [domain] and choices['senders'][0] == sender
        assert all(address.endswith('@' + domain) for address in choices['suggestions'])
        assert suite.suite_campaigns.sender_choices(db, rival) == {'domains': [], 'senders': [], 'suggestions': []}
    with TemporaryDirectory() as dns_dir:
        rows = model.tenant_details(path, tenant, commercial=True)[1]
        poster = customer_views.inbox_guide(tenant, rows, Path(dns_dir))
        assert 'Land in the inbox' in poster and 'v=DMARC1; p=none' in poster and domain in poster and 'is-done' not in poster
        key = hashlib.sha256((tenant + '\0' + domain).encode()).hexdigest()
        (Path(dns_dir) / key).write_text(json.dumps({'domain': domain, 'records': [['SPF', domain, 'v=spf1', 'OK'],
                                                                                    ['DKIM', 'k._domainkey', 'v=DKIM1', 'Missing']]}))
        poster = customer_views.inbox_guide(tenant, rows, Path(dns_dir))
        assert poster.count('is-done') == 1 and 'Not passing yet' in poster
    with closing(model.admin.connect(path)) as db:
        assert dict(db.execute("SELECT id,state FROM customer_campaigns WHERE tenant=? AND id IN ('resume','edit')",
                               (tenant,))) == {'resume': 'queued', 'edit': 'cancelled'}
        assert not db.execute("SELECT 1 FROM suite_schedules WHERE tenant=? AND campaign='resume'", (tenant,)).fetchone()
        logs = suite.suite_campaigns.campaign_logs(db, tenant)
        assert [event[1] for event in logs['campaign']] == ['Queued']
        assert logs['denied'][0][1] == 'Send now failed' and 'consent missing' in logs['denied'][0][2]
        assert not suite.suite_campaigns.campaign_logs(db, rival)
        assert not suite.suite_campaigns.delivery_counts(db, rival)
        assert suite.suite_campaigns.delivery_counts(db, tenant)['due'][0]['outcome'] == 'held'
    invalid = schedule | {'id': 'denied', 'scheduled_at': 'bad-value'}
    with assertions.assertRaisesRegex(ValueError, 'valid date'):
        portal.apply_operation('/campaigns', tenant, session, invalid)
    portal.apply_operation('/campaigns', tenant, session, schedule | {'id': 'denied'})
    assert suite.suite_scheduler.process_due(path, due_minute, commercial=True,
                                            unsubscribe_origin=portal.server.unsubscribe_origin) == 1
    with patch('time.time', return_value=due_minute + 1):
        portal.apply_operation('/campaigns', tenant, session, schedule | {
            'id': 'denied', 'scheduled_at': time.strftime('%Y-%m-%dT%H:%M', time.gmtime(due_minute + 19800 + 3600))})
    data = portal.page_data('/campaigns', tenant)
    page, _ = customer_views.campaigns(data, session, integrated=True, commercial=True)
    assert 'Campaign log' in page and 'Scheduled send failed' in page and 'Recipient consent missing' in page
    assert [event[1] for event in data[-1]['logs']['denied']] == [
        'Scheduled', 'Scheduled send failed', 'Scheduled', 'Schedule failed', 'Send now failed']
    assert 'secret' not in suite.suite_campaigns.send_reason('secret from exception')
    with closing(model.admin.connect(path)) as db:
        db.execute("UPDATE v18_dispatch SET state='failed',last_error='secret provider reply' WHERE submission IN "
                   "(SELECT submission FROM customer_campaign_recipients WHERE tenant=? AND campaign='due')", (tenant,))
        delivery = suite.suite_campaigns.delivery_counts(db, tenant)
        assert delivery['due'][0]['outcome'] == 'failed'
        log = customer_views.campaign_log({'delivery': delivery}, 'due')
        assert 'Failed (1)' in log and 'secret' not in log
        assert customer_views.campaign_status('queued', delivery['due']) == 'failed'
        db.execute("UPDATE v18_dispatch SET state='accepted' WHERE submission IN "
                   "(SELECT submission FROM customer_campaign_recipients WHERE tenant=? AND campaign='due')", (tenant,))
        assert customer_views.campaign_status('queued', suite.suite_campaigns.delivery_counts(db, tenant)['due']) == 'sent'
        db.rollback()
    outcomes = lambda *pairs: [{'outcome': outcome, 'total': total} for outcome, total in pairs]
    assert customer_views.campaign_status('queued', outcomes(('held', 2))) == 'queued'
    assert customer_views.campaign_status('queued', outcomes(('held', 1), ('accepted', 1))) == 'sending'
    assert customer_views.campaign_status('queued', outcomes(('delivered', 1), ('failed', 1))) == 'sent'
    assert customer_views.campaign_status('queued', ()) == 'queued'
    assert customer_views.campaign_status('draft', outcomes(('accepted', 1))) == 'draft'


def verify_server_control(path):
    """ESP server section: status parsing, allow-list, cooldown, refusal text, audit and role checks."""
    assertions = TestCase()
    show = '\n'.join((
        'Id=esp-commercial-v18-api.service', 'LoadState=loaded', 'ActiveState=active', 'SubState=running', 'Result=success',
        'StateChangeTimestamp=Thu 2026-12-24 09:00:00 UTC', '',
        'Id=esp-campaign-bridge.service', 'LoadState=loaded', 'ActiveState=inactive', 'SubState=dead', 'Result=exit-code', '',
        'Id=esp-campaign-bridge.timer', 'LoadState=loaded', 'ActiveState=active', 'SubState=waiting', 'Result=success', '',
        'Id=esp-campaign-dispatch.service', 'LoadState=not-found', 'ActiveState=inactive', 'SubState=dead', 'Result=success', ''))
    fake = Mock(return_value=SimpleNamespace(returncode=0, stdout=show, stderr=''))
    rows = server_control.status(fake)
    assert fake.call_args[0][0][:2] == ['systemctl', 'show'] and fake.call_args[1]['timeout'] == 5
    states = {row['unit']: row['state'] for row in rows}
    assert states['esp-commercial-v18-api.service'] == 'ok' and states['esp-campaign-bridge.timer'] == 'ok'
    assert states['esp-campaign-bridge.service'] == 'attention' and states['esp-campaign-dispatch.service'] == 'missing'
    assert {row['unit'] for row in server_control.attention(rows)} >= {'esp-campaign-bridge.service', 'esp-campaign-dispatch.service'}
    assert server_control.status(Mock(side_effect=FileNotFoundError())) is None
    recent, run = {}, Mock(return_value=SimpleNamespace(returncode=0, stdout='', stderr=''))
    for operation, unit in (('server-stop', 'esp-commercial-v18-api.service'), ('server-restart', 'ssh.service'),
                            ('server-start', 'esp-commercial-v18-api.service'), ('server-restart', 'esp-commercial-workspace.service'),
                            ('server-restart', 'esp-autodeploy.timer')):
        with assertions.assertRaisesRegex(ValueError, 'not available'):
            server_control.control(operation, unit, recent=recent, run=run)
    run.assert_not_called()
    assert 'restart requested' in server_control.control('server-restart', 'esp-commercial-v18-api.service', recent=recent, now=100, run=run)
    assert run.call_args[0][0] == ['systemctl', '--no-ask-password', '--no-block', 'restart', 'esp-commercial-v18-api.service']
    with assertions.assertRaisesRegex(ValueError, 'Wait 30 seconds'):
        server_control.control('server-restart', 'esp-commercial-v18-api.service', recent=recent, now=110, run=run)
    denied = Mock(return_value=SimpleNamespace(returncode=1, stdout='', stderr='Failed: Interactive authentication required.'))
    with assertions.assertRaisesRegex(ValueError, 'esp-server-control.rules'):
        server_control.control('server-start', 'esp-campaign-bridge.service', recent={}, run=denied)
    rule = server_control.polkit_rule('esp-workspace')
    assert '"esp-campaign-bridge.service"' in rule and '"esp-commercial-workspace.service"' not in rule and '"stop"' not in rule
    with assertions.assertRaisesRegex(ValueError, 'service user'):
        server_control.polkit_rule('root; rm')
    admin_session = SimpleNamespace(enrollment_only=False, can_manage=True, csrf='fixture-csrf', account='workspace-admin', role='admin')
    auditor = SimpleNamespace(enrollment_only=False, can_manage=False, csrf='x', account='auditor', role='auditor')
    panel = views.server_section(rows, admin_session, groups=server_control.GROUPS)
    assert 'value="server-start"' in panel and 'value="server-restart"' in panel and 'need attention' in panel
    assert 'value="server-' not in views.server_section(rows, auditor, groups=server_control.GROUPS)
    assert 'not available from this process' in views.server_section(None, admin_session, groups=server_control.GROUPS)
    handler = Mock(server=SimpleNamespace(commercial=True, pilot=True, database=path))
    handler.allowed_host.return_value = handler.allowed_post_origin.return_value = True
    handler.session.return_value = auditor
    suite.SuiteAdminHandler.server_page(handler, post=True)
    handler.reply.assert_called_once_with(HTTPStatus.FORBIDDEN)
    handler.reset_mock()
    handler.session.return_value = admin_session
    handler.read_form.return_value = {'csrf': 'wrong', 'operation': 'server-restart', 'unit': 'esp-v18-f2-queue.service'}
    suite.SuiteAdminHandler.server_page(handler, post=True)
    handler.reply.assert_called_once_with(HTTPStatus.FORBIDDEN)
    handler.reset_mock()
    handler.read_form.return_value = {'csrf': 'fixture-csrf', 'operation': 'server-restart', 'unit': 'esp-v18-f2-queue.service'}
    with patch('server_control.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout=show, stderr='')) as systemctl:
        suite.SuiteAdminHandler.server_page(handler, post=True)
    assert ['systemctl', '--no-ask-password', '--no-block', 'restart', 'esp-v18-f2-queue.service'] in [c[0][0] for c in systemctl.call_args_list]
    status, body = handler.reply.call_args[0][:2]
    assert status == HTTPStatus.OK and 'Queue authority restart requested' in body
    assert ('workspace-admin', 'esp-v18-f2-queue.service', 'server-restart:requested') in [tuple(row)[:3] for row in identity.activity(path)]
    handler.server = SimpleNamespace(commercial=False, database=path)
    handler.reset_mock()
    suite.SuiteAdminHandler.server_page(handler)
    handler.reply.assert_called_once_with(HTTPStatus.NOT_FOUND)


def verify_engagement(path, tenant, owner, rival):
    """Phase 2: imported HTML, per-campaign subject, open and click tracking, and reviewed re-subscribes."""
    assertions = TestCase()
    engagement = suite.suite_engagement
    portal = suite.SuiteCustomerHandler.__new__(suite.SuiteCustomerHandler)
    portal.server = SimpleNamespace(database=path, commercial=True, password_auth=True, pilot=False,
                                    unsubscribe_origin='https://workspace.example.com', mutations=RLock())
    session = SimpleNamespace(account=owner, can_manage=True, csrf='fixture',
                              revision=identity.lookup(path, owner, surface='customer')['revision'])
    sender, recipient = 'news@mail.example.com', 'reader@example.net'
    # Imported HTML is cleaned on save: scripts, handlers, javascript links and frames never reach storage.
    pasted = ('<html><head><title>x</title><style>.hero{color:#d6002a}</style><script>steal()</script></head>'
              '<body onload="steal()"><table><tr><td class="hero">Hi {{first_name}}</td></tr></table>'
              '<a href="https://www.example.com/offer?a=1&amp;b=2">Shop the offer</a> <a href="javascript:steal()">Bad</a>'
              '<iframe src="https://evil.example.net/"></iframe><img src="https://cdn.example.com/a.png" onerror="steal()"></body></html>')
    with assertions.assertRaisesRegex(ValueError, 'merge fields'):
        engagement.import_html(path, tenant, {'name': 'Bad', 'subject': 'Bad', 'html': '<p>{{password}}</p>'})
    with assertions.assertRaisesRegex(ValueError, 'under 100 KB'):
        engagement.import_html(path, tenant, {'name': 'Big', 'subject': 'Big', 'html': '<p>x</p>' * 20000})
    saved = engagement.import_html(path, tenant, {'name': 'Pasted', 'subject': 'Pasted email', 'html': pasted})
    assert 'script' in saved['removed'] and 'iframe' in saved['removed']
    template = saved['template']
    with assertions.assertRaisesRegex(ValueError, 'Template unavailable'):
        engagement.import_html(path, rival, {'id': template, 'name': 'Takeover', 'subject': 'x', 'html': '<p>x</p>'})
    with closing(model.admin.connect(path)) as db:
        stored = db.execute('SELECT html,plain FROM suite_template_html WHERE tenant=? AND template=?', (tenant, template)).fetchone()
        for unsafe in ('<script', 'onload', 'onerror', 'javascript:', '<iframe', 'evil.example.net'):
            assert unsafe not in stored['html'], unsafe
        assert '<style>.hero{color:#d6002a}</style>' in stored['html'] and 'https://cdn.example.com/a.png' in stored['html']
        assert 'Shop the offer (https://www.example.com/offer?a=1&b=2)' in stored['plain']
        row = db.execute('SELECT * FROM customer_templates WHERE tenant=? AND id=?', (tenant, template)).fetchone()
        db.execute('INSERT OR REPLACE INTO suite_contact_profiles(tenant,recipient,first_name,last_name) VALUES (?,?,?,?)',
                   (tenant, recipient, '<Sam>', ''))
        subject, plain, markup = suite.suite_templates.render(db, tenant, row, recipient)
        assert 'Hi &lt;Sam&gt;' in markup and 'Hi <Sam>' in plain and subject == 'Pasted email'
        db.rollback()
    # The sandboxed preview has its own strict policy and is scoped to the signed-in workspace.
    viewer = Mock(server=portal.server)
    viewer.allowed_host.return_value = True
    viewer.session.return_value = SimpleNamespace(account=owner, enrollment_only=False)
    suite.SuiteCustomerHandler.html_preview(viewer, urlsplit(f'/templates/html-preview?template={template}&revision=1'))
    headers = dict(call.args for call in viewer.send_header.call_args_list)
    assert 'sandbox' in headers['Content-Security-Policy'] and "frame-ancestors 'self'" in headers['Content-Security-Policy']
    assert b'Hi Alex' in viewer.wfile.write.call_args.args[0]
    viewer.reset_mock()
    viewer.session.return_value = SimpleNamespace(account='owner-missing', enrollment_only=False)
    suite.SuiteCustomerHandler.html_preview(viewer, urlsplit(f'/templates/html-preview?template={template}&revision=1'))
    viewer.reply.assert_called_once_with(HTTPStatus.NOT_FOUND)
    # A campaign subject replaces the template subject; tracking rewrites links but never the unsubscribe link.
    with assertions.assertRaisesRegex(ValueError, 'merge fields'):
        portal.apply_operation('/campaigns', tenant, session, {'operation': 'draft', 'id': 'bad-subject', 'name': 'x',
            'sender': sender, 'recipient': recipient, 'template': template, 'subject': 'Hi {{token}}'})
    with assertions.assertRaisesRegex(ValueError, 'tracked'):
        portal.apply_operation('/campaigns', tenant, session, {'operation': 'draft', 'id': 'bad-tracking', 'name': 'x',
            'sender': sender, 'recipient': recipient, 'template': template, 'tracking': 'everything'})
    for ident, tracking in (('tracked', 'all'), ('untracked', 'off')):
        portal.apply_operation('/campaigns', tenant, session, {'operation': 'draft', 'id': ident, 'name': ident.title(),
            'sender': sender, 'recipient': recipient, 'template': template, 'subject': 'Hello {{first_name}}', 'tracking': tracking})
        portal.apply_operation('/campaigns', tenant, session, {'operation': 'hold', 'id': ident})
    with closing(model.admin.connect(path)) as db:
        raws = dict(db.execute("""SELECT r.campaign,m.message FROM customer_campaign_recipients r
                                  JOIN suite_message_data m ON m.submission=r.submission
                                  WHERE r.tenant=? AND r.campaign IN ('tracked','untracked')""", (tenant,)))
    tracked = BytesParser(policy=policy.default).parsebytes(raws['tracked'])
    assert tracked['Subject'] == 'Hello there', tracked['Subject']
    html = tracked.get_body(('html',)).get_content()
    assert 'https://www.example.com/offer' not in html and html.count('https://workspace.example.com/t/c/') == 1
    assert 'https://workspace.example.com/t/o/' in html and re.search(r'/unsubscribe/[A-Za-z0-9_-]{43}/confirm', html)
    untracked = BytesParser(policy=policy.default).parsebytes(raws['untracked']).get_body(('html',)).get_content()
    assert '/t/' not in untracked and 'https://www.example.com/offer' in untracked
    click = re.search(r'/t/c/([A-Za-z0-9_-]{22})', html)[1]
    opened = re.search(r'/t/o/([A-Za-z0-9_-]{22})\.gif', html)[1]
    hit = Mock(server=portal.server)
    hit.allowed_host.return_value = True
    suite.SuiteCustomerHandler.tracking_hit(hit, '/t/c/' + click)
    hit.send_response.assert_called_once_with(HTTPStatus.FOUND)
    assert ('Location', 'https://www.example.com/offer?a=1&b=2') in [call.args for call in hit.send_header.call_args_list]
    hit.reset_mock()
    suite.SuiteCustomerHandler.tracking_hit(hit, '/t/o/' + opened + '.gif')
    assert hit.wfile.write.call_args.args[0] == engagement.PIXEL
    hit.reset_mock()
    suite.SuiteCustomerHandler.tracking_hit(hit, '/t/c/' + 'A' * 22)
    assert hit.reply.call_args.args[0] == HTTPStatus.NOT_FOUND
    assert engagement.record_hit(path, 'open', click) is None  # a click token is never counted as an open
    with closing(model.admin.connect(path)) as db:
        stats = engagement.campaign_stats(db, tenant)
        assert (stats['tracked']['opens'], stats['tracked']['clicks'], stats['tracked']['tracked']) == (1, 1, 1)
        assert stats['tracked']['links'][0]['url'] == 'https://www.example.com/offer?a=1&b=2'
        assert 'untracked' not in stats and engagement.campaign_stats(db, rival) == {}
    page, _ = customer_views.campaigns(portal.page_data('/campaigns', tenant), session, integrated=True, commercial=True)
    assert 'class="cx-eng"' in page and '100% opened' in page and 'Most clicked links' in page
    assert 'name="subject"' in page and 'Track opens and clicks' in page and 'Hello {{first_name}}' in page
    assert 'src="/templates/html-preview?' in page
    portal.apply_operation('/campaigns', tenant, session, {'operation': 'duplicate', 'id': 'tracked'})
    with closing(model.admin.connect(path)) as db:
        copy = db.execute("SELECT id FROM customer_campaigns WHERE tenant=? AND name='Copy of Tracked'", (tenant,)).fetchone()[0]
        assert engagement.options(db, tenant, copy) == {'subject': 'Hello {{first_name}}', 'opens': True, 'clicks': True}
    templates, _ = customer_views.templates(portal.page_data('/templates', tenant), session, integrated=True)
    assert 'id="import-html"' in templates and 'action="/templates/import"' in templates and 'tpl-html-tag' in templates
    # Re-subscribe: a plain unsubscribe is restored with evidence; a suppression waits for platform review.
    for address in ('back@example.net', 'paused@example.net'):
        portal.apply_operation('/contacts', tenant, session, {'operation': 'add', 'recipient': address, 'consent': 'yes',
                                                              'first_name': '', 'last_name': ''})
    portal.apply_operation('/contacts', tenant, session, {'operation': 'save', 'recipient': 'paused@example.net',
                                                          'status': 'withdrawn', 'source': 'Phone request'})
    model.suppress_recipient(path, tenant, 'back@example.net', commercial=True)
    evidence = 'Signed up again on our website form on 24 Dec 2026 and confirmed by email.'
    request = {'operation': 'resubscribe', 'recipient': 'back@example.net', 'evidence': evidence, 'consent': 'yes'}
    with assertions.assertRaisesRegex(ValueError, '20 to 500'):
        portal.apply_operation('/contacts', tenant, session, request | {'evidence': 'yes please'})
    with assertions.assertRaisesRegex(ValueError, 'Confirm'):
        portal.apply_operation('/contacts', tenant, session, request | {'consent': ''})
    with assertions.assertRaisesRegex(ValueError, 'Contact unavailable'):
        portal.apply_operation('/contacts', rival, session, request)
    assert portal.apply_operation('/contacts', tenant, session, request | {'recipient': 'paused@example.net'}) == 'resubscribed'
    assert portal.apply_operation('/contacts', tenant, session, request) == 'requested'
    with assertions.assertRaisesRegex(ValueError, 'already waiting'):
        portal.apply_operation('/contacts', tenant, session, request)
    with closing(model.admin.connect(path)) as db:
        assert db.execute("SELECT status FROM v18_consent WHERE tenant=? AND recipient='paused@example.net'", (tenant,)).fetchone()[0] == 'granted'
        assert db.execute("SELECT 1 FROM suppressions WHERE tenant=? AND recipient='back@example.net'", (tenant,)).fetchone()
    portal.path = '/contacts?consent=suppressed'
    audience_page = customer_views.audience(*portal.page_data('/contacts', tenant), session, commercial=True)
    assert 'Re-subscribe in review' in audience_page
    pending = engagement.pending_requests(path)
    assert [(row['recipient'], row['why']) for row in pending] == [('back@example.net', 'Suppressed manually')]
    admin_session = SimpleNamespace(enrollment_only=False, can_manage=True, csrf='fixture-csrf', account='workspace-admin', role='admin')
    page = views.abuse(model.abuse_overview(path), admin_session, requests=pending)
    assert 'Re-subscribe requests' in page and 'value="resubscribe-review"' in page and evidence in page
    assert 'value="resubscribe-review"' not in views.abuse(model.abuse_overview(path), SimpleNamespace(
        enrollment_only=False, can_manage=False, csrf='x', account='auditor', role='auditor'), requests=pending)
    with assertions.assertRaisesRegex(ValueError, 'reason'):
        engagement.review_resubscribe(path, 'workspace-admin', {'id': pending[0]['id'], 'decision': 'decline', 'reason': ''})
    reviewer = Mock(server=SimpleNamespace(database=path, mutations=RLock()))
    suite.SuiteAdminHandler.review_resubscribe(reviewer, {'id': pending[0]['id'], 'decision': 'approve'}, admin_session)
    reviewer.reply.assert_called_once_with(HTTPStatus.SEE_OTHER, location='/abuse')
    with assertions.assertRaisesRegex(ValueError, 'already reviewed'):
        engagement.review_resubscribe(path, 'workspace-admin', {'id': pending[0]['id'], 'decision': 'approve'})
    with closing(model.admin.connect(path)) as db:
        assert not db.execute("SELECT 1 FROM suppressions WHERE tenant=? AND recipient='back@example.net'", (tenant,)).fetchone()
        consent = db.execute("SELECT status,source FROM v18_consent WHERE tenant=? AND recipient='back@example.net'", (tenant,)).fetchone()
        assert consent['status'] == 'granted' and consent['source'].startswith('Re-subscribed: Signed up again')
        assert [row[0] for row in engagement.approved_lifts(db, tenant)] == ['back@example.net']
    assert ('workspace-admin', pending[0]['id'], 'resubscribe:approved') in [tuple(row)[:3] for row in identity.activity(path)]
    model.suppress_recipient(path, tenant, 'back@example.net', commercial=True)
    with closing(model.admin.connect(path)) as db:
        assert engagement.approved_lifts(db, tenant) == []
    # Live campaigns are not capped at the 75-recipient rehearsal size; the plan allowance is checked up front.
    with assertions.assertRaisesRegex(ValueError, 'for this rehearsal'):
        customer.check_audience(76, False, 'contact list')
    with assertions.assertRaisesRegex(ValueError, 'Split larger audiences'):
        customer.check_audience(customer.CAMPAIGN_RECIPIENTS + 1, True, 'contact list')
    portal.apply_operation('/contacts', tenant, session, {'operation': 'list-create', 'name': 'Big Blast'})
    with closing(model.admin.connect(path)) as db, db:
        big = db.execute("SELECT id FROM customer_lists WHERE tenant=? AND name='Big Blast'", (tenant,)).fetchone()[0]
        now = int(time.time())
        for index in range(120):
            address = f'blast{index:03d}@example.net'
            db.execute("INSERT INTO v18_consent VALUES (?,?,'granted','Fixture signup',?)", (tenant, address, now))
            db.execute('INSERT INTO customer_list_members VALUES (?,?,?)', (tenant, big, address))
    portal.apply_operation('/campaigns', tenant, session, {'operation': 'draft', 'id': 'blast', 'name': 'Blast',
        'sender': sender, 'list': big, 'template': template, 'tracking': 'off'})
    with closing(model.admin.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM customer_campaign_recipients WHERE tenant=? AND campaign='blast'",
                          (tenant,)).fetchone()[0] == 120
        with assertions.assertRaisesRegex(ValueError, 'plan has'):
            customer.within_allowance(db, tenant, 10 ** 9, int(time.time()))
    rows = '\n'.join(f'bulk{index:04d}@example.net,Bulk,Person' for index in range(1200))
    assert len(rows) < suite.suite_campaigns.IMPORT_TEXT
    assert suite.SuiteCustomerHandler.contacts_form_limit >= len(quote_plus(rows)) + 4096
    suite.suite_campaigns.import_people(path, tenant, {'csv': rows, 'consent': 'yes', 'name': 'Bulk Import'}, commercial=True)
    with closing(model.admin.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM customer_list_members m JOIN customer_lists l ON l.tenant=m.tenant AND l.id=m.list "
                          "WHERE m.tenant=? AND l.name='Bulk Import'", (tenant,)).fetchone()[0] == 1200
    base = Mock()
    suite.app.Handler.review_resubscribe(base, {}, admin_session)
    base.reply.assert_called_once_with(HTTPStatus.NOT_FOUND)


def main():
    with TemporaryDirectory(prefix='esp-commercial-check-') as directory:
        root = Path(directory)
        cert, key = make_certificate(root)
        data = root / 'commercial'
        args = ('--commercial', '--data-dir', data, '--customer-origin', 'https://workspace.example.test',
                '--tls-cert', cert, '--tls-key', key)
        cli(*args, '--check-commercial')
        assert not data.exists()
        with patch.dict(os.environ, {'RAZORPAY_ACCOUNT_ID': ''}):
            cli(*args, '--razorpay-test', '--check-commercial', error='requires a pinned Razorpay merchant account ID')
        with patch.dict(os.environ, {'RAZORPAY_ACCOUNT_ID': 'acc_testfixture01', 'RAZORPAY_KEY_ID': 'rzp_test_fixture',
                                     'RAZORPAY_KEY_SECRET': 'synthetic test API secret',
                                     'RAZORPAY_WEBHOOK_SECRET': 'synthetic test webhook secret',
                                     'RAZORPAY_PREVIOUS_WEBHOOK_SECRET': '',
                                     'ESP_RAZORPAY_PLAN_MAP': '{"growth.annual":"plan_testfixture01"}'}):
            cli(*args, '--razorpay-live', '--check-commercial', error='matching the selected billing mode')
            with patch.dict(os.environ, {'RAZORPAY_KEY_ID': 'rzp_live_fixture'}):
                cli(*args, '--razorpay-live', '--check-commercial')
                cli(*args, '--razorpay-test', '--check-commercial', error='matching the selected billing mode')
            with patch.dict(os.environ, {'ESP_SIGNUP_SMTP_HOST': ''}):
                cli(*args, '--razorpay-test', '--open-signup', '--check-commercial', error='requires verification SMTP')
            with patch.dict(os.environ, {'ESP_SIGNUP_SMTP_HOST': 'relay.example.test',
                                         'ESP_SIGNUP_SMTP_FROM': 'signup@example.test',
                                         'ESP_SIGNUP_SMTP_USER': 'fixture', 'ESP_SIGNUP_SMTP_PASSWORD': 'fixture',
                                         'ESP_SIGNUP_SMTP_PORT': '465'}):
                cli(*args, '--razorpay-test', '--open-signup', '--check-commercial')
        assert not data.exists()
        cli(*args, error='Initialize the commercial workspace')
        cli('--init-workspace', '--data-dir', data)
        cli('--init-workspace', '--data-dir', data, error='Select a new workspace directory')
        cli(*args, error='Set the Super Admin email and password')
        path = data / suite.DATABASE
        password = 'Synthetic commercial password 241'
        with closing(model.admin.connect(path)) as db, db:
            identity.set_password(db, 'workspace-admin', identity.password_config('operator@example.test', password))
        email = 'owner@example.test'
        invite = suite_pilot.issue(path, 'workspace-admin', email)
        fields = {'email': email, 'name': 'Example Organization', 'owner': 'Example Owner',
                  'invite': invite, 'password': password, 'confirm': password}
        assert suite_pilot.register(path, fields, password_auth=True, commercial=True) is None
        request = suite_pilot.requests(path)[0]
        tenant = request['tenant']
        assert request['state'] == 'pending' and tenant.startswith('org-')
        try:
            suite_pilot.register(path, fields, password_auth=True, commercial=True)
        except ValueError as error:
            assert 'invitation' in str(error)
        else:
            raise AssertionError('Reused invitation')
        assert identity.authenticate_password(path, email, password, '', surface='customer')
        verify_authenticator_enrollment(path, 'workspace-admin', 'platform', suite.SuiteAdminHandler,
                                        'https://127.0.0.1:8890')
        verify_authenticator_enrollment(path, 'owner-' + request['id'], 'customer', suite.SuiteCustomerHandler,
                                        'https://workspace.example.test')
        suite_pilot.review(path, 'workspace-admin', request['id'], 'approve', commercial=True)
        suite_pilot.review(path, 'workspace-admin', request['id'], 'approve', commercial=True)
        with closing(model.admin.connect(path)) as db:
            assert db.execute('SELECT active FROM v18_tenants WHERE id=?', (tenant,)).fetchone()[0] == 1
            assert db.execute('SELECT count(*) FROM tenant_approvals WHERE tenant=?', (tenant,)).fetchone()[0] == 1
            for table in ('v18_domains', 'v18_consent'):
                assert db.execute(f'SELECT count(*) FROM {table} WHERE tenant=?', (tenant,)).fetchone()[0] == 0
        assert 'pilot_held' not in customer_views.pilot_registration(password_auth=True, commercial=True)
        assert 'pilot_held' in customer_views.pilot_registration()
        handler = Mock(server=SimpleNamespace(commercial=True, pilot=True, database=path, payment_provider=None))
        handler.allowed_host.return_value = True
        handler.session.return_value = SimpleNamespace(enrollment_only=False)
        suite.SuiteCustomerHandler.client_billing(handler, post=True)
        handler.reply.assert_called_once_with(HTTPStatus.FORBIDDEN)
        handler.reset_mock()
        suite.SuiteCustomerHandler.client_billing(handler, receipt_id='test-receipt')
        handler.reply.assert_called_once_with(HTTPStatus.NOT_FOUND)
        handler.reset_mock()
        suite.SuiteCustomerHandler.pilot_sample(handler)
        handler.reply.assert_called_once_with(HTTPStatus.NOT_FOUND)
        model.create_tenant(path, 'rival', 'Rival Workspace', (1, 1, 1, 1))
        verify_held_workflow(path, tenant, 'owner-' + request['id'], 'rival')
        verify_server_control(path)
        verify_engagement(path, tenant, 'owner-' + request['id'], 'rival')
    print('PASS: commercial startup, MFA, organization approval, DNS ownership, held API/campaign/automation, scoped reporting, '
          'ESP server controls, HTML import, campaign subjects, tracking and reviewed re-subscribes')


if __name__ == '__main__':
    main()
