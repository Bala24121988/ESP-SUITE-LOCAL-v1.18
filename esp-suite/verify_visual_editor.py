"""Verify visual template revision and delivery boundaries."""

from base64 import b64decode
from contextlib import closing
from email import policy
from email.parser import BytesParser
from http.client import HTTPConnection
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


TENANT = 'northstar'
RECIPIENT = 'reader@design.example.test'
ROUTE = '/templates/edit'
PNG = b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j3ioAAAAASUVORK5CYII=')


def image_request(browser, csrf=None, *, ident=None, payload=PNG):
    headers = {'Cookie': browser.cookie}
    path = '/templates/images'
    method = 'GET' if ident else 'POST'
    if ident:
        path += '/' + ident
    else:
        headers.update({'X-ESP-CSRF': csrf, 'Origin': 'http://' + browser.host, 'Content-Type': 'image/png'})
    with closing(HTTPConnection('127.0.0.1', browser.port, timeout=5)) as connection:
        connection.request(method, path, None if ident else payload, headers)
        with connection.getresponse() as response:
            return response.status, response.read()


def exercise(path, portal, codes):
    owner = Browser(portal.server_port)
    owner.login(codes[2])
    unauthenticated = Browser(portal.server_port)
    assert unauthenticated.request(ROUTE)[0] == 303
    status, markup = owner.post('/team', 'create', account='design-viewer', name='Design Viewer')
    assert status == 200
    viewer = Browser(portal.server_port)
    viewer.login(re.search(r'id="member-code">([^<]+)', markup)[1])
    assert viewer.request(ROUTE)[0] == 403
    with closing(HTTPConnection('127.0.0.1', portal.server_port, timeout=5)) as conn:
        conn.request('GET', ROUTE, headers={'Cookie': owner.cookie})
        with conn.getresponse() as response:
            csp = response.getheader('Content-Security-Policy')
            assert response.status == 200 and "script-src 'self'" in csp and "connect-src 'self'" in csp
            page = response.read().decode()
            assert 'editor-workspace navigation-compact' in page
            assert page.index('id="editor-palette"') < page.index('id="editor-design"') < page.index('id="editor-live-preview"')
            assert page.count('data-add=') == 25
            assert page.count('role="tab"') == 3 and 'name="blocks" value="[]"' in page
        conn.request('GET', '/campaigns', headers={'Cookie': owner.cookie})
        with conn.getresponse() as response:
            assert response.status == 200 and 'script-src' not in response.getheader('Content-Security-Policy')
            response.read()

    assert owner.post('/brand','save',name='Fixture Brand',theme='forest',font='georgia',logo='')[0]==303
    assert 'Fixture Brand' in owner.request(ROUTE+'?start=brand')[1]
    assert viewer.request('/brand')[0]==403
    for kind,weights in suite.suite_templates.COLUMN_LAYOUTS.items():
        block={'type':kind,**{('text' if i==0 else f'text{i+1}'):f'Column {i+1}' for i in range(len(weights))}}
        validated=suite.suite_templates.design_blocks(json.dumps([block]))
        plain,markup=suite.suite_templates.render_layout(validated,str,'forest',font='georgia')
        assert 'Georgia' in markup and all(f'Column {i+1}' in plain for i in range(len(weights)))

    blocks = [{'type': 'heading', 'text': 'Hello {{first_name}}'},
              {'type': 'divider'},
              {'type': 'text', 'text': 'Update for {{email}}.'},
              {'type': 'button', 'text': 'Read <details>', 'url': 'https://recipient.example.test/news'}]
    fields = {'id': 'release-design', 'name': 'Release design', 'subject': 'News for {{first_name}}',
              'blocks': json.dumps(blocks), 'base_revision': '0', 'personalize': 'yes', 'theme': 'forest'}
    altered = blocks[:-1] + [blocks[-1] | {'url': 'https://public.example.com/'}]
    assert owner.post(ROUTE, 'save', **(fields | {'blocks': json.dumps(altered)}))[0] == 400
    assert owner.post(ROUTE, 'save', **(fields | {'theme': 'custom'}))[0] == 400
    assert owner.post(ROUTE, 'save', **fields)[0] == 303
    stale, page = owner.post(ROUTE, 'save', **fields)
    assert stale == 400 and 'changed since the editor opened' in page
    status, page = owner.request(ROUTE + '?template=release-design&revision=1')
    assert status == 200 and 'Revision 1' in page and 'Read &lt;details&gt;' in page
    csrf = re.search(r'name="csrf" value="([^"]+)', page)[1]

    other = Browser(portal.server_port)
    other.login(suite.provision_owner(path, 'workspace-admin', 'papertrail',
                                      {'account': 'papertrail-owner', 'name': 'Other Owner'}))
    assert other.request(ROUTE + '?template=release-design')[0] == 404
    status, result = owner.request('/templates/library', {'csrf': csrf, 'operation': 'save', 'name': 'Release button',
                                                         'blocks': json.dumps([blocks[-1]])})
    assert status == 200 and json.loads(result)['blocks'][0]['name'] == 'Release button'
    library_id = json.loads(result)['blocks'][0]['id']
    assert 'Release button' in owner.request(ROUTE)[1] and 'Release button' not in other.request(ROUTE)[1]
    other_token = re.search(r'name="csrf" value="([^"]+)', other.request(ROUTE)[1])[1]
    assert other.request('/templates/library', {'csrf': other_token, 'operation': 'remove', 'id': library_id})[0] == 400
    assert viewer.request('/templates/library', {'csrf': other_token, 'operation': 'remove', 'id': library_id})[0] == 403
    assert owner.post('/contacts', 'save', recipient=RECIPIENT, status='granted', source='Design verification')[0] == 303
    assert owner.post('/contacts', 'profile-save', recipient=RECIPIENT, first_name='Ada')[0] == 303
    assert owner.post('/campaigns', 'draft', id='design-campaign', name='Design Campaign',
                      sender='demo@northstar.example.test', recipient=RECIPIENT, template='release-design')[0] == 303

    reordered = [blocks[2], blocks[0], blocks[3], blocks[1]]
    assert owner.post(ROUTE, 'save', **(fields | {'base_revision': '1', 'blocks': json.dumps(reordered),
                                               'subject': 'Revised subject'}))[0] == 303
    token = model.manage_credential(path, TENANT, 'credential-issue', channel='api')
    model.manage_credential(path, TENANT, 'credential-activate', credential=token['credential_id'])
    assert owner.post('/campaigns', 'hold', id='design-campaign', key=token['secret'])[0] == 303
    with closing(model.admin.connect(path)) as db:
        raw = db.execute('SELECT message FROM suite_message_data').fetchone()[0]
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        assert msg['Subject'] == 'News for Ada'
        plain, markup = [part.get_content() for part in msg.iter_parts()]
        assert plain.index('Hello Ada') < plain.index('---') < plain.index('Update for') < plain.index('Read <details>')
        assert markup.index('Hello Ada') < markup.index('<hr>') < markup.index('Update for') < markup.index('Read &lt;details&gt;')
        assert 'background:#1c6a53' in markup
        assert db.execute('SELECT COUNT(*) FROM suite_template_layouts').fetchone()[0] == 2
    status, result = owner.request('/templates/library', {'csrf': csrf, 'operation': 'remove', 'id': library_id})
    assert status == 200 and json.loads(result)['blocks'] == []
    assert image_request(owner, 'wrong')[0] == 403
    assert image_request(viewer, csrf)[0] == 403
    assert image_request(owner, csrf, payload=b'<svg/>')[0] == 400
    status, body = image_request(owner, csrf)
    assert status == 201
    image_id = json.loads(body)['id']
    assert image_request(owner, csrf) == (status, body)
    assert image_request(owner, ident=image_id) == (200, PNG)
    assert image_request(other, ident=image_id)[0] == 404
    assert image_request(unauthenticated, ident=image_id)[0] == 404
    assert json.loads(owner.request('/templates/images')[1])['images'] == [{'id': image_id, 'name': ''}]
    assert json.loads(other.request('/templates/images')[1])['images'] == []
    assert viewer.request('/templates/images')[0] == 403

    media = [{'type': 'image', 'image': image_id, 'alt': 'A <sample> for {{first_name}}'},
             {'type': 'image-pair', 'image': image_id, 'alt': 'Left', 'image2': image_id, 'alt2': 'Right'},
             {'type': 'image-text', 'image': image_id, 'alt': 'Article photo', 'text': 'Read this update'},
             {'type': 'columns', 'text': 'First story', 'text2': 'Second story'},
             {'type': 'list', 'text': 'First point\nSecond point'}, {'type': 'quote', 'text': 'A quotation'},
             {'type': 'spacer'}, {'type': 'link', 'text': 'More news', 'url': 'https://news.example.test/more'}]
    image_design = fields | {'id': 'image-design', 'blocks': json.dumps(media)}
    assert other.post(ROUTE, 'save', **image_design)[0] == 400
    assert owner.post(ROUTE, 'save', **image_design)[0] == 303
    assert '/templates/images/' + image_id in owner.request('/templates')[1]
    with closing(model.admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        def queue():
            return suite.suite_messages.queue_workspace_message(db, TENANT, token['secret'], 'campaign:media',
                'demo@northstar.example.test', RECIPIENT, 'image-design', 1, int(time.time()),
                marketing=True, unsubscribe_origin='https://workspace.example.test')

        submission = queue()
        assert queue() == submission
        raw = db.execute('SELECT message FROM suite_message_data WHERE submission=?', (submission,)).fetchone()[0]
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        assert 'A <sample> for Ada' in msg.get_body(('plain',)).get_content()
        markup = msg.get_body(('html',)).get_content()
        optout = str(msg['List-Unsubscribe']).strip('<>') + '/confirm'
        assert f'href="{optout}">Unsubscribe</a>' in markup
        assert optout in msg.get_body(('plain',)).get_content()
        assert 'A &lt;sample&gt; for Ada' in markup and '<li>First point</li>' in markup
        content_id = suite.suite_templates.image_content_id(image_id)
        assert markup.count(f'cid:{content_id}') == 4
        assert 'max-width:260px' in markup and '/templates/images/' not in markup
        images = [part for part in msg.walk() if part.get_content_type() == 'image/png']
        assert len(images) == 1 and images[0].get_content() == PNG
        assert images[0]['Content-ID'] == f'<{content_id}>'
        assert db.execute('SELECT state FROM v18_dispatch WHERE submission=?', (submission,)).fetchone()[0] == 'held'


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory(prefix='esp-visual-editor-') as folder:
        workspace = Path(folder)
        with suite.workspace_lock(workspace):
            path, codes = suite.open_workspace(workspace, demo=True)
            with suite.SuiteServer(0, path, suite.SuiteCustomerHandler, RLock()) as portal:
                worker = Thread(target=portal.serve_forever)
                worker.start()
                try:
                    exercise(path, portal, codes)
                finally:
                    portal.shutdown()
                    worker.join()
    print('PASS: visual editor roles, stale writes, tenant images and blocks, accessible rendering and stable held inline MIME')


if __name__ == '__main__':
    main()
