"""MIT basic-only local arithmetic. No proprietary classifications or provider access."""
from __future__ import annotations

import math
from datetime import datetime
from zoneinfo import ZoneInfo

from gex_client.basic_terrain import classify

METHOD = "foxchase_basic_local_v1"


def number(value, name, *, positive=False):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
        raise ValueError(f"invalid {name}")
    if value < 0 or (positive and value == 0):
        raise ValueError(f"invalid {name}")
    return float(value)


def calculate(payload, *, now=None):
    """Signed call-minus-put gamma * OI * multiplier, with existing display scales.

    Provider gamma is required. Missing gamma is never modeled from ambiguous IV.
    No dealer-position inference, profile recognition or trading recommendation.
    """
    if not isinstance(payload, dict):
        raise ValueError("snapshot object required")
    symbol = payload.get("symbol")
    if symbol not in {"SPX", "NDX"}:
        raise ValueError("supported symbols are SPX and NDX")
    stamp = now or datetime.now(ZoneInfo("America/New_York"))
    expiration = payload.get("expiration_date")
    if expiration != stamp.astimezone(ZoneInfo("America/New_York")).date().isoformat():
        raise ValueError("explicit current Eastern 0DTE expiration required")
    spot = number(payload.get("spot"), "spot", positive=True)
    contracts = payload.get("contracts")
    if not isinstance(contracts, list) or not 1 <= len(contracts) <= 600:
        raise ValueError("1 to 600 contracts required")
    buckets = {}
    used = 0
    for contract in contracts:
        if not isinstance(contract, dict) or contract.get("option_type") not in {"CALL", "PUT"}:
            raise ValueError("invalid contract")
        strike = number(contract.get("strike"), "strike", positive=True)
        gamma = number(contract.get("gamma"), "gamma")
        oi = number(contract.get("open_interest"), "open_interest")
        multiplier = number(contract.get("multiplier"), "multiplier", positive=True)
        if gamma == 0 or oi == 0:
            continue
        exposure = gamma * oi * multiplier
        if not math.isfinite(exposure):
            raise ValueError("nonfinite exposure")
        row = buckets.setdefault(strike, {"CALL": 0., "PUT": 0.})
        row[contract["option_type"]] += exposure
        used += 1
    if not buckets:
        raise ValueError("no contracts contained usable gamma/open-interest data")
    scale = 0.0065 if symbol == "SPX" else 2.5
    rows = []
    for strike, sides in sorted(buckets.items()):
        call, put = sides["CALL"] * scale, sides["PUT"] * scale
        if not all(math.isfinite(v) for v in (call, put, call-put)):
            raise ValueError("nonfinite aggregate")
        rows.append(dict(strike=strike, gex=round(call-put, 4),
                         call_gex=round(call, 4), put_gex=round(put, 4)))
    total_call = sum(row["call_gex"] for row in rows)
    total_put = sum(row["put_gex"] for row in rows)
    if not all(math.isfinite(v) for v in (total_call, total_put, total_call-total_put)):
        raise ValueError("nonfinite total exposure")
    net = round(total_call-total_put, 4)
    result = dict(symbol="$"+symbol, display_symbol=symbol, spot=round(spot, 2),
                expiration_date=expiration, updated_at=stamp.isoformat(timespec="seconds"),
                unit="shares per $ move", source="local_basic_compute", method_version=METHOD,
                net_gex=net, strikes=rows, contracts_received=len(contracts), contracts_used=used,
                structure=dict(net_gex=net, gamma_regime="Positive" if net >= 0 else "Negative", method_version=METHOD),
                quality_flags=["dealer_sign_assumption", "display_scaled_units", "provider_freshness_unverified",
                               "basic_descriptive_classification_only"])
    # Classification geometry must use input precision, not display rounding.
    result["patterns"] = classify({**result, "spot": spot})
    return result
