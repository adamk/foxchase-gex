"""Basic per-index geometry from the public legend, not commercial analytics.

Rules use ordering and signs only. No fitted concentration, distance or predictive
thresholds are imported. Three points are the minimum for a three-step ramp.
"""
import math

VERSION = 'foxchase_basic_terrain_v1'


def classify(result):
    unavailable = dict(primary='Unavailable', signals=['At least three distinct, nonzero, finite strike rows and valid spot are required.'],
                       candidates=[], method_version=VERSION)
    if not isinstance(result, dict):
        return unavailable
    spot = result.get('spot')
    rows = result.get('strikes')
    def finite(value):
        return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)
    if not finite(spot) or spot <= 0 or not isinstance(rows, list) or len(rows) > 600:
        return unavailable
    points = []
    for row in rows:
        if not isinstance(row, dict) or not finite(row.get('strike')) or row['strike'] <= 0 or not finite(row.get('gex')):
            return unavailable
        points.append((row['strike'], row['gex']))
    if len(set(k for k, _ in points)) != len(points):
        return unavailable
    points.sort()
    nonzero = [(k, v) for k, v in points if v != 0]
    if len(nonzero) < 3:
        return unavailable
    candidates = []
    signals = []
    # Do not skip conflicting/zero strikes to manufacture a monotone ramp.
    sides = [('Positive', [(k, v) for k, v in points if k > spot], 1),
             ('Negative', sorted([(k, v) for k, v in points if k < spot], reverse=True), -1)]
    for label, side, sign in sides:
        nearest = side[:3]
        if len(nearest) < 3 or any(v * sign <= 0 for _, v in nearest):
            continue
        values = [abs(v) for _, v in nearest]
        direction = ('Forward' if values[0] < values[1] < values[2] else
                     'Backward' if values[0] > values[1] > values[2] else None)
        if direction:
            name = f'{direction} {label} Ramp'
            candidates.append(name)
            signals.append(f'{name}: the three nearest observed strikes on that side have strictly ordered absolute gamma magnitudes moving away from spot.')
    at_spot = next((v for k, v in points if k == spot), None)
    if at_spot is not None and at_spot > 0 and all(at_spot > abs(v) for k, v in points if k != spot):
        candidates.append('Gamma Pin')
        signals.append('Gamma Pin geometry: an exact spot strike has positive gamma larger than every other observed absolute strike value; this is not a price-pinning prediction.')
    if len(candidates) == 1:
        primary = candidates[0]
    elif len(candidates) > 1 or any(v > 0 for _, v in nonzero) and any(v < 0 for _, v in nonzero):
        primary = 'Mixed Gamma'
        signals.append('Multiple or opposing structures remain visible; no single directional interpretation is selected.')
    else:
        primary = 'Positive Gamma' if nonzero[0][1] > 0 else 'Negative Gamma'
        signals.append('Only one sign is present; no public three-step ramp or exact-spot concentration qualifies.')
    return dict(primary=primary, signals=signals, candidates=candidates, method_version=VERSION)
