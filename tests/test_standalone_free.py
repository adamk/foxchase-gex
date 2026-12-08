import importlib
from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from gex_client.basic_compute import calculate
from gex_client.synthetic_provider import snapshot

@pytest.mark.parametrize('symbol,scale',[('SPX',.0065),('NDX',2.5)])
def test_arithmetic_parity(symbol,scale):
    p=snapshot(symbol)
    result=calculate(p)
    assert result['contracts_used']==22
    for row in result['strikes']:
        contracts=[c for c in p['contracts'] if c['strike']==row['strike']]
        call=sum(c['gamma']*c['open_interest']*c['multiplier'] for c in contracts if c['option_type']=='CALL')*scale
        put=sum(c['gamma']*c['open_interest']*c['multiplier'] for c in contracts if c['option_type']=='PUT')*scale
        assert row['gex']==round(call-put,4)
    assert result['net_gex']==round(sum(x['call_gex'] for x in result['strikes'])-sum(x['put_gex'] for x in result['strikes']),4)

@pytest.mark.parametrize('field,value',[('gamma',None),('gamma',float('nan')),('open_interest',-1),('multiplier',0),('gamma',True)])
def test_bad_fields(field,value):
    p=snapshot('SPX');p['contracts'][0][field]=value
    with pytest.raises(ValueError):calculate(p)


def test_zero_and_missing_distinct():
    p=snapshot('SPX');p['contracts'][0]['open_interest']=0
    assert calculate(p)['contracts_used']==21
    del p['contracts'][0]['open_interest']
    with pytest.raises(ValueError):calculate(p)


def test_synthetic_no_provider_or_private_http(monkeypatch,tmp_path):
    m=importlib.import_module('gex_client.app');m._RESULT_CACHE.clear()
    monkeypatch.setenv('GEX_DATA_PROVIDER','synthetic')
    def forbidden(*a,**kw):raise AssertionError('credential/provider/private transport accessed')
    monkeypatch.setattr(m,'fetch_sanitized_snapshot',forbidden)
    monkeypatch.setattr(m.local_setup,'credential_status',forbidden)
    monkeypatch.setattr(m.requests.sessions.Session,'request',forbidden)
    monkeypatch.setenv('FOXCHASE_GEX_DATA_DIR',str(tmp_path))
    c=m.app.test_client()
    assert b'SYNTHETIC DATA ONLY' in c.get('/').data
    for symbol in ['SPX','NDX']:
        r=c.get('/api/gex/'+symbol,headers={'X-GEX-Session':'test'})
        assert r.status_code==200 and r.json['source']=='synthetic'
    assert c.post('/api/presence',headers={'X-GEX-Session':'test'}).status_code==200
    for route in ['/setup','/operator/login','/api/setup-status']:
        assert c.get(route).status_code==404


def test_expiration_and_ticker():
    p=snapshot('SPX');p['expiration_date']='2000-01-01'
    with pytest.raises(ValueError):calculate(p)
    with pytest.raises(ValueError):snapshot('SPY')


def test_demo_disables_dotenv_and_inherited_credentials(tmp_path):
    import os, subprocess, sys
    (tmp_path/'.env').write_text('SCHWAB_CLIENT_SECRET=synthetic-test-canary\nFOXCHASE_GEX_DATA_DIR=/must-not-be-used\n')
    code='''
import os,sys,flask
from pathlib import Path
def inspect(self, **kwargs):
    assert os.getenv('PYTHON_DOTENV_DISABLED') == '1'
    assert 'SCHWAB_CLIENT_SECRET' not in os.environ
    assert os.getenv('FOXCHASE_GEX_DATA_DIR') != '/must-not-be-used'
    assert kwargs['host'] == '127.0.0.1'
    assert 'SYNTHETIC DATA ONLY' in self.test_client().get('/').text
flask.Flask.run=inspect
sys.argv=['synthetic_demo']
from gex_client.synthetic_demo import main
main()
'''
    environment=dict(os.environ, SCHWAB_CLIENT_SECRET='inherited-test-canary')
    completed=subprocess.run([sys.executable,'-c',code],cwd=tmp_path,env=environment,capture_output=True,text=True,timeout=10)
    assert completed.returncode==0,completed.stderr


def test_nonobject_snapshot():
    with pytest.raises(ValueError):calculate([])
