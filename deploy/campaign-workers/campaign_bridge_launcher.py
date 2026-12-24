"""Launch isolated tenant bridges on the currently active workspace release."""
import fcntl
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

ROOT=Path('/etc/esp-campaign-workers/tenants')
# Each admission may wait up to 150 s for the virus scan; leave room for a few messages per pass.
BRIDGE_MAX_SECONDS=900
EXIT_MEANINGS={1:'one or more messages skipped; see the lines above',2:'transport edge did not answer',
               3:'transport deferred: scanner or broker busy, retried next pass'}


def relay(cmd):
    """Run the jailed bridge and copy its output into this unit's journal, so failures name their cause."""
    proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace')
    for line in proc.stdout:
        print(line.rstrip()[:500],file=sys.stderr,flush=True)
    return proc.wait()


def launch():
    keys=sorted(ROOT.glob('*.key'))
    if not keys:
        return
    pid=subprocess.check_output(['systemctl','show','esp-commercial-workspace.service',
                                 '-p','MainPID','--value'],text=True).strip()
    proc=Path('/proc')/str(int(pid))
    release=(proc/'cwd').resolve(strict=True)
    argv=(proc/'cmdline').read_bytes().decode().split('\0')
    data=Path(argv[argv.index('--data-dir')+1]).resolve(strict=True)
    if not re.fullmatch(r'/opt/esp-workspace/eng\d+',str(release)) or not re.fullmatch(
            r'/var/lib/esp-commercial-workspace-eng\d+',str(data)):
        raise ValueError('Unexpected workspace location')
    failed=False
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from campaign_transport import sync
    for key in keys:
        info=key.lstat()
        if not (stat.S_ISREG(info.st_mode) and info.st_uid==0 and info.st_mode & 0o077==0
                and re.fullmatch(r'[a-z0-9][a-z0-9_-]{2,63}',key.stem)):
            raise ValueError('Invalid tenant credential file')
        try:
            sync(data,key.stem,key)
        except (OSError,ValueError,subprocess.SubprocessError) as error:
            # Name the failing step; the error text never includes the credential itself.
            print(f'{key.stem}: transport policy sync failed: {type(error).__name__}: {error}',file=sys.stderr,flush=True)
            failed=True
            continue
        cmd=['systemd-run','--wait','--pipe','--collect','--quiet',
             '-p','User=esp-workspace','-p','RootDirectory=/usr/local/lib/esp-v18-e5/jail',
             '-p',f'BindReadOnlyPaths=/usr {release}:/release /var/lib/private/esp-commercial-stage:/transport',
             '-p',f'BindPaths={data}:/workspace','-p','ProtectSystem=strict','-p','ReadWritePaths=/workspace',
             '-p','NoNewPrivileges=yes','-p','CapabilityBoundingSet=CAP_DAC_READ_SEARCH',
             '-p','AmbientCapabilities=CAP_DAC_READ_SEARCH','-p','PrivateDevices=yes','-p','ProtectHome=yes',
             '-p','RestrictAddressFamilies=AF_INET AF_UNIX','-p','IPAddressDeny=any','-p','IPAddressAllow=127.0.0.1',
             '-p',f'LoadCredential=tenant.key:{key}','-p',f'RuntimeMaxSec={BRIDGE_MAX_SECONDS}','-p','LimitCORE=0',
             '/usr/bin/python3','-IB','/usr/local/lib/esp-campaign-workers/campaign_bridge.py',key.stem]
        code=relay(cmd)
        if code:
            print(f'{key.stem}: campaign bridge exited with status {code} ({EXIT_MEANINGS.get(code, "unexpected error")})',
                  file=sys.stderr,flush=True)
            failed=True
    if failed:
        raise SystemExit('Tenant bridge failed; inspect the service journal')


if __name__=='__main__':
    with open('/var/lib/esp-autodeploy/lock','r') as lock:
        fcntl.flock(lock,fcntl.LOCK_SH)
        launch()
