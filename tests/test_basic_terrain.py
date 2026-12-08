import pytest
from gex_client.basic_terrain import classify


def profile(rows,spot=100):
    return dict(spot=spot,strikes=[dict(strike=k,gex=v) for k,v in rows])


@pytest.mark.parametrize('rows,label',[
    ([(101,1),(102,2),(103,3)],'Forward Positive Ramp'),
    ([(101,3),(102,2),(103,1)],'Backward Positive Ramp'),
    ([(99,-1),(98,-2),(97,-3)],'Forward Negative Ramp'),
    ([(99,-3),(98,-2),(97,-1)],'Backward Negative Ramp'),
    ([(99,-1),(100,4),(101,1)],'Gamma Pin'),
    ([(99,-2),(100,1),(101,3)],'Mixed Gamma'),
    ([(101,1),(102,1),(103,1)],'Positive Gamma'),
    ([(99,-1),(98,-1),(97,-1)],'Negative Gamma'),
])
def test_public_geometries(rows,label):
    result=classify(profile(rows))
    assert result['primary']==label
    assert result['method_version']=='foxchase_basic_terrain_v1'
    assert result['signals']


@pytest.mark.parametrize('value',[{},profile([(100,1)]),profile([(99,0),(100,0),(101,0)]),
    profile([(99,1),(99,2),(101,3)]),profile([(99,1),(100,float('nan')),(101,3)]),
    profile([(99,1),(100,2),(101,3)],spot=None)])
def test_insufficient_inputs(value):
    assert classify(value)['primary']=='Unavailable'


def test_conflicting_ramps_are_not_forced():
    result=classify(profile([(101,1),(102,2),(103,3),(99,-1),(98,-2),(97,-3)]))
    assert result['primary']=='Mixed Gamma'
    assert set(result['candidates'])=={'Forward Positive Ramp','Forward Negative Ramp'}


def test_no_magnitude_cross_index_or_future_inputs():
    a=profile([(101,1),(102,2),(103,3)])
    b=profile([(101,10),(102,20),(103,30)])
    b.update(next_spot=1000,regime='R5',outcome='win',symbol='NDX')
    assert classify(a)['primary']==classify(b)['primary']


def test_display_rounding_cannot_create_exact_spot_pin():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from gex_client.basic_compute import calculate
    payload=dict(symbol='SPX',spot=100.004,
        expiration_date=datetime.now(ZoneInfo('America/New_York')).date().isoformat(),
        contracts=[dict(option_type=side,strike=k,gamma=1,open_interest=oi,multiplier=100)
                   for k,side,oi in [(99,'PUT',1),(100,'CALL',4),(101,'CALL',1)]])
    result=calculate(payload)
    assert result['spot']==100
    assert result['patterns']['primary']!='Gamma Pin'
    assert classify({**result,'spot':payload['spot']})==result['patterns']
