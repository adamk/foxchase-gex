import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]


def test_runtime_build_includes_local_collector_without_private_payload(tmp_path):
    output=tmp_path/'release'
    result=subprocess.run([sys.executable,str(ROOT/'tools/build_public_runtime.py'),'--output',str(output)],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,result.stderr
    manifest=json.loads((output/'PUBLIC_RUNTIME_ALLOWLIST.json').read_text())
    assert 'gex_client/collector.py' in manifest['files']
    assert 'gex_client/basic_terrain.py' in manifest['files']
    assert 'gex_client/forward_audit.py' in manifest['files']
    assert not (output/'runtime/.git').exists()
    for name,digest in manifest['files'].items():
        assert hashlib.sha256((output/'runtime'/name).read_bytes()).hexdigest()==digest
    assert json.loads((output/'RELEASE_CHECK.json').read_text())['status']=='PASS'
    assert not any(name.startswith('app/') for name in manifest['files'])


def test_runtime_builder_never_overwrites_existing_output(tmp_path):
    result=subprocess.run([sys.executable,str(ROOT/'tools/build_public_runtime.py'),'--output',str(tmp_path)],capture_output=True,text=True,timeout=15)
    assert result.returncode!=0
    assert 'must not already exist' in result.stderr
