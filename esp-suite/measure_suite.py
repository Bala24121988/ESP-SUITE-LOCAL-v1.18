"""Measure a bounded synthetic admin, customer, and held API workload over HTTPS."""

from collections import defaultdict
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from http.client import HTTPSConnection
import json
from math import ceil
from pathlib import Path
import resource
import socket
import ssl
from tempfile import TemporaryDirectory
from threading import Event, RLock, Thread
from time import perf_counter, time

import model
import suite
import suite_scheduler
from verify_suite_tls import make_certificate, request, start_server


TENANTS = 12
CONTACTS = 300
PORTAL_READS = 240
ADMIN_READS = 120
NEW_SUBMISSIONS = 60


def seed(path):
    credentials = []
    for index in range(TENANTS):
        tenant = f'load-{index:02}'
        domain = f'{tenant}.example.test'
        model.create_tenant(path, tenant, f'Load tenant {index}', (240, 2400, 12000, 120000))
        with closing(model.admin.connect(path)) as db, db:
            now = int(time())
            db.execute('INSERT INTO v18_domains VALUES (?,?,?,?,?)', (tenant, domain, None, now, 1))
            db.executemany('INSERT INTO v18_consent VALUES (?,?,?,?,?)',
                           ((tenant, f'contact-{contact:03}@{domain}', 'granted', 'Synthetic load fixture', now)
                            for contact in range(CONTACTS)))
        model.approve_tenant(path, tenant)
        model.change_tenant(path, tenant, 'activate')
        code = suite.provision_owner(path, 'workspace-admin', tenant, {'account': tenant + '-owner', 'name': 'Synthetic owner'})
        with closing(model.admin.connect(path)) as db:
            token = model.admin.issue_key(db, tenant, 'api')
        model.manage_credential(path, tenant, 'credential-activate', credential=token['credential_id'])
        credentials.append((domain, code, token['secret']))
    return credentials


def cookie(server, context, code):
    status, headers, _ = request(server, context, '/login', fields={'code': code},
                                  origin=f'https://127.0.0.1:{server.server_port}')
    assert status == 303
    return headers['Set-Cookie'].split('; ', 1)[0]


def api_call(server, context, credentials, sequence):
    domain, _, key = credentials[sequence % TENANTS]
    payload = {'request_id': f'load-{sequence}', 'sender': f'notice@{domain}',
               'recipient': f'contact-{sequence % CONTACTS:03}@{domain}', 'subject': 'Synthetic load message',
               'body': 'Held in the local suite during the bounded workload.'}
    with closing(HTTPSConnection('127.0.0.1', server.server_port, context=context, timeout=10)) as client:
        client.request('POST', suite.MESSAGE_PATH, json.dumps(payload),
                       {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
        with client.getresponse() as response:
            return response.status, json.loads(response.read())


def mixed_workload(path, management, portal, context, admin_code, credentials, *, offset=0, clients=4):
    management_cookie = cookie(management, context, admin_code)
    customer_cookies = [cookie(portal, context, code) for _, code, _ in credentials]
    admin_routes = ('/', '/tenants', '/queue', '/billing')
    workspace_routes = ('/contacts', '/campaigns', '/messages', '/analytics')
    operations = []
    for index in range(PORTAL_READS):
        operations.append(('customer_read', index))
        if index < ADMIN_READS:
            operations.append(('admin_read', index))
        if index < NEW_SUBMISSIONS * 2:
            operations.append(('api_submit_or_retry', offset + index % NEW_SUBMISSIONS))

    def request_once(item):
        category, index = item
        start = perf_counter()
        if category == 'admin_read':
            status, _, _ = request(management, context, admin_routes[index % len(admin_routes)], cookie=management_cookie)
            assert status == 200
        elif category == 'customer_read':
            page = workspace_routes[(index // TENANTS) % len(workspace_routes)]
            status, _, _ = request(portal, context, page, cookie=customer_cookies[index % TENANTS])
            assert status == 200
        else:
            status, receipt = api_call(portal, context, credentials, index)
            assert status in (200, 202) and receipt['state'] == 'held'
        return category, (perf_counter() - start) * 1000, status

    timings = defaultdict(list)
    statuses = defaultdict(int)
    begin = perf_counter()
    with ThreadPoolExecutor(max_workers=clients) as pool:
        for category, elapsed, status in pool.map(request_once, operations):
            timings[category].append(elapsed)
            statuses[(category, status)] += 1
    duration = perf_counter() - begin
    assert statuses[('api_submit_or_retry', 202)] == NEW_SUBMISSIONS
    assert statuses[('api_submit_or_retry', 200)] == NEW_SUBMISSIONS
    with closing(model.admin.connect(path)) as db:
        assert db.execute('SELECT COUNT(*) FROM suite_message_data').fetchone()[0] == offset + NEW_SUBMISSIONS
        assert db.execute('SELECT COALESCE(SUM(recipients),0) FROM v18_usage').fetchone()[0] == offset + NEW_SUBMISSIONS
        assert db.execute("SELECT COUNT(*) FROM v18_dispatch WHERE state='held' AND attempts=0").fetchone()[0] == offset + NEW_SUBMISSIONS
    return {
        'tenants': TENANTS,
        'contacts': TENANTS * CONTACTS,
        'clients': clients,
        'duration_seconds': round(duration, 3),
        'requests': len(operations),
        'failure_count': 0,
        'requests_per_second': round(len(operations) / duration, 1),
        'held_reservations': NEW_SUBMISSIONS,
        'idempotent_retries': NEW_SUBMISSIONS,
        'p95_ms': {category: round(sorted(sample)[ceil(len(sample) * .95) - 1], 2)
                   for category, sample in timings.items()},
        'peak_rss_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }


def main():
    global CONTACTS, PORTAL_READS, ADMIN_READS, NEW_SUBMISSIONS
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rounds', type=int, default=1)
    parser.add_argument('--clients', type=int, default=4)
    parser.add_argument('--contacts', type=int, default=CONTACTS)
    parser.add_argument('--portal-reads', type=int, default=PORTAL_READS)
    parser.add_argument('--admin-reads', type=int, default=ADMIN_READS)
    parser.add_argument('--submissions', type=int, default=NEW_SUBMISSIONS)
    args = parser.parse_args()
    if not (1 <= args.rounds <= 20 and 1 <= args.clients <= 16 and 1 <= args.contacts <= 100000
            and 1 <= args.submissions <= 120 and 2 * args.submissions <= args.portal_reads <= 2000
            and 1 <= args.admin_reads <= args.portal_reads):
        parser.error('Use a bounded workload: rounds 1-20, clients 1-16, contacts 1-100000, submissions 1-120, '
                     'portal reads between twice submissions and 2000, admin reads between 1 and portal reads.')
    CONTACTS, PORTAL_READS = args.contacts, args.portal_reads
    ADMIN_READS, NEW_SUBMISSIONS = args.admin_reads, args.submissions
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory(prefix='esp-suite-mixed-') as temporary:
        directory = Path(temporary)
        cert, key = make_certificate(directory)
        tls = suite.load_tls(cert, key)
        context = ssl.create_default_context(cafile=str(cert))
        with suite.workspace_lock(directory), ExitStack() as stack:
            path, codes = suite.open_workspace(directory)
            credentials = seed(path)
            mutations = RLock()
            management = start_server(stack, path, suite.SuiteAdminHandler, tls, mutations)
            portal = start_server(stack, path, suite.SuiteCustomerHandler, tls, mutations)
            stop = Event()
            worker = Thread(target=suite_scheduler.serve, args=(path, mutations, stop))
            worker.start()
            stack.callback(worker.join)
            stack.callback(stop.set)
            rounds = []
            for index in range(args.rounds):
                rounds.append(mixed_workload(path, management, portal, context, codes[0], credentials,
                                             offset=index * NEW_SUBMISSIONS, clients=args.clients))
                print(f'PASS: workload round {index + 1}/{args.rounds}', flush=True)
            with closing(model.admin.connect(path)) as db:
                assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
                assert db.execute('PRAGMA foreign_key_check').fetchall() == []
                assert db.execute('SELECT COALESCE(SUM(attempts),0) FROM v18_dispatch').fetchone()[0] == 0
            print(json.dumps({'rounds': rounds, 'total_requests': sum(r['requests'] for r in rounds),
                              'total_seconds': round(sum(r['duration_seconds'] for r in rounds), 3),
                              'held_reservations': args.rounds * NEW_SUBMISSIONS,
                              'failure_count': 0, 'dispatch_attempts': 0,
                              'integrity': 'ok', 'foreign_key_violations': 0}, indent=2))


if __name__ == '__main__':
    main()
