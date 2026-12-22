"""Package reviewed source and Markdown documentation without workspace data."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parent


def build(destination):
    destination = destination.resolve()
    sidecar = destination.with_suffix(destination.suffix + '.sha256')
    if destination.exists() or sidecar.exists():
        raise ValueError('Choose unused archive and checksum destinations.')
    files = {'SOURCE_SHA256SUMS': (ROOT / 'SOURCE_SHA256SUMS').read_bytes()}
    for entry in files['SOURCE_SHA256SUMS'].decode().splitlines():
        expected, relative = entry.split(maxsplit=1)
        name = PurePosixPath(relative)
        if name.is_absolute() or '..' in name.parts or '\\' in relative:
            raise ValueError('Invalid source manifest path.')
        source = ROOT / relative
        if source.is_symlink() or not source.is_file():
            raise ValueError(f'Use a regular source file: {relative}')
        content = source.read_bytes()
        if sha256(content).hexdigest() != expected:
            raise ValueError(f'Source checksum mismatch: {relative}')
        files[relative] = content
    for source in (*ROOT.glob('*.md'), *(ROOT / 'docs').rglob('*.md')):
        if source.is_symlink():
            raise ValueError('Documentation symlinks are not packaged.')
        files[source.relative_to(ROOT).as_posix()] = source.read_bytes()
    result = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True)
    files['BUILD_INFO.json'] = (json.dumps({
        'created_utc': datetime.now(timezone.utc).isoformat(),
        'application': 'Commercial RC3', 'schema': 24,
        'base_commit': result.stdout.strip(), 'source_identity': 'SOURCE_SHA256SUMS',
        'status': 'local release candidate; production acceptance blocked',
        'delivery': 'held', 'contents': 'reviewed source and Markdown; no workspace data or credentials',
    }, indent=2) + '\n').encode()
    files['PACKAGE_SHA256SUMS'] = ''.join(f'{sha256(content).hexdigest()}  {name}\n'
        for name, content in sorted(files.items())).encode()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open('xb') as output:
        with ZipFile(output, 'w', compression=ZIP_DEFLATED) as archive:
            for name, content in sorted(files.items()):
                info = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                archive.writestr(info, content)
    digest = sha256(destination.read_bytes()).hexdigest()
    with sidecar.open('x', encoding='utf-8', newline='\n') as output:
        output.write(f'{digest}  {destination.name}\n')
    print(json.dumps({'archive': str(destination), 'sha256': digest, 'files': len(files)}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    build(parser.parse_args().destination)
