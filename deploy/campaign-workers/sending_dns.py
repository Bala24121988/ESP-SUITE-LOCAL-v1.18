"""Publish public DNS instructions for domains already proven in the active workspace."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

OUT = Path('/run/esp-sending-dns')
QUERY = """SELECT tenant, domain FROM v18_domains WHERE active=1 AND verified_at IS NOT NULL
           AND length(verification_hash)=64 AND verification_hash NOT GLOB '*[^0-9a-f]*'"""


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
        temporary = OUT / (ident + '.tmp')
        temporary.write_text(json.dumps(record))
        temporary.replace(OUT / ident)
        seen.add(domain)
    if seen != owners.keys():
        raise RuntimeError('Missing Postal DNS results')


if __name__ == '__main__':
    refresh()
