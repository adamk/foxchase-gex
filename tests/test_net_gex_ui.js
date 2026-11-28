const assert = require("node:assert/strict");
const {model, alignment, signed} = require("../gex_client/static/js/net-gex.js");

const start = Date.parse("2025-06-02T14:00:00Z");
const row = (minutes, net_gex, fields = {}) => ({
  captured_at: new Date(start + minutes * 60_000).toISOString(),
  unit: "shares per $ move", method_version: "synthetic-v1", net_gex, ...fields
});
const now = start + 31 * 60_000;
const live = (data, rows = []) => model(data, rows, "live", now);
const history = [row(0, 14), row(15, -3), row(25, 0), row(40, 700)];
const result = live(row(30, 4), history);
assert.deepEqual(result.changes, [4, 7, -10]);
assert.equal(result.series.length, 4);
assert.equal(signed(result.selected.value), "+4");
assert.equal(signed(-4), "−4");
assert.equal(signed(0), "0");
assert.equal(alignment(result, live(row(30, -2))), "Divergent");
assert.equal(alignment(result, live(row(30, 2))), "Both positive");
assert.equal(alignment(live(row(30, -3)), live(row(30, -2))), "Both negative");
assert.equal(alignment(result, live(row(30, 0))), "At zero");
assert.equal(alignment(result, model(row(30, 2), [], "replay", now)), "Alignment unavailable");
assert.equal(alignment(result, live(row(30, 2, {method_version: "different"}))), "Alignment unavailable");
assert.equal(live(row(0, 1)).stale, true);
assert.equal(live(row(32, 1)).selected, null);
assert.equal(live(row(30, null, {structure: {net_gex: 42}})).selected, null);
assert.equal(live(row(30, undefined, {strikes: [{gex: 42}]})).selected, null);
assert.equal(live(row(30, 1, {unit: "other"})).incompatible, true);
assert.equal(live(row(30, 1, {expiration_date: "2025-06-03"})).selected, null);
assert.equal(live(row(30, 1, {expiration_scope: "all"})).selected, null);
assert.deepEqual(live(row(30, 4), [row(24, 2), row(25, null), row(0, 1)]).changes, [null, null, 3]);
