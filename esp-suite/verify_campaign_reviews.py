"""Exercise consent, audience snapshots and campaign approval over both portals."""

from contextlib import ExitStack, closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import RLock, Thread
from urllib.parse import urlencode

import model
import suite
import suite_scheduler
from verify_customer import Browser


TENANT = 'northstar'
SENDER = 'campaign@northstar.example.test'
BASE = 'reader@segment.example.test'
LATER = 'later@segment.example.test'


def exercise(path, management, portal, codes):
    owner = Browser(portal.server_port)
    operator = Browser(management.server_port)
    auditor = Browser(management.server_port)
    owner.login(codes[2])
    operator.login(codes[0])
    auditor.login(codes[1])
    other = Browser(portal.server_port)
    other.login(suite.provision_owner(path, 'workspace-admin', 'papertrail',
                                      {'account': 'papertrail-owner', 'name': 'Other Owner'}))
    target = '/tenants/' + TENANT
    token = model.manage_credential(path, TENANT, 'credential-issue', channel='api')
    model.manage_credential(path, TENANT, 'credential-activate', credential=token['credential_id'])
    key = token['secret']

    def draft(ident):
        return owner.post('/campaigns', 'draft', id=ident, name=ident, sender=SENDER,
                          template='newsletter', segment='trial-segment')

    def schedule(ident):
        future = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
        return owner.post('/campaigns', 'schedule', id=ident, scheduled_at=future, key=key)

    def revise(ident):
        return owner.post('/campaigns', 'revise', id=ident, name=ident, sender=SENDER, template='newsletter')

    consent_csv = 'email,status,source\n' + '\n'.join(f'{address},granted,Fixture' for address in
        (BASE, LATER, 'excluded@another.example.test', 'suppressed@segment.example.test'))
    assert owner.post('/contacts', 'import', list='trial-list', name='Trial List', csv=consent_csv)[0] == 303
    for address in (BASE, 'excluded@another.example.test', 'suppressed@segment.example.test'):
        assert owner.post('/contacts', 'tag-add', recipient=address, tag='early-user')[0] == 303
    assert other.post('/contacts', 'tag-add', recipient=BASE, tag='early-user')[0] == 400
    model.suppress_recipient(path, TENANT, 'suppressed@segment.example.test')
    assert owner.post('/contacts', 'segment-save', id='trial-segment', name='Early users',
                      domain='segment.example.test', list='trial-list', tag='early-user')[0] == 303
    assert other.post('/contacts', 'segment-save', id='foreign-segment', name='Foreign', list='trial-list')[0] == 400
    assert 'Early users' in owner.request('/contacts')[1] and 'Early users' not in other.request('/contacts')[1]
    status, page = owner.request('/contacts?q=reader%40segment.example.test&consent=granted')
    assert status == 200 and BASE in page and LATER not in page
    assert other.request('/contacts?q=reader%40segment.example.test')[1].count(BASE) == 1  # Search field only.
    withdrawn = 'withdrawn@segment.example.test'
    suppressed = 'suppressed@segment.example.test'
    assert owner.post('/contacts', 'save', recipient=withdrawn, status='withdrawn', source='Fixture')[0] == 303
    for consent, visible, hidden in (('granted', BASE, (withdrawn, suppressed)),
                                     ('withdrawn', withdrawn, (BASE, suppressed)),
                                     ('suppressed', suppressed, (BASE, withdrawn))):
        query = urlencode({'q': '@segment.example.test', 'consent': consent, 'page': '9999'})
        status, page = owner.request('/contacts?' + query)
        assert status == 200 and visible in page and all(address not in page for address in hidden)
    status, page = owner.request('/contacts?' + urlencode({'q': 'missing@example.test', 'page': '9999'}))
    assert status == 200 and BASE not in page and suppressed not in page
    template = {'id': 'newsletter', 'name': 'Newsletter', 'subject': 'Original subject', 'body': 'Original body.'}
    assert owner.post('/templates', 'save', **template)[0] == 303
    assert draft('segment-campaign')[0] == 303
    assert other.post('/campaigns', 'draft', id='foreign-campaign', name='Foreign', sender=SENDER,
                      template='newsletter', segment='trial-segment')[0] == 400

    # Changing a tag changes future segments without altering an existing draft's audience.
    assert owner.post('/contacts', 'tag-add', recipient=LATER, tag='early-user')[0] == 303
    assert owner.post('/contacts', 'tag-remove', recipient=BASE, tag='early-user')[0] == 303
    assert 'Early users · 1 contacts' in owner.request('/campaigns')[1]
    with closing(model.admin.connect(path)) as db:
        assert db.execute('SELECT recipient FROM customer_campaign_recipients WHERE tenant=? AND campaign=?',
                          (TENANT, 'segment-campaign')).fetchall()[0][0] == BASE

    assert auditor.post(target, 'campaign-review-policy', required='yes')[0] == 403
    assert operator.post(target, 'campaign-review-policy', required='yes')[0] == 303
    assert schedule('segment-campaign')[0] == 400
    assert owner.post('/campaigns', 'hold', id='segment-campaign', key=key)[0] == 400
    for _ in range(2):
        assert owner.post('/campaigns', 'request-review', id='segment-campaign')[0] == 303
    admin_page = operator.request(target)[1]
    assert 'Original subject' in admin_page and BASE in admin_page and LATER not in admin_page
    assert '>Approve</button>' in admin_page and '>Reject</button>' in admin_page
    assert 'Allow repeat use' not in admin_page and 'Review reason' not in admin_page
    assert 'consent evidence reference' not in admin_page
    assert auditor.post(target, 'campaign-review-changes', id='segment-campaign')[0] == 403
    assert auditor.post(target, 'campaign-review-approve', id='segment-campaign')[0] == 403
    assert operator.post(target, 'campaign-review-changes', id='segment-campaign')[0] == 303
    assert 'Rejected' in owner.request('/campaigns')[1]
    assert owner.post('/campaigns', 'request-review', id='segment-campaign')[0] == 400
    assert revise('segment-campaign')[0] == 400
    assert owner.post('/templates', 'save', **(template | {'subject': 'Approved subject'}))[0] == 303
    assert revise('segment-campaign')[0] == 303
    assert owner.post('/campaigns', 'request-review', id='segment-campaign')[0] == 303
    assert 'Approved subject' in operator.request(target)[1]
    assert operator.post(target, 'campaign-review-approve', id='segment-campaign')[0] == 303
    assert schedule('segment-campaign')[0] == 303
    assert operator.post(target, 'campaign-review-changes', id='segment-campaign', reason='Hold this version.')[0] == 303
    assert 'Platform approval was withdrawn.' in owner.request('/campaigns')[1]
    assert suite_scheduler.process_due(path, int((datetime.now(timezone.utc) + timedelta(hours=2)).timestamp())) == 0

    assert draft('fresh-segment')[0] == 303
    assert owner.post('/campaigns', 'request-review', id='fresh-segment')[0] == 303
    assert operator.post(target, 'campaign-review-approve', id='fresh-segment')[0] == 303
    for _ in range(2):
        assert owner.post('/campaigns', 'hold', id='fresh-segment', key=key)[0] == 303
    assert LATER in owner.request('/messages')[1] and BASE not in owner.request('/messages')[1]

    # Enabling required approval also applies to due schedules armed under the prior policy.
    assert operator.post(target, 'campaign-review-policy', required='no')[0] == 303
    assert draft('legacy-policy')[0] == 303
    assert schedule('legacy-policy')[0] == 303
    assert operator.post(target, 'campaign-review-policy', required='yes')[0] == 303
    assert suite_scheduler.process_due(path, int((datetime.now(timezone.utc) + timedelta(hours=2)).timestamp())) == 1

    with closing(model.admin.connect(path)) as db:
        assert db.execute('SELECT COUNT(*) FROM suite_message_data').fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM v18_dispatch WHERE attempts>0').fetchone()[0] == 0
        history = db.execute('''SELECT action,actor FROM suite_campaign_history WHERE tenant=? AND campaign=?
                                ORDER BY event''', (TENANT, 'segment-campaign')).fetchall()
        assert [tuple(row) for row in history] == [
            ('Requested', 'northstar-owner'), ('Changes requested', 'workspace-admin'),
            ('Revised', 'northstar-owner'), ('Requested', 'northstar-owner'),
            ('Approved', 'workspace-admin'), ('Changes requested', 'workspace-admin'),
        ]
        assert db.execute("SELECT state FROM customer_campaigns WHERE tenant=? AND id='legacy-policy'", (TENANT,)).fetchone()[0] == 'paused'

    assert draft('reuse-source')[0] == 303
    assert owner.post('/campaigns', 'request-review', id='reuse-source')[0] == 303
    assert operator.post(target, 'campaign-review-approve', id='reuse-source', reuse='yes')[0] == 400
    content = template | {'body': 'Northstar newsletter. Unsubscribe: https://northstar.example.test/leave'}
    assert owner.post('/templates', 'save', **content)[0] == 303
    assert revise('reuse-source')[0] == 303
    assert owner.post('/campaigns', 'request-review', id='reuse-source')[0] == 303
    assert operator.post(target, 'campaign-review-approve', id='reuse-source', reuse='yes')[0] == 400
    assert operator.post(target, 'campaign-review-approve', id='reuse-source', reuse='yes',
                         reason='US newsletter fixture, opt-in register QA-1.')[0] == 303
    assert draft('repeat')[0] == 303
    with closing(model.admin.connect(path)) as db:
        submitted, state = db.execute("SELECT submitted_at,state FROM suite_campaign_reviews WHERE tenant=? AND campaign='repeat'",
                                      (TENANT,)).fetchone()
        assert state == 'pending'
    assert schedule('repeat')[0] == 400
    assert operator.post(target, 'campaign-review-approve', id='repeat')[0] == 400
    assert owner.post('/campaigns', 'request-review', id='repeat')[0] == 303
    suite.suite_campaigns.process_template_reviews(path, submitted + 899)
    assert owner.post('/campaigns', 'hold', id='repeat', key=key)[0] == 400
    suite.suite_campaigns.process_template_reviews(path, submitted + 900)
    suite.suite_campaigns.process_template_reviews(path, submitted + 901)
    with closing(model.admin.connect(path)) as db:
        assert db.execute("SELECT state FROM suite_campaign_reviews WHERE tenant=? AND campaign='repeat'",
                          (TENANT,)).fetchone()[0] == 'approved'
        for sql, params in (
            ("UPDATE v18_domains SET active=0 WHERE tenant=?", (TENANT,)),
            ("UPDATE v18_consent SET status='withdrawn' WHERE tenant=? AND recipient=?", (TENANT, LATER)),
            ("UPDATE suite_campaign_history SET recorded_at=0 WHERE tenant=? AND campaign='reuse-source'", (TENANT,)),
        ):
            db.execute('BEGIN')
            db.execute(sql, params)
            try:
                suite.suite_campaigns.require_approval(db, TENANT, 'repeat')
            except ValueError as error:
                assert 'rechecking' in str(error)
            else:
                raise AssertionError('A repeat campaign retained approval after its evidence changed.')
            finally:
                db.rollback()
    assert draft('withdraw-before-due')[0] == 303
    assert owner.post('/campaigns', 'draft', id='wider', name='Wider', sender=SENDER,
                      template='newsletter', recipient=BASE)[0] == 303
    assert owner.post('/campaigns', 'request-review', id='wider')[0] == 303
    assert owner.post('/templates', 'save', **(content | {'subject': 'New claims'}))[0] == 303
    assert draft('new-revision')[0] == 303
    assert owner.post('/campaigns', 'request-review', id='new-revision')[0] == 303
    with closing(model.admin.connect(path)) as db:
        assert [r[0] for r in db.execute("""SELECT state FROM suite_campaign_reviews WHERE tenant=?
            AND campaign IN ('wider','new-revision')""", (TENANT,))] == ['pending', 'pending']
    for _ in range(2):
        assert owner.post('/campaigns', 'request-review', id='repeat')[0] == 303
    with closing(model.admin.connect(path)) as db:
        assert db.execute("SELECT state,reviewed_by FROM suite_campaign_reviews WHERE tenant=? AND campaign='repeat'",
                          (TENANT,)).fetchone()[:] == ('approved', None)
        assert db.execute("SELECT COUNT(*) FROM suite_campaign_history WHERE tenant=? AND campaign='repeat'",
                          (TENANT,)).fetchone()[0] == 2
    assert schedule('repeat')[0] == 303
    assert auditor.post(target, 'campaign-review-revoke-reuse', id='reuse-source')[0] == 403
    assert operator.post(target, 'campaign-review-revoke-reuse', id='reuse-source')[0] == 303
    suite.suite_campaigns.process_template_reviews(path, submitted + 3600)
    with closing(model.admin.connect(path)) as db:
        assert db.execute("SELECT state,reason FROM suite_campaign_reviews WHERE tenant=? AND campaign='withdraw-before-due'",
                          (TENANT,)).fetchone()[:] == ('pending', suite.suite_campaigns.MANUAL_REASON)
    assert suite_scheduler.process_due(path, int((datetime.now(timezone.utc) + timedelta(hours=2)).timestamp())) == 1
    assert owner.post('/campaigns', 'request-review', id='repeat')[0] == 303
    with closing(model.admin.connect(path)) as db:
        assert db.execute("SELECT state FROM suite_campaign_reviews WHERE tenant=? AND campaign='repeat'",
                          (TENANT,)).fetchone()[0] == 'pending'
        assert db.execute('SELECT COUNT(*) FROM suite_message_data').fetchone()[0] == 1


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory(prefix='esp-campaign-review-') as temporary:
        folder = Path(temporary)
        with suite.workspace_lock(folder), ExitStack() as stack:
            path, codes = suite.open_workspace(folder, demo=True)
            lock = RLock()
            management = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteAdminHandler, lock))
            portal = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteCustomerHandler, lock))
            for server in (management, portal):
                worker = Thread(target=server.serve_forever)
                worker.start()
                stack.callback(worker.join)
                stack.callback(server.shutdown)
            exercise(path, management, portal, codes)
    print('PASS: consent filters, contact tags, saved audiences, immutable snapshots, review and scheduler enforcement')


if __name__ == '__main__':
    main()
