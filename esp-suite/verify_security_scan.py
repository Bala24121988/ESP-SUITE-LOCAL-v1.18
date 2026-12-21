"""Run isolated Bandit tooling and fail on unreviewed findings or changed review scope."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parent
REVIEW = ROOT / 'docs/06-security/BANDIT_REVIEW.json'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bandit-python', type=Path, required=True,
                        help='Python in the isolated QA environment with Bandit installed')
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    review = json.loads(REVIEW.read_text(encoding='utf-8'))
    sources = sorted([path.relative_to(ROOT).as_posix() for path in ROOT.glob('*.py')
                      if not path.name.startswith(('verify', 'measure')) and path.name != 'build_candidate.py']
                     + [path.relative_to(ROOT).as_posix() for path in (ROOT / 'core').glob('*.py')])
    args.evidence.mkdir(parents=True, exist_ok=True)
    raw_path = args.evidence.resolve() / 'bandit.json'
    if raw_path.exists() or (args.evidence / 'assessment.json').exists():
        raise SystemExit('Choose an unused evidence directory.')
    for relative in sources:
        if sha256((ROOT / relative).read_bytes()).hexdigest() != review['source_sha256'].get(relative):
            raise SystemExit(f'Security review scope changed; review this file before accepting the scan: {relative}')
    if set(sources) != set(review['source_sha256']):
        raise SystemExit('Security review file inventory changed.')
    result = subprocess.run([str(args.bandit_python.resolve()), '-m', 'bandit', '-f', 'json',
                             '-o', str(raw_path), *sources], cwd=ROOT, capture_output=True, text=True,
                            timeout=120, check=False)
    if result.returncode not in (0, 1) or not raw_path.exists():
        raise SystemExit('Bandit did not produce a valid scan; inspect the isolated tool environment.')
    scan = json.loads(raw_path.read_text(encoding='utf-8'))
    reviewed = {(item['path'], item['test_id'], item['line_number']): item for item in review['findings']}
    seen = set()
    unresolved = []
    for item in scan['results']:
        name = item['filename'].replace('\\', '/').removeprefix('./')
        key = (name, item['test_id'], item['line_number'])
        seen.add(key)
        if key not in reviewed:
            unresolved.append({'path': name, 'test_id': item['test_id'], 'line_number': item['line_number']})
    assessment = {'timestamp_utc': datetime.now(timezone.utc).isoformat(), 'bandit_exit_code': result.returncode,
        'source_files': len(sources), 'lines': scan['metrics']['_totals']['loc'],
        'scanner_errors': scan['errors'], 'severity_counts': dict(Counter(item['issue_severity'] for item in scan['results'])),
        'reviewed_findings': len(seen & set(reviewed)), 'unreviewed_findings': unresolved,
        'stale_review_entries': len(set(reviewed) - seen),
        'review_sha256': sha256(REVIEW.read_bytes()).hexdigest(),
        'scope': 'local Python SAST with contextual review; not a full ASVS or deployed vulnerability assessment'}
    assessment['passed'] = not scan['errors'] and not unresolved and not assessment['stale_review_entries']
    (args.evidence / 'assessment.json').write_text(json.dumps(assessment, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(assessment, indent=2))
    if not assessment['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
