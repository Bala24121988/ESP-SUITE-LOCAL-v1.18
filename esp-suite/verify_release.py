"""Verify the packaged ESP suite in a disposable loopback-only namespace."""

from hashlib import sha256
from pathlib import Path
import shutil
import socket
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
CHECKS = (
    ('verify_suite.py',),
    ('verify_suite.py', '--without-unix-server'),
    ('verify_authorization.py',),
    ('verify_admin_network.py',),
    ('verify_staff_device.py',),
    ('verify_resilience.py',),
    ('verify_scheduling.py',),
    ('verify_suite_tls.py',),
    ('verify_suite_unsubscribe.py',),
    ('verify_campaign_reviews.py',),
    ('verify_signup_forms.py',),
    ('verify_template_rendering.py',),
    ('verify_visual_editor.py',),
    ('verify_creator_suite.py',),
    ('verify_delivery_lab.py',),
    ('verify_onboarding_reports.py',),
    ('verify_pilot.py',),
    ('verify_pilot_password.py',),
    ('verify_open_signup.py',),
    ('verify_commercial.py',),
    ('verify_commercial_portals.py',),
    ('verify_client_billing.py',),
    ('verify_remediation.py',),
    ('verify_preview_security.py',),
    ('verify.py',),
    ('verify_customer.py',),
)


def main():
    if not __debug__ or [name for _, name in socket.if_nameindex()] != ['lo']:
        raise SystemExit('Run with assertions enabled in a disposable loopback-only Linux namespace.')
    if not shutil.which('openssl'):
        raise SystemExit('OpenSSL is required for the HTTPS and signed feedback checks.')
    manifest = ROOT / 'SOURCE_SHA256SUMS'
    entries = manifest.read_text().splitlines()
    for entry in entries:
        expected, relative = entry.split(maxsplit=1)
        source = ROOT / relative
        if sha256(source.read_bytes()).hexdigest() != expected:
            raise SystemExit(f'Source checksum mismatch: {relative}')
    print(f'PASS: {len(entries)} reviewed source and asset checksums', flush=True)
    for command in CHECKS:
        subprocess.run((sys.executable, '-B', *command), cwd=ROOT, timeout=30, check=True)
    print('PASS: integrated suite packaged acceptance checks')


if __name__ == '__main__':
    main()
