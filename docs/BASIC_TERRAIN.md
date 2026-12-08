# Basic open-source terrain classification

Version: `foxchase_basic_terrain_v1`.

This module implements the geometry already illustrated by the public dashboard legend. It is independent of the commercial classifier. It does not copy or attempt parity with proprietary Phase 3–5 rules, named profiles, thresholds, joint-index analysis, Combined Foxchase Read or research-derived interpretations. No private analytical module is imported.

Inputs are one index's observed strike-level signed gamma values and the original, validated spot value. Display rounding is never used for geometry. At least three distinct nonzero finite strike rows and a positive finite spot are required. Duplicate strikes, invalid values, an invalid spot or insufficient observations return `Unavailable`.

Rules are evaluated independently:

- **Forward Positive Ramp:** the three nearest observed strikes strictly above spot all have positive gamma, with absolute magnitudes strictly increasing away from spot.
- **Backward Positive Ramp:** the same positive rows have strictly decreasing magnitudes away from spot.
- **Forward Negative Ramp:** the three nearest observed strikes strictly below spot all have negative gamma, with absolute magnitudes strictly increasing away from spot.
- **Backward Negative Ramp:** the same negative rows have strictly decreasing magnitudes away from spot.
- **Gamma Pin:** an observed strike equals the original spot exactly, has positive gamma, and exceeds the absolute gamma of every other observed strike. This label describes concentration geometry, not a prediction that price will pin.
- **Mixed Gamma:** multiple candidate motifs qualify, or opposing signs remain without one qualifying motif. Candidates and explanations are retained rather than ranked by an invented score.
- **Positive Gamma / Negative Gamma:** all observed nonzero rows have one sign and no motif qualifies.

Three observations are the minimum needed for the public three-step ramp definition, not a fitted concentration threshold. Ties are not strictly ordered. Zero or opposing rows are not skipped to manufacture a ramp. “Nearest observed” does not prove complete or adjacent strike coverage. The source adapter does not establish complete chain coverage or underlying price-event freshness; these limits remain explicit in calculation quality flags.

The return value preserves the public `patterns.primary` and `patterns.signals` presentation contract and adds `candidates` and `method_version`. These are descriptive labels, not probabilities, trade recommendations, dealer transaction estimates or automatic Regime mappings. Subsequent price behavior is not an input. Fresh results can differ from the formerly private calculation service; old archived labels remain unchanged.

Basic calculation arithmetic and its method identifier remain unchanged. Missing gamma is not modeled from ambiguous volatility. Provider and timestamp limitations are not repaired by a geometry label.
