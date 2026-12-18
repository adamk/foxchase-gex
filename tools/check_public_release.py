"""Offline fail-closed public source export audit. Never pushes Git or accesses network."""
import argparse
import hashlib
import json
from pathlib import Path
import re

DENIED_PATHS = re.compile(r'(^|/)(app/|research/|production-evidence/|operator_terrain|analytical_state|gex_cross|gex_evolution|gex_profile|gex_patterns|schwab_tokens|\.env$)|phase[2-5]|\.git(/|$)', re.I)
PATTERNS = {
    'private_key': rb'-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----',
    'bearer_token': rb'Bearer\s+[A-Za-z0-9_.\-]{24,}',
    'assigned_token': rb'["\x27](?:access_token|refresh_token|client_secret)["\x27]\s*:\s*["\x27][A-Za-z0-9_\-]{16,}["\x27]',
    'internal_host': rb'(?:trading-pi|pi-backup|foxchase-private|100\.(?:\d{1,3}\.){2}\d{1,3})',
    'private_ref': rb'(?:refs/(?:heads|remotes)/[^\s]*phase[2-5]|codex/gex-phase[2-5])',
    'private_api': rb'https://(?:compute\.|gex\.)foxchasetrading\.com/api/(?:community|private)',
    'proprietary_rules': rb'(?:foxchase_profile_registry|profile_0[1-4]_template|named_profile_recognition|recognition_thresholds)',
}


def check(root, manifest):
    errors = []
    paths = manifest['files']
    for candidate in root.rglob('*'):
        if candidate.is_file() or candidate.is_symlink():
            relative = candidate.relative_to(root).as_posix()
            if relative not in paths:
                errors.append([relative, 'not_allowlisted'])
    for relative, expected in paths.items():
        path = root / relative
        if Path(relative).is_absolute() or '..' in Path(relative).parts or DENIED_PATHS.search(relative):
            errors.append([relative, 'forbidden_path']); continue
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
            errors.append([relative, 'missing_or_symlink']); continue
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            errors.append([relative, 'unreviewed_content'])
        for label, pattern in PATTERNS.items():
            checked = raw
            if label == 'private_api' and relative == 'gex_client/app.py':
                # Permit only this literal public heartbeat declaration.
                checked = re.sub(
                    rb'^_COMMUNITY_PRESENCE = "https://compute\.foxchasetrading\.com/api/community/presence"$',
                    b'', raw, flags=re.MULTILINE,
                )
            if re.search(pattern, checked): errors.append([relative, label])
        if path.suffix.lower() in {'.json', '.jsonl', '.csv', '.parquet', '.arrow', '.feather', '.db', '.sqlite', '.gz'}:
            errors.append([relative, 'data_files_excluded_from_runtime_release'])
    return dict(status='PASS' if not errors else 'BLOCKED', files=len(paths), errors=errors,
                scope='Exact allowlisted payload bytes only; Git history requires separate review')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path('.'))
    parser.add_argument('--manifest', type=Path, required=True)
    args = parser.parse_args()
    report = check(args.root, json.loads(args.manifest.read_text()))
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['status']=='PASS' else 1)


if __name__=='__main__': main()
