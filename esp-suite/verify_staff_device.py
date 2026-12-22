"""Exercise the admin browser-device lifecycle with a disposable platform credential."""
import base64
from contextlib import closing
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import suite
import staff_device as device
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fido2.cose import ES256
from fido2.webauthn import AttestedCredentialData, AuthenticatorData, AttestationObject
from fido2.utils import websafe_encode


class BrowserDevice(unittest.TestCase):
    def test_approval_and_revocation(self):
        with TemporaryDirectory() as temp:
            path,_ = suite.open_workspace(Path(temp))
            with closing(suite.model.admin.connect(path)) as db, db:
                host, peer = 'admin.example.test','8.8.8.8'
                invitation = device.manage(db,'workspace-admin',dict(operation='browser-invite',staff='workspace-auditor',label='Office laptop'))
                options,state = device.begin(db,host,peer,invitation)
                self.assertEqual(options['publicKey']['authenticatorSelection']['authenticatorAttachment'],'platform')
                key = ec.generate_private_key(ec.SECP256R1())
                credential = AttestedCredentialData.create(bytes(16),b'test-credential',ES256.from_cryptography_key(key.public_key()))
                rp = hashlib.sha256(host.encode()).digest()
                def client(kind,state):
                    return json.dumps(dict(type=kind,challenge=state['challenge'],origin='https://'+host)).encode()
                def reply(typ,state,auth,register):
                    raw=client(typ,state)
                    response={'clientDataJSON':websafe_encode(raw)}
                    if register:
                        response['attestationObject']=websafe_encode(AttestationObject.create('none',auth,{}))
                    else:
                        response.update(authenticatorData=websafe_encode(auth),userHandle=options['publicKey']['user']['id'],
                                        signature=websafe_encode(key.sign(bytes(auth)+hashlib.sha256(raw).digest(),ec.ECDSA(hashes.SHA256()))))
                    cid=websafe_encode(credential.credential_id)
                    return dict(id=cid,rawId=cid,type='public-key',authenticatorAttachment='platform',response=response)
                for flags in (0x4d,0x41):
                    auth=AuthenticatorData.create(rp,flags,0,credential)
                    with self.assertRaises(ValueError):
                        device.finish(db,host,peer,invitation,state,reply('webauthn.create',state,auth,True))
                auth=AuthenticatorData.create(rp,0x45,0,credential)
                self.assertIsNone(device.finish(db,host,peer,invitation,state,reply('webauthn.create',state,auth,True)))
                with self.assertRaises(ValueError):device.begin(db,host,peer,invitation)
                row=db.execute('SELECT * FROM admin_browser_devices').fetchone()
                approve=dict(operation='browser-approve',device=row['id'])
                with self.assertRaises(ValueError):device.manage(db,'workspace-admin',approve)
                suite.admin_network.change(db,'workspace-admin',dict(kind='ip',operation='approve',value=peer,label='Office'))
                _,state=device.begin(db,host,peer,'')
                assertion=reply('webauthn.get',state,AuthenticatorData.create(rp,5,1),False)
                with self.assertRaises(ValueError):device.finish(db,host,peer,'',state,assertion)
                device.manage(db,'workspace-admin',approve)
                grant=device.finish(db,host,peer,'',state,assertion)
                self.assertEqual(device.grant_account(db,grant,peer),'workspace-auditor')
                self.assertIsNone(device.grant_account(db,grant,'1.1.1.1'))
                device.manage(db,'workspace-admin',dict(operation='browser-revoke',device=row['id']))
                self.assertIsNone(device.grant_account(db,grant,peer))

if __name__=='__main__':
    unittest.main()
