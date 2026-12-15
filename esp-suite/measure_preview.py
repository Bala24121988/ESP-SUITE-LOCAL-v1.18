"""Bounded timing baseline for synthetic browser routes on loopback."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
import json
import math
import resource
import re
import socket
from statistics import median
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter
from urllib.parse import urlencode

import app
import customer
import model


def http(server, path, cookie='', fields=None):
    port = server.server_port
    host = f'127.0.0.1:{port}'
    headers = {'Host': host, 'Cookie': cookie}
    if fields is not None:
        headers.update({'Origin': 'http://' + host, 'Content-Type': 'application/x-www-form-urlencoded'})
    with closing(HTTPConnection('127.0.0.1', port, timeout=10)) as conn:
        conn.request('POST' if fields is not None else 'GET', path,
                     urlencode(fields) if fields is not None else None, headers)
        with conn.getresponse() as reply:
            return reply.status, reply.getheader('Set-Cookie'), reply.read()


def measure(server, routes, code):
    status, header, _ = http(server, '/login', fields={'code': code})
    assert status == 303
    cookie = header.split(';', 1)[0]
    for route in routes:
        assert http(server, route, cookie)[0] == 200

    def request(route):
        begin = perf_counter()
        status, _, body = http(server, route, cookie)
        assert status == 200 and body
        return (perf_counter() - begin) * 1000

    workload = routes * 100
    started = perf_counter()
    with ThreadPoolExecutor(max_workers=4) as clients:
        times = sorted(clients.map(request, workload))
    duration = perf_counter() - started
    return {
        'requests': len(times), 'clients': 4, 'routes': list(routes), 'failures': 0,
        'requests_per_second': round(len(times) / duration, 1),
        'p50_ms': round(median(times), 2), 'p95_ms': round(times[math.ceil(len(times) * .95) - 1], 2),
        'max_ms': round(times[-1], 2),
    }


def measure_retries(server, code):
    account = 'northstar'
    with closing(model.admin.connect(server.database)) as db:
        credential = model.admin.issue_key(db, account, 'api')
    with closing(model.admin.connect(server.database)) as db, db:
        db.execute('UPDATE v18_credentials SET active=1 WHERE id=?', (credential['credential_id'],))
    customer.apply(server.database, '/templates', account, 'workspace-admin', {
        'operation': 'save', 'id': 'benchmark-template', 'name': 'Benchmark', 'subject': 'Benchmark',
        'body': 'Synthetic concurrency fixture',
    })
    status, header, _ = http(server, '/login', fields={'code': code})
    assert status == 303
    cookie = header.split(';', 1)[0]
    status, _, page = http(server, '/automation', cookie)
    assert status == 200
    csrf = re.search(rb'name="csrf" value="([^"]+)', page)[1].decode()
    payload = {'operation': 'simulate', 'csrf': csrf, 'key': credential['secret'], 'event': 'benchmark-event',
               'recipient': 'reader@news.example.test', 'sender': 'demo@northstar.example.test',
               'template': 'benchmark-template'}
    with closing(model.admin.connect(server.database)) as db:
        before = db.execute('SELECT COUNT(*) FROM v18_usage WHERE tenant=?', (account,)).fetchone()[0]
        submissions = db.execute('SELECT COUNT(*) FROM v18_submissions').fetchone()[0]

    with closing(model.admin.connect(server.database)) as db, db:
        db.execute('''CREATE TRIGGER rollback_fixture BEFORE INSERT ON customer_events
                      BEGIN SELECT RAISE(ABORT, 'synthetic event write failure'); END''')
    status, _, _ = http(server, '/automation', cookie, payload)
    assert status == 400
    with closing(model.admin.connect(server.database)) as db, db:
        assert db.execute('SELECT COUNT(*) FROM v18_usage WHERE tenant=?', (account,)).fetchone()[0] == before
        assert db.execute('SELECT COUNT(*) FROM customer_events WHERE tenant=?', (account,)).fetchone()[0] == 0
        db.execute('DROP TRIGGER rollback_fixture')

    def retry(_):
        status, _, _ = http(server, '/automation', cookie, payload)
        return status

    with ThreadPoolExecutor(max_workers=4) as clients:
        outcomes = list(clients.map(retry, range(24)))
    assert outcomes == [303] * 24
    with closing(model.admin.connect(server.database)) as db:
        events = db.execute('SELECT COUNT(*) FROM customer_events WHERE tenant=?', (account,)).fetchone()[0]
        usage = db.execute('SELECT COUNT(*) FROM v18_usage WHERE tenant=?', (account,)).fetchone()[0] - before
        recorded = db.execute('SELECT COUNT(*) FROM v18_submissions').fetchone()[0] - submissions
    assert (events, usage, recorded) == (1, 1, 0)
    return {'requests': len(outcomes), 'clients': 4, 'events': events, 'usage_rows': usage, 'submission_rows': recorded,
            'rolled_back_initial_write': True}


def main():
    assert __debug__, 'Run with assertions enabled'
    assert [name for _, name in socket.if_nameindex()] == ['lo'], 'Use a disposable loopback-only Linux namespace'
    samples = {}
    for name, routes, create in (
        ('super_admin', ('/', '/tenants', '/queue', '/billing'),
         lambda db: app.Preview(0, db, 'demo admin code', 'demo auditor code')),
        ('customer', ('/', '/contacts', '/campaigns', '/analytics'),
         lambda db: customer.CustomerServer(0, db, ('demo admin code', 'demo auditor code', 'demo second owner'))),
    ):
        with TemporaryDirectory(prefix='esp-preview-measure-') as directory:
            with create(model.initialize(directory)) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    samples[name] = measure(server, routes, 'demo admin code')
                    if name == 'customer':
                        samples['customer_concurrent_retries'] = measure_retries(server, 'demo admin code')
                finally:
                    server.shutdown()
                    thread.join()
    samples['peak_rss_kib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(json.dumps(samples, indent=2))


if __name__ == '__main__':
    main()
