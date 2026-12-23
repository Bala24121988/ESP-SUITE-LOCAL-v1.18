"""Publish public DNS instructions for domains already proven in the active workspace."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote, urlencode, urlsplit

OUT = Path('/run/esp-sending-dns')
CONNECT = Path('/etc/esp-campaign-workers/domain-connect')
QUERY = """SELECT tenant, domain FROM v18_domains WHERE active=1 AND verified_at IS NOT NULL
           AND length(verification_hash)=64 AND verification_hash NOT GLOB '*[^0-9a-f]*'"""


def lookup(name, kind):
    result = subprocess.check_output(
        ['dig', '+time=2', '+tries=1', '+noall', '+comments', '+answer', '-t', kind, '-q', name + '.'],
        text=True, timeout=5)
    if not re.search(r'status: (NOERROR|NXDOMAIN),', result):
        raise ValueError('DNS lookup unavailable')
    values = []
    for line in result.splitlines():
        fields = line.split(None, 4)
        if (len(fields) == 5 and fields[0].lower() == name + '.'
                and fields[2:4] == ['IN', kind]):
            values.append(fields[4])
    return values


def provider_link(record, config):
    name = record['domain']
    if not re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)+', name):
        return
    zone = name
    while '.' in zone:
        servers = lookup(zone, 'NS')
        if servers:
            break
        zone = zone.split('.', 1)[1]
    else:
        return
    for provider in config['providers']:
        suffix = '.' + provider['ns_suffix'].lower().strip('.')
        if all(server.lower().rstrip('.').endswith(suffix) for server in servers):
            break
    else:
        return
    base = provider['sync_url'].rstrip('/')
    parsed = urlsplit(base)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.query or parsed.fragment:
        raise ValueError('Invalid provider consent URL')
    rows = {purpose: (host, value, status) for purpose, host, value, status in record['records']}
    owner, proof, _ = rows['Postal ownership']
    dkim, public_key, _ = rows['DKIM']
    spf, policy, _ = rows['SPF']
    if (owner != name or spf != name or not dkim.endswith('._domainkey.' + name)
            or policy != 'v=spf1 include:spf.mssketch.com ~all'
            or lookup(name, 'CNAME') or lookup(dkim, 'CNAME')):
        return
    if any(value.strip('"').replace('" "', '') != public_key for value in lookup(dkim, 'TXT')):
        return
    # The provider's SPF merge may change its final qualifier. Preserve stricter policies.
    policies = [value.strip('"').replace('" "', '').lower() for value in lookup(name, 'TXT')]
    policies = [value for value in policies if value.split()[:1] == ['v=spf1']]
    if policies and (len(policies) != 1 or policies[0].split()[-1] != '~all'):
        return
    params = {'domain': zone,
              'PROOF': proof, 'SELECTOR': dkim.removesuffix('._domainkey.' + name), 'DKIMVALUE': public_key,
              'redirect_uri': 'https://workspace.mssketch.com/sending'}
    if name != zone:
        params['host'] = name.removesuffix('.' + zone)
    query = urlencode(params, quote_via=quote)
    signature = subprocess.check_output(['openssl', 'dgst', '-sha256', '-sign', str(CONNECT / 'signing.pem')],
                                        input=query.encode('ascii'), timeout=5)
    authentication = urlencode({'key': config['key_label'], 'sig': base64.b64encode(signature)})
    path = '/v2/domainTemplates/providers/mssketch.com/services/esp-sending/apply?'
    return {'provider': provider['name'], 'url': base + path + query + '&' + authentication}


def refresh():
    state = subprocess.check_output(['systemctl', 'show', 'esp-commercial-workspace.service',
                                     '-p', 'StateDirectory', '--value'], text=True).strip()
    if not re.fullmatch(r'esp-commercial-workspace-eng\d+', state):
        raise ValueError('Unexpected workspace state directory')
    # Open customer-owned SQLite files with the workspace account's privileges.
    reader = ('import json,sqlite3,sys; db=sqlite3.connect(sys.argv[1],uri=True); '
              'print(json.dumps(db.execute(sys.argv[2]).fetchall()))')
    rows = json.loads(subprocess.check_output(['runuser', '-u', 'esp-workspace', '--',
                      '/usr/bin/python3', '-I', '-c', reader,
                      f'file:/var/lib/{state}/esp-suite.sqlite?mode=ro', QUERY], text=True))
    owners = {domain: tenant for tenant, domain in rows}
    if not owners:
        return
    script = Path(__file__).with_suffix('.rb').read_text()
    result = subprocess.run(['docker', 'exec', '-i', '-e', 'ESP_POSTAL_SERVER=' +
                             os.environ['ESP_POSTAL_SERVER'], 'postal-web-1', 'bin/rails',
                             'runner', script], input=json.dumps(list(owners)), text=True,
                            stdout=subprocess.PIPE, check=True)
    seen = set()
    for line in result.stdout.splitlines():
        if not line.startswith('{"domain":'):
            continue
        record = json.loads(line)
        domain = record['domain']
        ident = hashlib.sha256((owners[domain] + '\0' + domain).encode()).hexdigest()
        try:
            settings = CONNECT / 'providers.json'
            if settings.is_file():
                record['connect'] = provider_link(record, json.loads(settings.read_text()))
        except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            print('Domain Connect unavailable: ' + type(exc).__name__, file=sys.stderr)
        temporary = OUT / (ident + '.tmp')
        temporary.write_text(json.dumps(record))
        temporary.replace(OUT / ident)
        seen.add(domain)
    if seen != owners.keys():
        raise RuntimeError('Missing Postal DNS results')


if __name__ == '__main__':
    refresh()
