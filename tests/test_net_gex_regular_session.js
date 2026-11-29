const assert = require("node:assert/strict");
const {sessionChart} = require("../gex_client/static/js/net-gex.js");

for (const [date, open, close] of [
  ["2026-07-01", "13:30", "20:00"],
  ["2026-11-30", "14:30", "21:00"],
  ["2026-11-27", "14:30", "18:00"],
]) {
  const bounds = [open, close].map(clock => Date.parse(date + "T" + clock + ":00Z"));
  const [start, end] = bounds;
  const series = [
    {time: start - 1, value: 1e9},
    {time: start, value: 4},
    {time: end, value: -2},
    {time: end + 1, value: -1e9},
  ];
  const snapshot = JSON.stringify(series);
  assert.deepEqual(sessionChart(series, date), {range: bounds, points: series.slice(1, 3)});
  assert.equal(JSON.stringify(series), snapshot);
}
assert.deepEqual(sessionChart([], undefined), {range: [], points: []});
console.log("NET_GEX_REGULAR_SESSION_PASS");
