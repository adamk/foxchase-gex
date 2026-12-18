import importlib.util
from pathlib import Path
import hashlib
import pytest
spec=importlib.util.spec_from_file_location('guard',Path(__file__).parents[1]/'tools/check_public_release.py')
guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)

def manifest(path):return {'files':{'safe.py':hashlib.sha256(path.read_bytes()).hexdigest()}}

@pytest.mark.parametrize('text',['Bearer '+'x'*32,'-----BEGIN PRIVATE KEY-----','http://trading-pi/','codex/gex-phase5b','https://compute.foxchasetrading.com/api/community','named_profile_recognition'])
def test_denied_contents(tmp_path,text):
 p=tmp_path/'safe.py';p.write_text(text);assert guard.check(tmp_path,manifest(p))['status']=='BLOCKED'

def test_bytes_and_symlinks(tmp_path):
 p=tmp_path/'safe.py';p.write_text('print(1)');m=manifest(p);assert guard.check(tmp_path,m)['status']=='PASS';p.write_text('print(2)');assert guard.check(tmp_path,m)['status']=='BLOCKED'
 p.unlink();p.symlink_to('/etc/hosts');assert guard.check(tmp_path,m)['status']=='BLOCKED'

def test_private_path(tmp_path):
 assert guard.check(tmp_path,{'files':{'app/gex_profiles.py':'0'*64}})['status']=='BLOCKED'


def test_unlisted_file(tmp_path):
 p=tmp_path/'safe.py';p.write_text('print(1)');m=manifest(p)
 (tmp_path/'unreviewed.txt').write_text('unreviewed')
 assert guard.check(tmp_path,m)['status']=='BLOCKED'

@pytest.mark.parametrize('name',['synthetic.json','ticks.parquet','data.csv'])
def test_no_data_files_even_if_named_synthetic(tmp_path,name):
 p=tmp_path/name;p.write_text('{"source":"synthetic"}')
 m={'files':{name:hashlib.sha256(p.read_bytes()).hexdigest()}}
 assert guard.check(tmp_path,m)['status']=='BLOCKED'


def test_only_exact_community_presence_declaration_allowed(tmp_path):
    p = tmp_path/'gex_client'/'app.py'
    p.parent.mkdir()
    for suffix in ['presence', 'gex', 'presence?query', 'presence/other']:
        p.write_text('_COMMUNITY_PRESENCE = "https://compute.foxchasetrading.com/api/community/'+suffix+'"')
        m = {'files': {'gex_client/app.py': hashlib.sha256(p.read_bytes()).hexdigest()}}
        assert guard.check(tmp_path, m)['status'] == ('PASS' if suffix == 'presence' else 'BLOCKED')
