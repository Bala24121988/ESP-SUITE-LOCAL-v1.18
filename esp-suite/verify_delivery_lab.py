"""Exercise the suite's demo queue through the accepted Postal correlation code."""

from contextlib import ExitStack, closing
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import RLock, Thread
from unittest.mock import patch

import model
import suite
import suite_delivery_lab
from postal_delivery import ingest as record_delivery
from verify_customer import Browser
from verify_suite import api, api_status


def exercise(path, lab, management, portal, codes):
    operator = Browser(management.server_port)
    operator.login(codes[0])
    auditor = Browser(management.server_port)
    auditor.login(codes[1])
    owner = Browser(portal.server_port)
    owner.login(codes[2])
    sender = 'demo@northstar.example.test'
    key = model.manage_credential(path, 'northstar', 'credential-issue', channel='api')
    model.manage_credential(path, 'northstar', 'credential-activate', credential=key['credential_id'])

    def submit(case):
        address = case + '@lab.example.test'
        assert owner.post('/contacts', 'save', recipient=address, source='Lab test consent', status='granted')[0] == 303
        payload = {'request_id': case, 'sender': sender, 'recipient': address,
                   'subject': 'Delivery lab', 'body': 'Synthetic receipt and feedback test.'}
        status, result = api(portal.server_port, key['secret'], payload)
        assert status == 202
        return result['id'], address

    def outcome(ident, state):
        assert api_status(portal.server_port, key['secret'], ident) == (200, {
            'id': ident, 'state': state, 'simulation': True,
        })

    delivered, _ = submit('delivered')
    assert 'Simulate delivery' in operator.request('/queue')[1]
    assert 'Simulate delivery' not in auditor.request('/queue')[1]
    assert auditor.post('/queue', 'rehearse-delivery', submission=delivered)[0] == 403
    assert operator.post('/queue', 'rehearse-delivery', submission=delivered)[0] == 200
    outcome(delivered, 'delivered')
    status, replay = api(portal.server_port, key['secret'], {
        'request_id': 'delivered', 'sender': sender, 'recipient': 'delivered@lab.example.test',
        'subject': 'Delivery lab', 'body': 'Synthetic receipt and feedback test.',
    })
    assert status == 200 and replay == {'id': delivered, 'state': 'delivered', 'simulation': True}
    assert 'Simulation · Delivered' in owner.request('/messages')[1]
    assert 'Simulation · Delivered' in operator.request('/queue')[1]
    assert lab.rehearse(path, delivered, 'delivery', 'workspace-admin') == 'duplicate'
    assert operator.post('/queue', 'rehearse-bounce', submission=delivered)[0] == 400

    bounced, recipient = submit('permanent-failure')
    assert operator.post('/queue', 'rehearse-bounce', submission=bounced)[0] == 200
    outcome(bounced, 'failed')
    assert 'Simulation · Failed' in owner.request('/messages')[1]
    assert recipient in operator.request('/abuse')[1]
    assert lab.rehearse(path, bounced, 'bounce', 'workspace-admin') == 'duplicate'
    assert owner.post('/contacts', 'save', recipient=recipient, source='Attempted consent', status='granted')[0] == 400

    signature_job, address = submit('signed-event')
    with patch.object(lab, 'sign', side_effect=ValueError('Simulated signature service outage')):
        assert operator.post('/queue', 'rehearse-delivery', submission=signature_job)[0] == 400
    outcome(signature_job, 'accepted')
    assert 'Retry simulated feedback' in operator.request('/queue')[1]
    with closing(model.admin.connect(path)) as db:
        row = suite_delivery_lab.job_for(db, signature_job)
        envelope = {'id': int(row['postal_id']), 'token': row['postal_token'], 'direction': 'outgoing',
                    'from': sender, 'to': address}
        raw, signature = lab.sign({'event': 'MessageSent', 'payload': {'status': 'Sent', 'message': envelope}})
        assert row['postal_token'] not in owner.request('/messages')[1]
        try:
            record_delivery(db, raw + b' ', signature, suite_delivery_lab.KEY_ID,
                            suite_delivery_lab.KEY_ID, lab.public_key)
            raise AssertionError('A changed payload was accepted.')
        except PermissionError:
            pass
    assert operator.post('/queue', 'rehearse-delivery', submission=signature_job)[0] == 200
    outcome(signature_job, 'delivered')

    ambiguous, _ = submit('ambiguous')
    with patch.object(suite_delivery_lab, 'fake_raw_transport', return_value={'status': 'unconfirmed'}) as transport:
        assert operator.post('/queue', 'rehearse-delivery', submission=ambiguous)[0] == 200
        outcome(ambiguous, 'unknown')
        assert operator.post('/queue', 'rehearse-delivery', submission=ambiguous)[0] == 400
        assert transport.call_count == 1

    held, address = submit('late-suppression')
    model.suppress_recipient(path, 'northstar', address)
    assert operator.post('/queue', 'rehearse-delivery', submission=held)[0] == 400
    assert api_status(portal.server_port, key['secret'], held) == (200, {'id': held, 'state': 'held'})
    with closing(model.admin.connect(path)) as db:
        for ident in (delivered, bounced, ambiguous, signature_job):
            assert db.execute('SELECT attempts FROM v18_dispatch WHERE submission=?', (ident,)).fetchone()[0] == 1
        assert db.execute('SELECT attempts FROM v18_dispatch WHERE submission=?', (held,)).fetchone()[0] == 0
        assert db.execute('SELECT COUNT(*) FROM v18_complaints WHERE recipient=?', (recipient,)).fetchone()[0] == 1


def main():
    assert __debug__ and [name for _, name in socket.if_nameindex()] == ['lo']
    with TemporaryDirectory(prefix='esp-delivery-lab-test-') as directory:
        workspace = Path(directory)
        with suite.workspace_lock(workspace), ExitStack() as stack:
            path, codes = suite.open_workspace(workspace, demo=True)
            lab = suite_delivery_lab.open_lab(workspace)
            lock = RLock()
            management = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteAdminHandler, lock, delivery_lab=lab))
            portal = stack.enter_context(suite.SuiteServer(0, path, suite.SuiteCustomerHandler, lock))
            for server in (management, portal):
                worker = Thread(target=server.serve_forever)
                worker.start()
                stack.callback(worker.join)
                stack.callback(server.shutdown)
            exercise(path, lab, management, portal, codes)
    print('PASS: suite Postal-shaped receipts, signed delivery and failure, late policy, scoped feedback and safe replay')


if __name__ == '__main__':
    main()
