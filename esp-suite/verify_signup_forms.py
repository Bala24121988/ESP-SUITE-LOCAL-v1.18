"""Verify demo subscriber consent intake, confirmation and tenant boundaries."""

from contextlib import ExitStack, closing
from pathlib import Path
import re
import socket
from tempfile import TemporaryDirectory
from threading import RLock, Thread

import model
import suite
from verify_customer import Browser


TENANT = 'northstar'
ADDRESS = 'subscriber@forms.example.test'


def exercise(path, portal, codes):
    owner = Browser(portal.server_port)
    owner.login(codes[2])
    visitor = Browser(portal.server_port)
    assert owner.post('/contacts', 'import', list='signup-list', name='Signup List',
                      csv='email,status,source\nexisting@forms.example.test,granted,Fixture')[0] == 303
    assert owner.post('/forms', 'signup-form-create', id='news-form', title='News signup',
                      statement='I agree to receive the Northstar newsletter.', list='signup-list')[0] == 303
    assert 'Open signup form' not in owner.request('/forms')[1]
    assert owner.post('/forms', 'signup-form-publish', id='news-form')[0] == 303
    public = re.search(r'href="(/subscribe/[A-Za-z0-9_-]{24})"', owner.request('/forms')[1])[1]
    assert 'Northstar newsletter' in visitor.request(public)[1]

    other = Browser(portal.server_port)
    other.login(suite.provision_owner(path, 'workspace-admin', 'papertrail',
                                      {'account': 'papertrail-owner', 'name': 'Other Owner'}))
    assert 'News signup' not in other.request('/forms')[1]
    assert other.post('/forms', 'signup-form-unpublish', id='news-form')[0] == 400

    def request_link(address, consent='yes'):
        status, content = visitor.request(public, {'recipient': address, 'consent': consent})
        assert status == 200
        return re.search(r'href="(/subscribe/confirm/[A-Za-z0-9_-]{43})"', content)

    assert visitor.request(public, {'recipient': ADDRESS})[0] == 400
    confirm = request_link(ADDRESS)[1]
    assert visitor.request(confirm)[0] == 200
    with closing(model.admin.connect(path)) as db:
        assert not db.execute('SELECT 1 FROM v18_consent WHERE tenant=? AND recipient=?', (TENANT, ADDRESS)).fetchone()
        assert not db.execute('SELECT 1 FROM customer_list_members WHERE tenant=? AND recipient=?', (TENANT, ADDRESS)).fetchone()
        row = db.execute('SELECT statement FROM suite_signup_requests WHERE tenant=? AND recipient=?', (TENANT, ADDRESS)).fetchone()
        assert row[0] == 'I agree to receive the Northstar newsletter.'
    for _ in range(2):
        assert visitor.request(confirm, {})[0] == 200

    late = 'suppressed-later@forms.example.test'
    later_path = request_link(late)[1]
    model.suppress_recipient(path, TENANT, late)
    assert visitor.request(later_path, {})[0] == 400
    assert request_link(late) is None
    expired = 'expired@forms.example.test'
    expired_path = request_link(expired)[1]
    with closing(model.admin.connect(path)) as db, db:
        db.execute('UPDATE suite_signup_requests SET expires_at=0 WHERE tenant=? AND recipient=?', (TENANT, expired))
    assert visitor.request(expired_path, {})[0] == 400

    unpublished = request_link('after-unpublish@forms.example.test')[1]
    assert owner.post('/forms', 'signup-form-unpublish', id='news-form')[0] == 303
    assert visitor.request(public)[0] == 404
    assert visitor.request(unpublished, {})[0] == 400
    with closing(model.admin.connect(path)) as db:
        assert db.execute('SELECT status FROM v18_consent WHERE tenant=? AND recipient=?', (TENANT, ADDRESS)).fetchone()[0] == 'granted'
        assert db.execute('SELECT list FROM customer_list_members WHERE tenant=? AND recipient=?', (TENANT, ADDRESS)).fetchone()[0] == 'signup-list'
        assert db.execute("SELECT COUNT(*) FROM v18_audit WHERE tenant=? AND action='suite_signup_confirmed'", (TENANT,)).fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM suite_message_data').fetchone()[0] == 0


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory(prefix='esp-signup-verify-') as temporary:
        folder = Path(temporary)
        with suite.workspace_lock(folder), ExitStack() as stack:
            path, codes = suite.open_workspace(folder, demo=True)
            lock = RLock()
            portal = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteCustomerHandler, lock, demo_signup=True))
            worker = Thread(target=portal.serve_forever)
            worker.start()
            stack.callback(worker.join)
            stack.callback(portal.shutdown)
            exercise(path, portal, codes)
    print('PASS: demo signup publication, explicit consent, confirmation replay, list enrollment, expiry and suppression')


if __name__ == '__main__':
    main()
