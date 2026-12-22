"""Exercise device and network approvals on a disposable loopback portal."""
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
from threading import RLock, Thread

import suite
from verify_customer import Browser


def verify():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        path, codes = suite.open_workspace(root)
        pem = root / 'pc.pem'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                        '-subj','/CN=Fixture','-addext','extendedKeyUsage=clientAuth',
                        '-keyout',str(root/'key.pem'),'-out',str(pem)], capture_output=True, check=True)
        fp, _, _ = suite.admin_network.certificate(pem.read_text())
        with suite.SuiteServer(0,path,suite.SuiteAdminHandler,RLock()) as server:
            server.commercial = True
            host = server.public_admin_host = 'admin.example.test'
            server.allowed_hosts.add(host)
            server.gateway_secret = secrets.token_hex(32)
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                owner, auditor = Browser(server.server_port), Browser(server.server_port)
                owner.login(codes[0])
                auditor.login(codes[1])
                route = '/access/network'
                assert route in owner.request('/access')[1]
                download = route + '/enrollment.exe'
                assert auditor.request(download)[0] == 403
                assert Browser(server.server_port).request(download)[0] == 303
                with closing(HTTPConnection('127.0.0.1', server.server_port)) as client:
                    client.request('GET', download, headers={'Cookie': owner.cookie})
                    with client.getresponse() as response:
                        assert response.status == 200
                        assert response.getheader('Content-Disposition') == 'attachment; filename="ESP-PC-Enrollment.exe"'
                        assert response.read() == Path(__file__).with_name('ESP-PC-Enrollment.exe').read_bytes()
                assert auditor.request(route)[0] == 403
                assert owner.request(route, {'operation':'approve','csrf':'invalid'})[0] == 403
                def check(peer='8.8.8.8', pc=fp, secret=server.gateway_secret):
                    with closing(HTTPConnection('127.0.0.1',server.server_port)) as conn:
                        conn.request('GET','/login',headers={'Host':host,'X-ESP-PC':pc,
                            'X-ESP-Gateway':secret,'X-ESP-Peer-IP':peer})
                        return conn.getresponse().status
                assert check() == 403
                assert owner.post(route,'approve',kind='ip',value='127.0.0.1',label='invalid')[0] == 400
                assert owner.post(route,'approve',kind='ip',value='8.8.8.8',label='fixture network')[0] == 303
                assert check() == 403
                assert owner.post(route,'approve',kind='pc',value=pem.read_text(),label='fixture PC')[0] == 303
                assert check() == 200
                assert check(peer='1.1.1.1') == check(pc='') == check(secret='') == 403
                assert owner.post(route,'revoke',kind='ip',value='8.8.8.8')[0] == 303
                assert check() == 403
                assert owner.post(route,'approve',kind='ip',value='8.8.8.8',label='fixture')[0] == 303
                assert owner.post(route,'revoke',kind='pc',value=fp)[0] == 303
                assert check() == 403
            finally:
                server.shutdown()
                thread.join()
    print('PASS admin management, CSRF, public IP and certificate checks, independent revocation')


if __name__ == '__main__':
    verify()
