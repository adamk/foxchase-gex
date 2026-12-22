const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {model} = require("../gex_client/static/js/net-gex.js");

class Element {
  constructor(id) {
    this.id = id;
    this.hidden = false;
    this.disabled = false;
    this.value = id.startsWith("history-session-") ? "" : "0";
    this.max = "0";
    this.textContent = "";
    this.handlers = {};
  }
  addEventListener(name, fn) { (this.handlers[name] ||= []).push(fn); }
  setAttribute() {}
  fire(name) { for (const fn of this.handlers[name] || []) fn({currentTarget: this}); }
}

const symbols = ["SPX", "NDX"];
const start = Date.parse("2025-06-02T13:30:15Z");
const current = start + 32 * 60_000 + 5000;
const day = "2025-06-02";
const minutes = [0, 1, 16, 26, 31, 32];
const rows = Object.fromEntries(symbols.map((symbol, offset) => [symbol, minutes.map((minute, index) => ({
  cursor: index + 1,
  captured_at: new Date(start + minute * 60_000 + offset * 1000).toISOString(),
  unit: "shares per $ move", method_version: "synthetic-v1", net_gex: index - 2
}))]));
const elements = new Map();
const byId = id => {
  if (!elements.has(id)) elements.set(id, new Element(id));
  return elements.get(id);
};
const queries = [];
const rendered = new Map();
let added = false;
let timelineStatus = 200;
const window = {GEXNetGex: {
  update(symbol, data, points, mode) {
    const result = model(data, points, mode, current);
    const plotted = result.series.filter(point => point.value !== null);
    rendered.set(symbol, {data, mode, result, plotted});
  }
}};
class Clock extends Date {
  static now() { return current; }
}
const context = vm.createContext({
  window, Date: Clock, Intl, setTimeout, clearTimeout, setInterval() {},
  async fetch(url, options) {
    assert.equal(options.cache, "no-store");
    assert.equal(options.credentials, "same-origin");
    const parsed = new URL(url, "http://localhost");
    const symbol = parsed.pathname.split("/")[3];
    if (parsed.pathname.endsWith("/timeline")) {
      const after = parsed.searchParams.get("after");
      queries.push({symbol, after});
      if (timelineStatus !== 200) return {ok: false, status: timelineStatus,
        json: async () => ({error: timelineStatus === 401 ? "operator authentication required" : "temporary unavailable"})};
      const visible = added ? rows[symbol] : rows[symbol].slice(0, -1);
      return {ok: true, json: async () => ({
        symbol, session_date: day, points: visible.filter(point => point.cursor > Number(after || 0))
      })};
    }
    const point = rows[symbol].find(row => row.captured_at === parsed.searchParams.get("captured_at"));
    assert.ok(point);
    // Archived capture provenance does not select the historical-date view.
    return {ok: true, json: async () => ({
      ...point, display_symbol: symbol, historical: true, historical_date: day, replay: true
    })};
  }
});
const load = name => vm.runInContext(fs.readFileSync(path.join(__dirname, "../gex_client/static/js", name), "utf8"), context);
load("app.js");
context.document = {getElementById: byId, addEventListener() {}};
const captureNetGex = window.GEXNetGex;
load("net-gex.js");
const liveNetGex = window.GEXNetGex;
const updateNetGex = liveNetGex.update;
const clearLiveNetGex = liveNetGex.clearLive;
liveNetGex.update = (...args) => {
  captureNetGex.update(...args);
  updateNetGex(...args);
};
liveNetGex.clearLive = symbol => {
  rendered.delete(symbol);
  clearLiveNetGex(symbol);
};
vm.runInContext("renderClassification = () => {}; renderChart = () => {}; showChartError = () => {};", context);
load("live-replay.js");

const tick = () => new Promise(resolve => setTimeout(resolve, 0));
const debounce = () => new Promise(resolve => setTimeout(resolve, 75));

(async () => {
  await tick();
  for (const symbol of symbols) {
    const sample = rendered.get(symbol);
    assert.equal(queries.find(query => query.symbol === symbol).after, null);
    assert.equal(sample.mode, "live");
    assert.equal(sample.data.captured_at, rows[symbol].at(-2).captured_at);
    assert.equal(sample.plotted.length, rows[symbol].length - 1);
    assert.equal(sample.plotted[0].time, Date.parse(rows[symbol][0].captured_at));
    assert.ok(sample.result.changes.every(Number.isFinite));
  }

  added = true;
  await window.GEXLiveReplay.refreshAll();
  for (const symbol of symbols) {
    const sample = rendered.get(symbol);
    assert.equal(queries.filter(query => query.symbol === symbol).at(-1).after, "5");
    assert.equal(sample.plotted.length, rows[symbol].length);
    assert.equal(sample.plotted[0].time, Date.parse(rows[symbol][0].captured_at));
    assert.equal(sample.data.captured_at, rows[symbol].at(-1).captured_at);
    assert.ok(sample.result.changes.every(Number.isFinite));
  }
  await window.GEXLiveReplay.refreshAll();
  for (const symbol of symbols) {
    assert.equal(queries.filter(query => query.symbol === symbol).at(-1).after, "6");
    assert.equal(rendered.get(symbol).plotted.length, rows[symbol].length);
  }

  // Auth expiry must retain the validated trail and prevent the latest-snapshot
  // fallback from replacing it with a single point. A later authenticated poll recovers.
  timelineStatus = 401;
  await window.GEXLiveReplay.refreshAll();
  for (const symbol of symbols) {
    assert.equal(window.GEXLiveReplay.ownsChart(symbol), true);
    assert.equal(window.GEXLiveReplay.states[symbol].points.length, rows[symbol].length);
    assert.equal(window.GEXLiveReplay.states[symbol].authRequired, true);
  }
  timelineStatus = 200;
  await window.GEXLiveReplay.refreshAll(true);
  for (const symbol of symbols) {
    assert.equal(window.GEXLiveReplay.states[symbol].authRequired, false);
    assert.equal(window.GEXLiveReplay.states[symbol].points.length, rows[symbol].length);
  }
  timelineStatus = 503;
  await window.GEXLiveReplay.refreshAll();
  for (const symbol of symbols) {
    assert.equal(window.GEXLiveReplay.states[symbol].points.length, rows[symbol].length);
    assert.equal(window.GEXLiveReplay.ownsChart(symbol), true);
  }
  timelineStatus = 200;
  await window.GEXLiveReplay.refreshAll(true);

  // On a fresh page with no validated points, 401 still reserves the chart for
  // replay recovery instead of allowing a latest-snapshot dot to replace history.
  for (const symbol of symbols) window.GEXLiveReplay.states[symbol].reset(null);
  timelineStatus = 401;
  await window.GEXLiveReplay.refreshAll(true);
  for (const symbol of symbols) {
    assert.equal(window.GEXLiveReplay.states[symbol].points.length, 0);
    assert.equal(window.GEXLiveReplay.states[symbol].authRequired, true);
    assert.equal(window.GEXLiveReplay.ownsChart(symbol), true);
    assert.equal(rendered.has(symbol), false);
    assert.equal(byId(`net-status-${symbol}`).textContent, "Net GEX unavailable");
  }
  timelineStatus = 200;
  await window.GEXLiveReplay.refreshAll(true);
  for (const symbol of symbols) {
    assert.equal(window.GEXLiveReplay.states[symbol].points.length, rows[symbol].length);
    assert.equal(window.GEXLiveReplay.states[symbol].authRequired, false);
  }

  const slider = byId("live-replay-time-SPX");
  slider.value = "0";
  slider.fire("input");
  await debounce();
  assert.equal(rendered.get("SPX").mode, "replay");
  assert.equal(rendered.get("SPX").data.captured_at, rows.SPX[0].captured_at);
  byId("live-replay-live-SPX").fire("click");
  await tick();
  assert.equal(rendered.get("SPX").mode, "live");
  assert.equal(rendered.get("SPX").data.captured_at, rows.SPX.at(-1).captured_at);

  const host = window.GEXReplayHost;
  for (const symbol of symbols) {
    byId("history-session-" + symbol).value = "2025-05-30";
    window.GEXLiveReplay.syncSymbol(symbol);
    assert.equal(byId("live-replay-" + symbol).hidden, true);
    const state = host.chartStates[symbol];
    state.historyTimeline = rows[symbol].slice(0, 2).map(row => ({
      ...row, captured_at: row.captured_at.replace(day, "2025-05-30")
    }));
    host.renderResult({...state.historyTimeline[1], historical_date: "2025-05-30"}, state, true);
    const sample = rendered.get(symbol);
    assert.equal(sample.mode, "historical");
    assert.equal(sample.plotted.length, 2);
    assert.equal(sample.plotted[0].time, Date.parse(state.historyTimeline[0].captured_at));
  }
  console.log("LIVE_REPLAY_UI_PASS");
})().catch(error => { console.error(error); process.exitCode = 1; });

// Collector-only live charts expire even when the next refresh never returns.
{
  const nodes = new Map();
  const timers = new Map();
  const get = id => {
    if (!nodes.has(id)) nodes.set(id, {
      value: "", classList: {add() {}, remove() {}}
    });
    return nodes.get(id);
  };
  const scope = {
    window: {}, Plotly: {react() {}}, setInterval() {},
    setTimeout(fn, ms) { timers.set(fn, ms); return fn; },
    clearTimeout(id) { timers.delete(id); }
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../gex_client/static/js/app.js"), "utf8"), scope);
  scope.document = {getElementById: get};
  const app = scope.window.GEXReplayHost;
  const state = app.chartStates.SPX;
  const frame = {spot: 6800, strikes: [{strike: 6800, gex: 1}],
    captured_at: new Date().toISOString(), collector_snapshot: true,
    client_cache_age_seconds: 110};
  app.renderResult(frame, state);
  assert.equal(timers.get(state.collectorExpiry), 10000);
  state.collectorExpiry();
  assert.equal(state.data, null);
  assert.equal(get("gexChart-SPX").hidden, true);
  app.renderResult(frame, state);
  assert.equal(get("gexChart-SPX").hidden, false);
  const stale = state.collectorExpiry;
  app.renderResult({spot: 6800, strikes: [], historical_date: day}, state, true);
  assert.equal(timers.has(stale), false);
  assert.equal(state.historical, true);
}
