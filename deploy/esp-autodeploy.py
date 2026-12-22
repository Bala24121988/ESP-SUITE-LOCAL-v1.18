#!/usr/bin/python3
"""Deploy reviewed Main commits to ESP. Run as root using esp-autodeploy.service."""
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

ROOT = Path('/var/lib/esp-autodeploy')
SOURCE = ROOT / 'source'
PENDING = ROOT / 'pending.json'
STATUS = ROOT / 'status.json'
RELEASES = Path('/opt/esp-workspace')
SERVICE = 'esp-commercial-workspace.service'
DROP = Path('/etc/systemd/system') / (SERVICE+'.d') / 'zzzz-main-release.conf'
BILLING = Path('/etc/esp-razorpay-live/publish-service.conf')
REMOTE = 'https://github.com/Bala24121988/ESP-SUITE-LOCAL-v1.18.git'
BRANCH = 'Main'
USER = 'esp-release-build'


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def atomic(path, data, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        try:
            os.fchmod(f.fileno(), mode)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def record(path, **fields):
    atomic(path, json.dumps(dict(at=int(time.time()), **fields)).encode())


def git(*args):
    return output('git','-c','core.hooksPath=/dev/null','-C',SOURCE,*args)


def active_release():
    path = Path(output('systemctl','show',SERVICE,'-p','WorkingDirectory','--value')).resolve()
    if path.parent != RELEASES or not re.fullmatch(r'eng\d+',path.name):
        raise ValueError('Unrecognized active release')
    return path


def live_data():
    pid = int(output('systemctl','show',SERVICE,'-p','MainPID','--value'))
    args = (Path('/proc')/str(pid)/'cmdline').read_bytes().decode().split('\0')
    path = Path(args[args.index('--data-dir')+1]).resolve()
    if path.parent != Path('/var/lib') or not re.fullmatch(r'esp-commercial-workspace-eng\d+',path.name):
        raise ValueError('Unrecognized live state directory')
    return path


def sandbox(work, cwd, *command):
    private_paths = ['/opt/esp-workspace', '-/var/lib/docker', str(ROOT/'backups')]
    private_paths.extend(str(p) for p in Path('/var/lib').glob('esp-commercial-workspace-*'))
    run('systemd-run','--wait','--pipe','--collect','--quiet','--service-type=exec',
        '-p','User='+USER,'-p','NoNewPrivileges=yes','-p','PrivateNetwork=yes',
        '-p','PrivateTmp=yes','-p','PrivateDevices=yes','-p','ProtectSystem=strict',
        '-p','ProtectHome=yes','-p','CapabilityBoundingSet=','-p','RuntimeMaxSec=8min',
        '-p','MemoryMax=1G','-p','TasksMax=128','-p','ReadWritePaths='+str(work),
        '-p','InaccessiblePaths='+' '.join(private_paths),
        '--setenv=GIT_CONFIG_COUNT=1','--setenv=GIT_CONFIG_KEY_0=safe.directory',
        '--setenv=GIT_CONFIG_VALUE_0='+str(SOURCE),'--working-directory='+str(cwd),*command)


def unpack(archive, destination, expected):
    with ZipFile(archive) as bundle:
        entries = bundle.infolist()
        names = {item.filename for item in entries}
        if len(names)!=len(entries) or sum(i.file_size for i in entries)>128*1024*1024:
            raise ValueError('Invalid archive size or duplicate entries')
        manifest = {}
        for line in bundle.read('PACKAGE_SHA256SUMS').decode().splitlines():
            sha,name = line.split(maxsplit=1)
            manifest[name] = sha
        if set(manifest)|{'PACKAGE_SHA256SUMS'} != names:
            raise ValueError('Archive does not match its manifest')
        for item in entries:
            parts = PurePosixPath(item.filename)
            if (parts.is_absolute() or '..' in parts.parts or str(parts)!=item.filename or
                    '\\' in item.filename or item.is_dir() or not parts.parts):
                raise ValueError('Invalid package path')
            data = bundle.read(item)
            if item.filename in manifest and hashlib.sha256(data).hexdigest()!=manifest[item.filename]:
                raise ValueError('Package checksum mismatch')
            target = destination / parts
            target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            with target.open('xb') as f:
                f.write(data)
    info = json.loads((destination/'BUILD_INFO.json').read_text())
    if info['base_commit']!=expected:
        raise ValueError('Package commit mismatch')
    return info['schema']


def health(release):
    if active_release()!=release:
        raise RuntimeError('Wrong service release')
    pid = int(output('systemctl','show',SERVICE,'-p','MainPID','--value'))
    if (Path('/proc')/str(pid)/'cwd').resolve()!=release:
        raise RuntimeError('Wrong process directory')
    login = output('curl','-fsS','--max-time','8','https://workspace.mssketch.com/login')
    css = subprocess.check_output(['curl','-fsS','--max-time','8','https://workspace.mssketch.com/static/admin.css'])
    digest = hashlib.sha256(css).hexdigest()
    if css!=(release/'static/admin.css').read_bytes() or 'admin.css?v='+digest[:16] not in login:
        raise RuntimeError('Public page or stylesheet mismatch')
    run('curl','--noproxy','*','--resolve','admin.mssketch.com:8890:127.0.0.1','-fsS',
        '--max-time','8','-o','/dev/null','https://admin.mssketch.com:8890/login')


def wait_healthy(release):
    for _ in range(10):
        try:
            health(release)
            return
        except (RuntimeError,OSError,subprocess.CalledProcessError):
            time.sleep(1)
    raise RuntimeError('Live health checks failed')


def recover():
    if not PENDING.exists():
        return
    change = json.loads(PENDING.read_text())
    if change['before'] is None:
        DROP.unlink(missing_ok=True)
    else:
        atomic(DROP,change['before'].encode())
    if change['billing_before'] is not None:
        atomic(BILLING,change['billing_before'].encode(),change['billing_mode'])
    run('systemctl','daemon-reload')
    run('systemctl','restart',SERVICE)
    wait_healthy(Path(change['previous']))
    record(STATUS,result='rolled back',commit=change['commit'],release=change['previous'])
    PENDING.unlink()


def switch(release, schema, current, sha, snapshot):
    data = live_data()
    with sqlite3.connect((data/'esp-suite.sqlite').as_uri()+'?mode=ro',uri=True) as db:
        old_schema = db.execute('pragma user_version').fetchone()[0]
    if type(schema) is not int or schema<old_schema:
        raise ValueError('Release would downgrade the live database')
    run('python3','-B','/usr/local/sbin/esp-workspace-snapshot.py',snapshot)
    before = DROP.read_text() if DROP.exists() else None
    text = before or '[Service]\n'
    text = re.sub(r'^WorkingDirectory=.*\n?', '', text, flags=re.M) + 'WorkingDirectory='+str(release)+'\n'
    billing_before = None
    billing_mode = 0o600
    if schema>old_schema:
        new_data = data.parent / ('esp-commercial-workspace-'+release.name)
        if new_data.exists():
            raise ValueError('Candidate data directory already exists')
        starts = re.findall(r'^ExecStart=(.+)$',output('systemctl','cat',SERVICE),re.M)
        if not starts or '--data-dir '+str(data)+' ' not in starts[-1] or starts[-1].endswith('\\'):
            raise ValueError('Cannot preserve effective launcher for schema change')
        text += ('StateDirectory=\nStateDirectory='+new_data.name+'\nExecStart=\nExecStart='+
                 starts[-1].replace('--data-dir '+str(data)+' ','--data-dir '+str(new_data)+' ')+'\n')
        if BILLING.exists():
            billing_before = BILLING.read_text()
            billing_mode = BILLING.stat().st_mode & 0o777
    record(PENDING,commit=sha,previous=str(current),before=before,billing_before=billing_before,billing_mode=billing_mode)
    try:
        if schema>old_schema:
            run('systemctl','stop',SERVICE)
            run('cp','-a','--',data,new_data)
        atomic(DROP,text.encode())
        run('systemctl','daemon-reload')
        run('systemctl','restart',SERVICE)
        wait_healthy(release)
        if billing_before is not None:
            atomic(BILLING,billing_before.replace(str(data),str(new_data)).encode(),billing_mode)
        record(STATUS,result='live',commit=sha,release=str(release),previous=str(current),snapshot=str(snapshot))
        PENDING.unlink()
    except BaseException:
        recover()
        raise


def main():
    if '--recover' in sys.argv:
        recover()
        return
    recover()
    if not SOURCE.exists():
        run('git','clone','--single-branch','--branch',BRANCH,REMOTE,SOURCE)
    git('fetch','--quiet','origin')
    sha = git('rev-parse','refs/remotes/origin/'+BRANCH)
    current = active_release()
    live_commit = json.loads((current/'BUILD_INFO.json').read_text())['base_commit']
    if sha==live_commit:
        return
    last = json.loads(STATUS.read_text()) if STATUS.exists() else {}
    if last.get('commit')==sha and last.get('result') in ('failed','rolled back') and time.time()-last['at']<900:
        return
    try:
        git('merge-base','--is-ancestor',live_commit,sha)
        git('checkout','--quiet','--detach',sha)
        # Sequential ENG directories remain compatible with the existing restore and backup tools.
        number = max(int(p.name[3:]) for p in RELEASES.iterdir() if re.fullmatch(r'eng\d+',p.name))+1
        release = RELEASES / ('eng'+str(number))
        with tempfile.TemporaryDirectory(dir=ROOT,prefix='build-') as tmp:
            work = Path(tmp)
            shutil.chown(work,user=USER)
            sandbox(work,SOURCE/'esp-suite','/usr/bin/python3','-B','build_candidate.py',str(work/'release.zip'))
            # Freeze build output before testing it. Only root can modify the extracted files.
            work.chmod(0o755)
            shutil.chown(work,user='root')
            archive=work/'release.zip'
            if archive.is_symlink() or not archive.is_file() or archive.stat().st_nlink!=1:
                raise ValueError('Unexpected build output')
            stage = work/'candidate'
            stage.mkdir()
            schema = unpack(archive,stage,sha)
            with tempfile.TemporaryDirectory(dir=ROOT,prefix='test-') as scratch:
                shutil.chown(scratch,user=USER)
                sandbox(Path(scratch),stage,'/usr/bin/python3','-B','verify_release.py')
            git('fetch','--quiet','origin')
            if sha!=git('rev-parse','refs/remotes/origin/'+BRANCH):
                print('Newer merge arrived during testing; next poll will deploy it.',flush=True)
                return
            if active_release()!=current:
                raise RuntimeError('Active release changed during build')
            release.mkdir()
            shutil.copytree(stage,release,dirs_exist_ok=True)
        snapshot=ROOT/'backups'/release.name
        snapshot.mkdir(parents=True,mode=0o700)
        switch(release,schema,current,sha,snapshot)
        print('Live:',sha,release,flush=True)
    except BaseException:
        if not PENDING.exists():
            last = json.loads(STATUS.read_text()) if STATUS.exists() else {}
            if last.get('commit')!=sha or last.get('result')!='rolled back':
                record(STATUS,result='failed',commit=sha,release=str(current))
        raise


if __name__=='__main__':
    os.umask(0o022)
    with (ROOT/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        main()
