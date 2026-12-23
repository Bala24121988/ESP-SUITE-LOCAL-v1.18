"""Verify tenant-scoped customer journeys over real loopback HTTP."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
import re
import socket
import socketserver
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from urllib.parse import urlencode

if '--without-unix-server' in sys.argv and hasattr(socketserver, 'UnixStreamServer'):
    del socketserver.UnixStreamServer

import customer
import model


class Browser:
    def __init__(self, port):
        self.port = port
        self.host = f'127.0.0.1:{port}'
        self.cookie = ''

    def request(self, path, fields=None):
        headers = {'Host': self.host, 'Cookie': self.cookie}
        if fields is not None:
            headers.update({'Content-Type': 'application/x-www-form-urlencoded', 'Origin': 'http://' + self.host})
        with closing(HTTPConnection('127.0.0.1', self.port, timeout=5)) as conn:
            conn.request('GET' if fields is None else 'POST', path, urlencode(fields) if fields is not None else None, headers)
            with conn.getresponse() as response:
                if header := response.getheader('Set-Cookie'):
                    self.cookie = header.split(';', 1)[0]
                return response.status, response.read().decode()

    def post(self, path, operation, **fields):
        status, page = self.request(path)
        assert status == 200, page
        csrf = re.search(r'name="csrf" value="([^"]+)', page)[1]
        return self.request(path, {'csrf': csrf, 'operation': operation, **fields})

    def login(self, code):
        status, _ = self.request('/login', {'code': code})
        assert status == 303


def exercise(server, codes):
    north, viewer, paper = [Browser(server.server_port) for _ in range(3)]
    assert north.request('/contacts')[0] == 303
    assert north.request('/favicon.ico')[0] == 204
    assert north.request('/static/admin.css')[0] == 200
    for browser, code in zip((north, viewer, paper), codes):
        browser.login(code)
    assert 'reader@news.example.test' in north.request('/contacts')[1]
    assert 'private@studio.example.test' in paper.request('/contacts')[1]
    assert 'private@studio.example.test' not in north.request('/contacts')[1]
    assert 'reader@news.example.test' not in paper.request('/contacts')[1]
    assert '<td>Starter</td>' in north.request('/billing')[1]
    assert '<td>Starter</td>' not in paper.request('/billing')[1]
    for browser in (north, viewer, paper):
        for path in ('/', '/team', '/sending', '/templates', '/campaigns', '/automation', '/analytics', '/billing', '/developers', '/account'):
            status, page = browser.request(path)
            assert status == 200 and 'MS Sketch Workspace' in page
        for path in ('/tenants', '/access', '/audit', '/queue'):
            assert browser.request(path)[0] == 404

    template = {'id': 'weekly-note', 'name': 'Weekly Note', 'subject': 'First subject',
                'body': 'Plain text <strong>demo</strong>.'}
    assert viewer.post('/templates', 'save', **template)[0] == 403
    assert north.post('/templates', 'save', **template)[0] == 303
    assert '&lt;strong&gt;demo&lt;/strong&gt;' in north.request('/templates')[1]
    assert 'weekly-note' not in paper.request('/templates')[1]

    recipient = 'customer@newsletter.example.test'
    sender = 'welcome@northstar.example.test'
    contact = {'recipient': recipient, 'source': 'Demo opt-in form', 'status': 'granted'}
    assert north.post('/contacts', 'save', **(contact | {'recipient': 'outside@example.com'}))[0] == 400
    assert north.post('/contacts', 'save', **contact)[0] == 303

    status, page = north.post('/sending', 'domain-challenge', domain='hello.northstar.example.test')
    assert status == 200
    proof = re.search(r'esp-verification=[a-zA-Z0-9_-]+', page)[0]
    assert north.post('/sending', 'domain-verify', domain='hello.northstar.example.test', proof=proof)[0] == 303
    assert 'hello.northstar.example.test' not in paper.request('/sending')[1]
    extra = 'hello.northstar.example.test'
    assert 'Confirm: Delete domain' in north.request('/sending')[1]
    assert 'Delete domain' not in viewer.request('/sending')[1]
    assert viewer.post('/sending', 'domain-delete', domain=extra)[0] == 403
    assert paper.post('/sending', 'domain-delete', domain=extra)[0] == 400
    assert north.post('/sending', 'domain-delete', domain=extra)[0] == 303
    assert extra not in north.request('/sending')[1]
    assert north.post('/sending', 'domain-delete', domain='northstar.example.test')[0] == 400

    def key(browser):
        status, page = browser.post('/sending', 'credential-issue', channel='api')
        assert status == 200 and 'Key shown once' in page
        secret = re.search(r'Key shown once</strong><code>([^<]+)', page)[1]
        assert secret not in browser.request('/sending')[1]
        credential = re.search(r'name="credential" value="([^"]+)', page)[1]
        assert browser.post('/sending', 'credential-activate', credential=credential)[0] == 303
        return secret, credential

    north_key, key_id = key(north)
    paper_key, _ = key(paper)
    assert paper.post('/sending', 'credential-revoke', credential=key_id)[0] == 400

    draft = {'id': 'first-campaign', 'name': 'First Campaign', 'sender': sender,
             'template': template['id'], 'recipient': recipient}
    assert paper.post('/campaigns', 'draft', **draft)[0] == 400
    assert north.post('/campaigns', 'draft', **draft)[0] == 303
    assert north.post('/templates', 'save', **(template | {'subject': 'Second subject'}))[0] == 303
    page = north.request('/campaigns')[1]
    assert 'First subject' in page and 'Second subject' not in page
    assert 'first-campaign' not in paper.request('/campaigns')[1]
    assert north.post('/campaigns', 'simulate', id=draft['id'], key=paper_key)[0] == 400

    assert north.post('/contacts', 'save', **(contact | {'status': 'withdrawn'}))[0] == 303
    assert north.post('/campaigns', 'simulate', id=draft['id'], key=north_key)[0] == 400
    assert north.post('/contacts', 'save', **contact)[0] == 303
    with closing(model.admin.connect(server.database)) as db:
        before = db.execute("SELECT COUNT(*) FROM v18_usage WHERE tenant='northstar'").fetchone()[0]
        spool = db.execute('SELECT COUNT(*) FROM v18_submissions').fetchone()[0]
    for _ in range(2):
        assert north.post('/campaigns', 'simulate', id=draft['id'], key=north_key)[0] == 303
    with closing(model.admin.connect(server.database)) as db:
        assert db.execute("SELECT COUNT(*) FROM v18_usage WHERE tenant='northstar'").fetchone()[0] == before + 1
        assert db.execute('SELECT COUNT(*) FROM v18_submissions').fetchone()[0] == spool
    assert 'Simulated' in north.request('/campaigns')[1]
    assert north.post('/campaigns', 'draft', **(draft | {'id': 'late-suppression'}))[0] == 303
    model.suppress_recipient(server.database, 'northstar', recipient)
    assert north.post('/campaigns', 'simulate', id='late-suppression', key=north_key)[0] == 400
    assert north.post('/contacts', 'save', **contact)[0] == 400
    assert north.post('/campaigns', 'cancel', id='late-suppression')[0] == 303
    assert north.post('/campaigns', 'simulate', id='late-suppression', key=north_key)[0] == 400

    workflow = {'id': 'welcome-flow', 'name': 'Welcome workflow', 'trigger': 'welcome',
                'template': template['id'], 'sender': sender}
    assert north.post('/automation', 'create', **workflow)[0] == 303
    assert 'Welcome workflow' not in paper.request('/automation')[1]
    assert north.post('/contacts', 'save', **(contact | {'recipient': 'new@newsletter.example.test'}))[0] == 303
    event = {'event': 'welcome-event', 'workflow': workflow['id'], 'recipient': 'new@newsletter.example.test'}
    assert paper.post('/automation', 'simulate', key=paper_key, **event)[0] == 400
    assert north.post('/automation', 'simulate', key=paper_key, **event)[0] == 400
    assert north.post('/automation', 'simulate', key=north_key, **event)[0] == 303
    assert north.post('/automation', 'simulate', key=north_key, **(event | {'recipient': recipient}))[0] == 400
    assert north.post('/automation', 'pause', id=workflow['id'])[0] == 303
    assert north.post('/automation', 'simulate', key=north_key, **event)[0] == 303
    assert north.post('/automation', 'simulate', key=north_key, **(event | {'event': 'welcome-event-2'}))[0] == 400
    event.pop('workflow')
    event |= {'event': 'transactional-event', 'template': template['id'], 'sender': sender}
    assert north.post('/automation', 'simulate', key=north_key, **event)[0] == 303
    assert north.post('/automation', 'simulate', key=north_key, **event)[0] == 303
    assert event['recipient'] in north.request('/automation')[1]
    assert event['recipient'] not in paper.request('/automation')[1]
    with closing(model.admin.connect(server.database)) as db:
        assert db.execute("SELECT COUNT(*) FROM customer_events WHERE tenant='northstar'").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM v18_usage WHERE tenant='northstar'").fetchone()[0] == before + 3
        assert db.execute('SELECT COUNT(*) FROM v18_submissions').fetchone()[0] == spool

    csv = 'email,status,source\nalpha@list.example.test,granted,Demo form\nzeta@list.example.test,granted,Demo form'
    assert north.post('/contacts', 'import', list='december-list', name='December list',
                      csv=csv + '\nbad@outside.com,granted,Bad row')[0] == 400
    assert 'alpha@list.example.test' not in north.request('/contacts')[1]
    assert north.post('/contacts', 'import', list='december-list', name='December list', csv=csv)[0] == 303
    assert 'December list' not in paper.request('/contacts')[1]
    group = draft | {'recipient': '', 'list': 'december-list', 'id': 'list-campaign'}
    assert paper.post('/campaigns', 'draft', **group)[0] == 400
    assert north.post('/campaigns', 'draft', **group)[0] == 303
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
    fields = {'id': group['id'], 'scheduled_at': future}
    assert north.post('/campaigns', 'schedule', **fields)[0] == 303
    assert north.post('/campaigns', 'simulate', id=group['id'], key=north_key)[0] == 400
    assert north.post('/campaigns', 'pause', id=group['id'])[0] == 303
    assert north.post('/campaigns', 'simulate', id=group['id'], key=north_key)[0] == 400
    assert north.post('/campaigns', 'schedule', **fields)[0] == 303
    with closing(model.admin.connect(server.database)) as db, db:
        db.execute("UPDATE customer_campaigns SET scheduled_at=? WHERE tenant='northstar' AND id=?",
                   (int(time.time()) - 1, group['id']))
    withdrawn = contact | {'recipient': 'zeta@list.example.test', 'status': 'withdrawn'}
    assert north.post('/contacts', 'save', **withdrawn)[0] == 303
    assert north.post('/campaigns', 'simulate', id=group['id'], key=north_key)[0] == 400
    with closing(model.admin.connect(server.database)) as db:
        assert db.execute("SELECT COUNT(*) FROM v18_usage WHERE tenant='northstar'").fetchone()[0] == before + 3
    assert north.post('/contacts', 'save', **(withdrawn | {'status': 'granted'}))[0] == 303
    assert north.post('/campaigns', 'simulate', id=group['id'], key=north_key)[0] == 303
    assert 'December list · 2 contacts' in north.request('/campaigns')[1]
    assert 'Transactional' in north.request('/analytics')[1] and 'Transactional' not in paper.request('/analytics')[1]
    with closing(model.admin.connect(server.database)) as db:
        assert db.execute("SELECT COUNT(*) FROM v18_usage WHERE tenant='northstar'").fetchone()[0] == before + 5
        assert db.execute('SELECT COUNT(*) FROM v18_submissions').fetchone()[0] == spool

    status, page = north.post('/team', 'create', account='test-viewer', name='Synthetic test viewer')
    assert status == 200
    code = re.search(r'id="member-code">([^<]+)', page)[1]
    assert code not in north.request('/team')[1]
    invited = Browser(server.server_port)
    invited.login(code)
    assert 'Northstar Labs' in invited.request('/contacts')[1]
    assert 'test-viewer' not in paper.request('/team')[1]
    assert paper.post('/team', 'suspend', account='test-viewer')[0] == 400
    assert north.post('/team', 'suspend', account='test-viewer')[0] == 303
    assert invited.request('/')[0] == 303


if __name__ == '__main__':
    assert __debug__, 'Run with assertions enabled'
    assert [name for _, name in socket.if_nameindex()] == ['lo'], 'Use a disposable loopback-only Linux namespace'
    codes = ('northstar preview owner', 'northstar preview viewer', 'papertrail preview owner')
    with TemporaryDirectory(prefix='esp-customer-verify-') as workspace:
        with customer.CustomerServer(0, model.initialize(workspace), codes) as preview:
            thread = Thread(target=preview.serve_forever, daemon=True)
            thread.start()
            try:
                exercise(preview, codes)
            finally:
                preview.shutdown()
                thread.join()
    print('PASS: isolated customer roles, tenant separation, team, consent, templates, domain and key lifecycle, campaign simulation, late suppression, CSV list import, scheduled audience, transactional and workflow idempotence, analytics, usage, and billing')
