"""Serve held pilot portals over synthetic organisations for browser UI sweeps.

Usage: python verify_ui_pilot.py ADMIN_PORT CUSTOMER_PORT

The customer portal runs with open sign-up, seeded with one organization still exploring and one
awaiting review. Payments use the offline Razorpay Test Mode fixture from verify_client_billing; it raises on any
route it does not model and never opens a network connection. No campaign scheduler runs, so
delivery stays held. The workspace is a temporary directory removed when standard input closes.
"""

from contextlib import ExitStack, closing
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
from threading import RLock, Thread

import model
import suite
from verify_client_billing import Provider


ORGANISATIONS = (
    ('owner@pilot-studios.example.test', 'Pilot Studios', 'Pilot owner', 'approve'),
    ('owner@harbor-arts.example.test', 'Harbor Arts', 'Harbor owner', None),
)


def seed(path):
    """Create one approved and one pending pilot organisation, plus one open invitation."""
    issued = []
    for email, name, owner, decision in ORGANISATIONS:
        invite = suite.suite_pilot.issue(path, 'workspace-admin', email)
        password = secrets.token_urlsafe(24)
        suite.suite_pilot.register(path, {'email': email, 'invite': invite, 'pilot_held': 'yes', 'name': name,
                                          'owner': owner, 'password': password, 'confirm': password},
                                   password_auth=True)
        if decision:
            with closing(model.admin.connect(path)) as db:
                ident = db.execute('SELECT id FROM suite_pilot_requests WHERE email=?', (email,)).fetchone()['id']
            suite.suite_pilot.review(path, 'workspace-admin', ident, decision)
            issued.append(('Pilot owner', email, password))
    suite.suite_pilot.issue(path, 'workspace-admin', 'invitee@new-org.example.test')
    # Open sign-up: one organization still exploring, one that has submitted its approval request.
    for email, name, label, request in (
            ('owner@juniper-books.example.test', 'Juniper Books', 'Explorer owner', None),
            ('owner@atlas-fitness.example.test', 'Atlas Fitness', 'Applicant owner',
             {'website': 'https://atlas-fitness.example.test', 'volume': '10k-50k',
              'purpose': 'A weekly class schedule and a monthly newsletter for members who joined at the front desk.'})):
        password = secrets.token_urlsafe(24)
        suite.suite_pilot.signup(path, {'email': email, 'name': name, 'owner': label, 'pilot_held': 'yes',
                                        'password': password, 'confirm': password})
        with closing(model.admin.connect(path)) as db:
            tenant = db.execute('SELECT tenant FROM suite_pilot_requests WHERE email=?', (email,)).fetchone()[0]
        suite.suite_plans.start(path, tenant, 'growth', 'monthly', None)
        if request:
            checkout = suite.suite_plans.workspace(path, tenant)[1]
            suite.suite_plans.simulate(path, tenant, checkout['id'])
            suite.suite_pilot.request_approval(path, tenant, request)
        issued.append((label, email, password))
    return issued


def main():
    admin_port, customer_port = (int(value) for value in sys.argv[1:3])
    with TemporaryDirectory(prefix='esp-ui-pilot-') as folder, ExitStack() as stack:
        path, _ = suite.open_workspace(Path(folder))
        suite.bootstrap_local_logins(path)
        for label, email, password in seed(path):
            print(f'{label} email: {email}\n{label} initial password: {password}', flush=True)
        lock, provider = RLock(), Provider()
        servers = [stack.enter_context(suite.SuiteServer(port, path, handler, lock, pilot=True,
                                                         payment_provider=provider, password_auth=True,
                                                         open_signup=handler is suite.SuiteCustomerHandler))
                   for port, handler in ((admin_port, suite.SuiteAdminHandler),
                                         (customer_port, suite.SuiteCustomerHandler))]
        servers[0].pilot_customer_origin = servers[1].browser_origin
        for server in servers:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            stack.callback(server.shutdown)
        print(f'Super Admin at http://127.0.0.1:{admin_port}/', flush=True)
        print(f'Customer Workspace at {servers[1].browser_origin}/', flush=True)
        sys.stdin.read()


if __name__ == '__main__':
    main()
