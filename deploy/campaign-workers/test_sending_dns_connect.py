"""Offline provider handoff regression with a disposable signer and DNS fixtures."""
import base64
import hashlib
import html
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import sending_dns

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'esp-suite'))
from customer_views import sending_dns_panel


class ProviderApproval(unittest.TestCase):
    def test_handoff(self):
        name = 'mail.example.test'
        dkim = 'postal._domainkey.' + name
        config = {'key_label': 'key1', 'providers': [{'name': 'Example DNS', 'ns_suffix': 'dns.test',
                  'sync_url': 'https://connect.dns.test/sync'}]}
        record = {'domain': name, 'checked': int(time.time()), 'records': [
            ['Postal ownership', name, 'postal-verification abc', 'Pending'],
            ['DKIM', dkim, 'v=DKIM1; p=abc+/=', 'Missing'],
            ['SPF', name, 'v=spf1 include:spf.mssketch.com ~all', 'Missing']]}
        dns = {('example.test', 'NS'): ['ns1.dns.test.']}
        domains = [{'active': True, 'verified_at': 1, 'domain': name}]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(['openssl', 'genrsa', '-out', str(root / 'signing.pem'), '2048'], check=True,
                           capture_output=True)
            with patch.object(sending_dns, 'CONNECT', root), patch.object(
                    sending_dns, 'lookup', side_effect=lambda n, k: dns.get((n, k), [])):
                link = sending_dns.provider_link(record, config)
                query = urlsplit(link['url']).query
                fields = parse_qs(query)
                self.assertEqual((fields['domain'], fields['host'], fields['SELECTOR']),
                                 (['example.test'], ['mail'], ['postal']))
                self.assertEqual(fields['DKIMVALUE'], ['v=DKIM1; p=abc+/='])
                sig = root / 'signature'
                sig.write_bytes(base64.b64decode(fields['sig'][0]))
                subprocess.run(['openssl', 'dgst', '-sha256', '-prverify', str(root / 'signing.pem'),
                                '-signature', str(sig)], input=query.split('&key=')[0].encode(),
                               check=True, capture_output=True)
                for key, conflict in [((name, 'CNAME'), 'web.test.'), ((name, 'TXT'), '"v=spf1 -all"'),
                                      ((dkim, 'TXT'), '"other key"')]:
                    with patch.dict(dns, {key: [conflict]}):
                        self.assertIsNone(sending_dns.provider_link(record, config))
                with patch.dict(dns, {('example.test', 'NS'): ['other.test.']}):
                    self.assertIsNone(sending_dns.provider_link(record, config))
            record['connect'] = link
            path = root / hashlib.sha256(('owner\0' + name).encode()).hexdigest()
            path.write_text(json.dumps(record))
            def render(tenant='owner', manager=True):
                return sending_dns_panel(tenant, domains, root, can_manage=manager)
            self.assertIn('Add records to host', render())
            self.assertIn('Ready for approval at Example DNS', render())
            self.assertIn('<summary>Hostinger — Unavailable</summary>', render())
            self.assertIn('Hostinger sign-in is unavailable', render())
            self.assertIn('<summary>Example DNS — Available</summary>', render())
            self.assertIn(f'href="{html.escape(link["url"])}" rel="noreferrer">{name}</a>', render())
            self.assertNotIn('type="password"', render())
            self.assertNotIn('Add records to host', render(manager=False))
            self.assertNotIn(link['provider'], render(manager=False))
            self.assertNotIn(link['provider'], render('other'))
            record['checked'] -= 1000
            path.write_text(json.dumps(record))
            self.assertNotIn(link['provider'], render())
            self.assertIn('Waiting for an updated DNS check', render())
            record['checked'] = int(time.time())
            del record['connect']
            path.write_text(json.dumps(record))
            self.assertIn('Automatic DNS setup', render())
            self.assertIn('Provider approval is currently unavailable', render())
            self.assertIn('workspace manager', render(manager=False))
            self.assertIn('Waiting for the first DNS check', render('other'))
            for row in record['records']:
                row[3] = 'OK'
            path.write_text(json.dumps(record))
            self.assertIn('All three records are verified', render())


if __name__ == '__main__':
    unittest.main()
