"""Credential-free deterministic inputs; no imports of provider or storage modules."""
from datetime import datetime
from zoneinfo import ZoneInfo


def snapshot(symbol):
    if symbol not in {"SPX", "NDX"}:
        raise ValueError("supported symbols are SPX and NDX")
    spot = 6000 if symbol == "SPX" else 21000
    step = 5 if symbol == "SPX" else 25
    return dict(symbol=symbol, spot=spot, expiration_date=datetime.now(ZoneInfo("America/New_York")).date().isoformat(),
                contracts=[dict(option_type=side, strike=spot+i*step, gamma=0.003+0.0001*(5-abs(i)),
                                open_interest=(120+10*i if side == "CALL" else 90-5*i), multiplier=100)
                           for i in range(-5,6) for side in ("CALL","PUT")])
