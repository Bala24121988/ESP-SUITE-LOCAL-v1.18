"""Exercise portal resource boundaries with real HTTP and disposable tenants."""

from contextlib import closing
from pathlib import Path
import json
import re
import socket
from tempfile import TemporaryDirectory

import model
import suite
import suite_templates
from verify_customer import Browser
from verify_local_baseline import running_portal
from verify_visual_editor import PNG, image_request


def csrf(browser, route='/contacts'):
    status, page = browser.request(route)
    assert status == 200, (route, status)
    return re.search(r'name="csrf" value="([^"]+)', page)[1]


def snapshot(path):
    with closing(model.admin.connect(path)) as db:
        return '\n'.join(db.iterdump())


def exercise(path, codes, port):
    owner, rival, viewer, guest = [Browser(port) for _ in range(4)]
    owner.login(codes[2])
    rival.login(suite.provision_owner(path, 'workspace-admin', 'papertrail',
                                     {'account': 'isolation-owner', 'name': 'Other owner'}))
    status, page = owner.post('/team', 'create', account='isolation-viewer', name='Read only')
    assert status == 200
    viewer.login(re.search(r'id="member-code">([^<]+)', page)[1])
    recipient = 'private@isolation.example.test'
    marker = 'ISOLATION-PRIVATE-RECORD'
    assert owner.post('/contacts', 'save', recipient=recipient, source=marker, status='granted')[0] == 303
    assert owner.post('/templates', 'save', id='private-template', name=marker,
                      subject=marker, body=marker)[0] == 303
    assert owner.post('/automation', 'create', id='private-workflow', name=marker,
                      template='private-template', sender='sender@northstar.example.test', trigger='welcome')[0] == 303
    image = suite_templates.save_image(path, 'northstar', 'png', PNG, marker)
    suite_templates.change_library(path, 'northstar',
        {'operation': 'save', 'name': marker, 'blocks': json.dumps([{'type': 'text', 'text': marker}])})
    library = suite_templates.library(path, 'northstar')
    owner_csrf, rival_csrf, viewer_csrf = csrf(owner), csrf(rival), csrf(viewer)

    # A caller-supplied tenant never changes the authenticated membership scope.
    reads = ('/contacts', '/templates', '/campaigns', '/automation', '/team', '/messages',
             '/analytics', '/analytics/export', '/channels', '/sending')
    for route in reads:
        for suffix in ('', '?tenant=northstar'):
            status, body = rival.request(route + suffix)
            assert status == 200 and marker not in body and recipient not in body, route
        assert guest.request(route)[0] == 303, route
    assert rival.request('/templates/edit?template=private-template')[0] == 404
    assert image_request(owner, ident=image['id']) == (200, PNG)
    assert image_request(rival, ident=image['id'])[0] == 404
    assert image_request(guest, ident=image['id'])[0] == 404
    assert json.loads(rival.request('/templates/images')[1])['images'] == []

    before = snapshot(path)
    # Forge foreign identifiers at mutation boundaries, including stored editor resources.
    denied = (
        ('/automation', {'operation': 'pause', 'id': 'private-workflow'}),
        ('/team', {'operation': 'suspend', 'account': 'isolation-viewer'}),
        ('/campaigns', {'operation': 'draft', 'id': 'stolen', 'name': 'Stolen',
                        'template': 'private-template', 'sender': 'sender@papertrail.example.test',
                        'recipient': recipient}),
        ('/templates/library', {'operation': 'remove', 'id': library[0]['id']}),
        ('/templates/edit', {'operation': 'save', 'id': 'foreign-image', 'name': 'Foreign', 'subject': 'Foreign',
                            'base_revision': '0', 'blocks': json.dumps([{'type': 'image', 'image': image['id'], 'alt': 'Foreign'}])}),
    )
    for route, fields in denied:
        status, _ = rival.request(route, fields | {'csrf': rival_csrf, 'tenant': 'northstar'})
        assert status == 400, (route, status)
    assert snapshot(path) == before, 'Foreign mutations changed the database'

    mutations = (
        ('/contacts', {'operation': 'save', 'recipient': recipient, 'status': 'withdrawn', 'source': 'forged'}),
        ('/templates', {'operation': 'save', 'id': 'private-template', 'name': 'Changed', 'subject': 'Changed', 'body': 'Changed'}),
        ('/automation', {'operation': 'pause', 'id': 'private-workflow'}),
        ('/team', {'operation': 'suspend', 'account': 'isolation-viewer'}),
        ('/sending', {'operation': 'credential-issue', 'channel': 'api'}),
        ('/campaigns', {'operation': 'cancel', 'id': 'anything'}),
        ('/templates/edit', {'operation': 'save'}),
        ('/templates/library', {'operation': 'remove', 'id': library[0]['id']}),
        ('/templates/ai', {'request': 'a' * 32, 'brief': 'Forbidden', 'tone': 'Friendly'}),
        ('/channels', {'operation': 'consent', 'channel': 'sms', 'phone': '+12025550111',
                       'status': 'granted', 'source': 'forged'}),
    )
    for browser, token in ((viewer, viewer_csrf), (guest, owner_csrf)):
        for route, fields in mutations:
            expected = 303 if browser is guest and route == '/channels' else 403
            assert browser.request(route, fields | {'csrf': token})[0] == expected, route
    assert image_request(viewer, viewer_csrf)[0] == 403
    assert snapshot(path) == before, 'Denied writes changed the database'

    # Revision changes must invalidate already authenticated sessions immediately.
    assert owner.post('/team', 'suspend', account='isolation-viewer')[0] == 303
    assert viewer.request('/contacts')[0] == 303
    model.change_tenant(path, 'papertrail', 'suspend')
    assert rival.request('/contacts', {'csrf': rival_csrf, 'operation': 'save',
        'recipient': 'blocked@isolation.example.test', 'status': 'granted', 'source': 'blocked'})[0] == 403
    print('PASS: foreign tenant reads/IDs/media, forged tenant scope, viewer and guest writes, '
          'team session invalidation and suspended workspace writes')


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory(prefix='esp-authorization-') as temporary:
        path, codes = suite.open_workspace(Path(temporary), demo=True)
        with running_portal(suite.SuiteCustomerHandler, path) as port:
            exercise(path, codes, port)


if __name__ == '__main__':
    main()
