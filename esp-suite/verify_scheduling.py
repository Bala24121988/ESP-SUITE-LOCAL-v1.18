"""Verify local automatic scheduling, authorization, and clean recovery."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import socket
import sys
import socketserver
from tempfile import TemporaryDirectory
from threading import Event, RLock, Thread
import time

if '--without-unix-server' in sys.argv and hasattr(socketserver, 'UnixStreamServer'):
    del socketserver.UnixStreamServer

import model
import suite
import suite_scheduler
from verify_customer import Browser


TENANT = 'northstar'
SENDER = 'demo@northstar.example.test'
RECIPIENT = 'reader@scheduler.example.test'


def clock_value(seconds=3600):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).strftime('%Y-%m-%dT%H:%M')


def issue(path, tenant):
    with closing(model.admin.connect(path)) as db:
        token = model.admin.issue_key(db, tenant, 'api')
    model.manage_credential(path, tenant, 'credential-activate', credential=token['credential_id'])
    return token


def counts(path):
    with closing(model.admin.connect(path)) as db:
        return tuple(db.execute(sql, (TENANT,)).fetchone()[0] for sql in (
            "SELECT COUNT(*) FROM v18_submissions WHERE tenant=?",
            "SELECT COUNT(*) FROM v18_usage WHERE tenant=?",
        ))


def state(path, campaign):
    with closing(model.admin.connect(path)) as db:
        return db.execute('''SELECT c.state,s.reason,c.scheduled_at FROM customer_campaigns c LEFT JOIN suite_schedules s
                             ON c.tenant=s.tenant AND c.id=s.campaign WHERE c.tenant=? AND c.id=?''',
                          (TENANT, campaign)).fetchone()[:]


def test_scheduler(path, owner):
    token = issue(path, TENANT)
    foreign = issue(path, 'papertrail')
    key = token['secret']
    assert owner.post('/contacts', 'save', recipient=RECIPIENT, source='Scheduler test', status='granted')[0] == 303
    assert owner.post('/templates', 'save', id='test-template', name='Test Template', subject='Test', body='Synthetic.')[0] == 303

    def draft(campaign, *, recipient=RECIPIENT, audience=''):
        assert owner.post('/campaigns', 'draft', id=campaign, name=campaign, sender=SENDER, recipient=recipient,
                          template='test-template', list=audience)[0] == 303

    def arm(campaign, **options):
        return owner.post('/campaigns', 'schedule', **({'id': campaign, 'scheduled_at': clock_value(), 'key': key} | options))

    before = counts(path)
    draft('normal')
    assert arm('normal', key='')[0] == 400
    assert arm('normal', key=foreign['secret'])[0] == 400
    assert arm('normal', scheduled_at=clock_value(-3600))[0] == 400
    assert arm('normal')[0] == 303
    assert 'Automatic queueing armed' in owner.request('/campaigns')[1]
    assert owner.post('/campaigns', 'hold', id='normal', key=key)[0] == 400
    assert key.encode() not in path.read_bytes()
    _, _, due = state(path, 'normal')
    assert suite_scheduler.process_due(path, due - 1) == 0
    assert suite_scheduler.process_due(path, due) == 1
    assert suite_scheduler.process_due(path, due + 1) == 0
    assert state(path, 'normal')[0] == 'queued'
    assert counts(path) == (before[0] + 1, before[1] + 1)
    assert 'Held' in owner.request('/messages')[1]

    for campaign, operation in (('paused', 'pause'), ('cancelled', 'cancel')):
        draft(campaign)
        assert arm(campaign)[0] == 303
        assert owner.post('/campaigns', operation, id=campaign)[0] == 303
        _, _, scheduled = state(path, campaign)
        assert suite_scheduler.process_due(path, scheduled) == 0

    # Put the failure after an eligible recipient, so the test verifies rollback of earlier writes.
    excluded = 'z-last@scheduler.example.test'
    listing = f'email,status,source\n{RECIPIENT},granted,Consent\n{excluded},granted,Consent'
    assert owner.post('/contacts', 'import', list='scheduler-list', name='Scheduler List', csv=listing)[0] == 303
    draft('late-opt-out', recipient='', audience='scheduler-list')
    assert arm('late-opt-out')[0] == 303
    model.suppress_recipient(path, TENANT, excluded)
    before_failure = counts(path)
    _, _, scheduled = state(path, 'late-opt-out')
    assert suite_scheduler.process_due(path, scheduled) == 1
    assert state(path, 'late-opt-out')[:2] == ('paused', 'Recipient consent missing')
    assert counts(path) == before_failure

    alternate = 'second@scheduler.example.test'
    csv_data = f'email,status,source\n{RECIPIENT},granted,Consent\n{alternate},granted,Consent'
    assert owner.post('/contacts', 'import', list='quota-list', name='Quota List', csv=csv_data)[0] == 303
    draft('quota-blocked', recipient='', audience='quota-list')
    assert arm('quota-blocked')[0] == 303
    model.update_limits(path, TENANT, (1, 1000, 5000, 100000))
    _, _, scheduled = state(path, 'quota-blocked')
    assert suite_scheduler.process_due(path, scheduled) == 1
    assert state(path, 'quota-blocked')[:2] == ('paused', 'rpm quota exceeded')
    assert counts(path) == before_failure
    model.update_limits(path, TENANT, (60, 1000, 5000, 100000))

    draft('revoked')
    assert arm('revoked')[0] == 303
    model.manage_credential(path, TENANT, 'credential-revoke', credential=token['credential_id'])
    _, _, scheduled = state(path, 'revoked')
    assert suite_scheduler.process_due(path, scheduled) == 1
    assert state(path, 'revoked')[:2] == ('paused', 'The workspace or scheduled API key is inactive.')
    assert counts(path) == before_failure

    key = issue(path, TENANT)['secret']
    draft('owner-reset')
    assert arm('owner-reset')[0] == 303
    new_code = suite.provision_owner(path, 'workspace-admin', TENANT,
                                     {'account': 'northstar-owner', 'operation': 'customer-owner-reset'})
    _, _, scheduled = state(path, 'owner-reset')
    assert suite_scheduler.process_due(path, scheduled) == 1
    assert state(path, 'owner-reset')[:2] == ('paused', 'The owner’s scheduling authorization changed.')
    assert counts(path) == before_failure
    owner.login(new_code)

    draft('worker-start')
    assert arm('worker-start')[0] == 303
    with closing(model.admin.connect(path)) as db, db:
        db.execute("UPDATE customer_campaigns SET scheduled_at=? WHERE tenant=? AND id='worker-start'",
                   (int(time.time()) - 1, TENANT))


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory(prefix='esp-schedule-verify-') as directory:
        workspace = Path(directory)
        with suite.workspace_lock(workspace):
            path, codes = suite.open_workspace(workspace, demo=True)
            lock = RLock()
            with suite.SuiteServer(0, path, suite.SuiteCustomerHandler, lock) as server:
                thread = Thread(target=server.serve_forever)
                thread.start()
                try:
                    owner = Browser(server.server_port)
                    owner.login(codes[2])
                    test_scheduler(path, owner)
                finally:
                    server.shutdown()
                    thread.join()

        # Reopen the persistent workspace and let the actual worker find the overdue campaign.
        with suite.workspace_lock(workspace):
            assert suite.open_workspace(workspace) == (path, None)
            stop = Event()
            worker = Thread(target=suite_scheduler.serve, args=(path, lock, stop))
            worker.start()
            try:
                deadline = time.monotonic() + 3
                while state(path, 'worker-start')[0] != 'queued' and time.monotonic() < deadline:
                    time.sleep(.02)
                assert state(path, 'worker-start')[0] == 'queued'
            finally:
                stop.set()
                worker.join()
            with closing(model.admin.connect(path)) as db:
                assert db.execute('SELECT COUNT(*) FROM v18_dispatch WHERE attempts>0').fetchone()[0] == 0

        # Exercise the v1 shape, with a preexisting scheduled job that has no delegation.
        with closing(model.admin.connect(path)) as db, db:
            db.execute('DROP TABLE suite_schedules')
            db.execute('DROP INDEX suite_campaigns_due')
            db.execute('DROP TABLE suite_lab_rehearsals')
            db.execute('DROP TABLE suite_checkouts')
            for table in ('suite_commercial_domain_challenges', 'staff_passwords', 'client_webhook_inbox', 'client_payments', 'client_webhooks', 'client_subscriptions', 'client_plans',
                          'suite_pilot_requests', 'suite_ai_requests', 'suite_ai_credits', 'suite_channel_drafts', 'suite_phone_consent',
                          'suite_template_images', 'suite_block_library', 'suite_template_layouts', 'suite_template_options', 'suite_contact_profiles', 'suite_signup_requests', 'suite_signup_forms', 'suite_campaign_history', 'suite_campaign_reviews', 'suite_campaign_policy',
                          'suite_campaign_segments', 'suite_segments', 'suite_contact_tags'):
                db.execute(f'DROP TABLE {table}')
            for column in suite.suite_delivery_lab.COLUMNS:
                db.execute(f'ALTER TABLE v18_submissions DROP COLUMN {column}')
            db.execute('DROP TABLE IF EXISTS workspace_design_fonts')
            db.execute('DROP TABLE IF EXISTS workspace_brands')
            db.execute('DROP TABLE IF EXISTS workspace_survey_answers')
            db.execute('DROP TABLE IF EXISTS workspace_surveys')
            db.execute('DROP TABLE IF EXISTS client_plan_publications')
            db.execute('DROP TABLE IF EXISTS workspace_onboarding')
            db.execute('DROP TABLE IF EXISTS client_live_merchant')
            db.execute('PRAGMA user_version=1')
            db.execute("UPDATE customer_campaigns SET state='scheduled' WHERE tenant=? AND id='paused'", (TENANT,))
        with suite.workspace_lock(workspace):
            assert suite.open_workspace(workspace) == (path, None)
            _, _, scheduled = state(path, 'paused')
            assert state(path, 'paused')[0] == 'scheduled'
            assert suite_scheduler.process_due(path, scheduled) == 0
    print('PASS: scheduled holds, durable restart, policy rollback, revocation, pause/cancel, and v1 migration')


if __name__ == '__main__':
    main()
