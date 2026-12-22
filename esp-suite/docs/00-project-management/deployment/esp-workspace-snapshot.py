from pathlib import Path
import hashlib, os, re, sqlite3, subprocess, sys, tempfile
from contextlib import closing
unit = 'esp-commercial-workspace.service'
def main_pid():
    return subprocess.check_output(['systemctl','show',unit,'-p','MainPID','--value'],text=True).strip()
pid=main_pid()
proc=Path('/proc') / pid
release=(proc/'cwd').resolve(strict=True)
args=(proc/'cmdline').read_bytes().decode().split(chr(0))
data=Path(args[args.index('--data-dir')+1]).resolve(strict=True)
if release.parent!=Path('/opt/esp-workspace') or not re.fullmatch(r'eng[0-9]+',release.name) or data.parent!=Path('/var/lib') or not data.name.startswith('esp-commercial-workspace-'):
    raise ValueError('Unrecognized active workspace release')
dest=Path(sys.argv[1])/'customer-workspace'
dest.mkdir(mode=0o700)
dbfile=data/'esp-suite.sqlite'
if dbfile.is_symlink() or not dbfile.is_file():
    raise ValueError('Active database unavailable')
with closing(sqlite3.connect(dbfile.as_uri()+'?mode=ro',uri=True)) as src, closing(sqlite3.connect(dest/dbfile.name)) as copy:
    src.backup(copy,pages=128)
with tempfile.TemporaryDirectory(dir=dest) as tmp:
    with closing(sqlite3.connect((dest/dbfile.name).as_uri()+'?mode=ro',uri=True)) as snap, closing(sqlite3.connect(Path(tmp)/'restored.sqlite')) as restored:
        snap.backup(restored)
        if restored.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or restored.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('Workspace restoration integrity failed')
        version=restored.execute('PRAGMA user_version').fetchone()[0]
        restored.execute('SELECT id FROM client_plans LIMIT 1').fetchone()
manifest=release/'PACKAGE_SHA256SUMS'
out=dest/'release'
out.mkdir(mode=0o700)
for line in manifest.read_text().splitlines():
    digest,name=line.split(maxsplit=1)
    path=(release/name).resolve(strict=True)
    if not path.is_relative_to(release) or Path(name).is_absolute() or '..' in Path(name).parts:
        raise ValueError('Unexpected package path')
    content=path.read_bytes()
    if hashlib.sha256(content).hexdigest()!=digest:
        raise ValueError('Package identity changed')
    target=out/name
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_bytes(content)
(out/manifest.name).write_bytes(manifest.read_bytes())
if main_pid()!=pid: raise RuntimeError('Application changed while taking snapshot')
(dest/'release.txt').write_text(f'{release.name} schema {version}\n')
print(f'[OK] customer workspace {release.name} schema {version} snapshot, restore and source verification')
