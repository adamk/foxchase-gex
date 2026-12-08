"""Stage only explicitly allowlisted public runtime files; never export Git history."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
from check_public_release import check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    paths = (root/'PUBLIC_RUNTIME_FILES.txt').read_text().splitlines()
    if len(paths) != len(set(paths)) or not all(paths):
        raise SystemExit('Duplicate or empty allowlist entry')
    if args.output.exists():
        raise SystemExit('Output must not already exist')
    args.output.mkdir(parents=True, mode=0o700)
    payload = args.output/'runtime'
    payload.mkdir()
    manifest = {'files': {}}
    for relative in paths:
        source = root/relative
        if Path(relative).is_absolute() or '..' in Path(relative).parts or source.is_symlink() or not source.is_file() or not source.resolve().is_relative_to(root):
            raise SystemExit('Unsafe source path: '+relative)
        target = payload/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source,target)
        manifest['files'][relative] = hashlib.sha256(target.read_bytes()).hexdigest()
    report = check(payload, manifest)
    (args.output/'PUBLIC_RUNTIME_ALLOWLIST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (args.output/'RELEASE_CHECK.json').write_text(json.dumps(report,indent=2)+'\n')
    if report['status'] != 'PASS':
        raise SystemExit('Release boundary failed; inspect RELEASE_CHECK.json')
    print(f"PASS: {len(paths)} reviewed runtime files staged; no publication authorized")


if __name__ == '__main__':
    main()
