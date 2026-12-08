from datetime import datetime
from zoneinfo import ZoneInfo
import json
import pytest
from gex_client import collector, schwab, live_replay
from gex_client.archive import snapshot, validate_frame_record
from gex_client.basic_compute import calculate


@pytest.mark.parametrize('symbol',['SPX','NDX'])
def test_two_existing_side_requests_and_local_archive_replay(monkeypatch,tmp_path,symbol):
    monkeypatch.setenv('FOXCHASE_GEX_DATA_DIR',str(tmp_path))
    monkeypatch.delenv('FOXCHASE_GEX_REQUIRED_MOUNT',raising=False)
    monkeypatch.setenv('FOXCHASE_GEX_FORWARD_AUDIT','0')
    monkeypatch.setenv('FOXCHASE_GEX_API_URL','https://invalid.test/must-not-be-used')
    monkeypatch.setattr(collector,'record_authenticated_success',lambda:None)
    monkeypatch.setattr(collector,'send_dashboard_status',lambda *_:None)
    monkeypatch.setattr(schwab,'get_access_token',lambda:'mock-token')
    def forbidden(*a,**kw):raise AssertionError('unexpected network request')
    monkeypatch.setattr(schwab.requests.sessions.Session,'request',forbidden)
    day=datetime.now(ZoneInfo('America/New_York')).date().isoformat()
    spot=6000 if symbol=='SPX' else 21000
    step=5 if symbol=='SPX' else 25
    seen=[]
    def fake_get(url,*,headers,params,timeout):
        side=params['contractType'];seen.append(side)
        assert url==schwab.MARKET_DATA_BASE+'/chains'
        assert params['symbol']=='$'+symbol
        assert params['fromDate']==params['toDate']==day
        assert params['strikeCount']==(40 if symbol=='SPX' else 100)
        data={'underlyingPrice':spot,('callExpDateMap' if side=='CALL' else 'putExpDateMap'):{day+':0':{
            str(spot+i*step):[{'strikePrice':spot+i*step,'openInterest':i*100 if side=='CALL' else 20,
                             'gamma':.004,'volatility':18,'multiplier':100}] for i in [1,2,3]}}}
        class Response:
            ok=True
            def json(self):return data
        return Response()
    monkeypatch.setattr(schwab.requests,'get',fake_get)
    collector.collect_once('https://invalid.test/ignored',symbol,'compatibility-session')
    assert seen==['CALL','PUT']
    rows=(tmp_path/symbol/(day+'.jsonl')).read_text().splitlines()
    assert len(rows)==1
    record=json.loads(rows[0]);assert validate_frame_record(record)
    assert record['schema_version']==2
    assert record['provenance']['provider']=='Schwab'
    assert record['request_timestamp']<=record['response_timestamp']
    result=snapshot(symbol,day,0)
    expected=calculate(record['causal_input'])
    assert result['strikes']==expected['strikes']
    assert result['patterns']['primary']=='Forward Positive Ramp'
    replay=live_replay.timeline(symbol)
    assert replay['points']
    restored=live_replay.snapshot(symbol,replay['points'][0]['captured_at'])
    assert restored['strikes']==expected['strikes']


def test_calculation_failure_creates_no_archive(monkeypatch,tmp_path):
    monkeypatch.setenv('FOXCHASE_GEX_DATA_DIR',str(tmp_path))
    monkeypatch.delenv('FOXCHASE_GEX_REQUIRED_MOUNT',raising=False)
    monkeypatch.setattr(collector,'fetch_sanitized_snapshot',lambda _: {'symbol':'SPX'})
    with pytest.raises(ValueError):collector.collect_once('', 'SPX', 'fixture')
    assert not list(tmp_path.rglob('*.jsonl'))
