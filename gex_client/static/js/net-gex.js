/* Presentation of calculated API values. */
(() => {
  const UNIT = "shares per $ move";
  const WINDOWS = [5, 15, 30];
  const STALE_MS = 90_000;
  const GAP_MS = 120_000;
  const eastern = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit"
  });
  const clock = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", hour: "numeric", minute: "2-digit", second: "2-digit"
  });
  const axisClock = new Intl.DateTimeFormat("en-GB", {
    timeZone: "America/New_York", hour: "2-digit", minute: "2-digit"
  });

  function sessionDate(time) {
    const parts = Object.fromEntries(eastern.formatToParts(time).map(p => [p.type, p.value]));
    return `${parts.year}-${parts.month}-${parts.day}`;
  }

  function point(data) {
    const timestamp = data?.captured_at ?? data?.updated_at;
    const time = typeof timestamp === "string" && /(?:Z|[+-]\d\d:\d\d)$/.test(timestamp)
      ? Date.parse(timestamp) : NaN;
    if (!Number.isFinite(time)) return null;
    const date = sessionDate(time);
    const value = Object.hasOwn(data, "net_gex") ? data.net_gex : data.structure?.net_gex;
    const method = Object.hasOwn(data, "method_version") ? data.method_version : data.structure?.method_version;
    const compatible = data.unit === UNIT &&
      (data.expiration_date == null || data.expiration_date === date) &&
      (data.expiration_scope == null || (typeof data.expiration_scope === "string" &&
        data.expiration_scope.toLowerCase() === "0dte"));
    return {time, date, value: compatible && data.suspect !== true && Number.isFinite(value) ? value : null,
      method: typeof method === "string" ? method.trim() : "", incompatible: !compatible && data.suspect !== true && Number.isFinite(value)};
  }

  function model(data, history, mode, now = Date.now()) {
    const current = point(data);
    const points = new Map();
    if (current) {
      for (const row of history) {
        const candidate = point(row);
        if (candidate?.date === current.date && candidate.time < current.time) {
          const previous = points.get(candidate.time);
          if (!previous) points.set(candidate.time, candidate);
          else if (previous.value !== candidate.value || previous.method !== candidate.method) {
            points.set(candidate.time, {...candidate, value: null});
          }
        }
      }
      points.set(current.time, current);
    }
    const compatible = p => Boolean(current?.method && p.method === current.method && p.value !== null);
    const series = [...points.values()].sort((a, b) => a.time - b.time);
    const selected = current?.value != null && current.time <= now ? current : null;
    const stale = Boolean(selected && mode === "live" && (now - selected.time > STALE_MS || selected.date !== sessionDate(now)));
    const changes = WINDOWS.map(minutes => {
      if (!selected || stale) return null;
      const target = selected.time - minutes * 60_000;
      const baseline = series.findLast(p => p.time <= target);
      if (!baseline || target - baseline.time > GAP_MS || !compatible(baseline)) return null;
      const difference = selected.value - baseline.value;
      return Number.isFinite(difference) ? difference : null;
    });
    return {selected, stale, mode, changes, incompatible: current?.incompatible,
      series: selected ? series.map(p => ({time: p.time, value: p === current || compatible(p) ? p.value : null})) : []};
  }

  function alignment(a, b) {
    if (!a?.selected || !b?.selected || a.stale || b.stale) return "Alignment unavailable";
    if (a.mode !== b.mode) return "Alignment unavailable";
    const anchor = Math.max(a.selected.time, b.selected.time);
    return classifyPair([a.selected, b.selected], anchor, a.mode).state;
  }

  const palette = {
    "Both positive": ["Aligned Positive", "#27b46e"],
    "Both negative": ["Aligned Negative", "#e04b4b"],
    Divergent: ["Divergent", "#d8bf00"],
    "At zero": ["Neutral", "#aaa"],
    "Alignment unavailable": ["Unavailable", "#888"]
  };

  function classifyPair(pair, anchor, mode) {
    const reason = pair.map((p, i) => {
      const symbol = i === 0 ? "SPX" : "NDX";
      if (!p) return symbol + " has no capture";
      if (p.time > anchor || anchor - p.time > STALE_MS) return symbol + " outside 90-second window";
      if (p.value === null || !p.method) return symbol + " missing or incompatible reading";
      return "";
    }).filter(Boolean).join(" · ");
    if (reason) return {state: "Alignment unavailable", reason};
    const [a, b] = pair;
    if (a.date !== b.date || a.method !== b.method)
      return {state: "Alignment unavailable", reason: "Session or calculation methods differ"};
    if (mode !== "historical" && Math.abs(a.time - b.time) > 60_000)
      return {state: "Alignment unavailable", reason: "Capture skew exceeds 60 seconds"};
    const state = !a.value || !b.value ? "At zero" : Math.sign(a.value) !== Math.sign(b.value)
      ? "Divergent" : a.value > 0 ? "Both positive" : "Both negative";
    return {state, reason: mode === "historical" ? "Recorded captures; simultaneity unverified" : "Paired captures"};
  }

  function timeline(streams, day, mode) {
    const events = new Map();
    streams.forEach((rows, index) => {
      for (const row of rows) {
        const p = point(row);
        if (!p || p.date !== day || p.time > Date.now()) continue;
        if (!events.has(p.time)) events.set(p.time, []);
        const tick = events.get(p.time);
        const prior = tick[index];
        tick[index] = prior && (prior.value !== p.value || prior.method !== p.method)
          ? {...p, value: null} : p;
      }
    });
    const pair = [null, null];
    return [...events.keys()].sort((a, b) => a - b).map(time => {
      events.get(time).forEach((p, index) => { pair[index] = p; });
      return {time, pair: [...pair], ...classifyPair(pair, time, mode)};
    });
  }

  function signed(value) {
    if (!Number.isFinite(value)) return "Unavailable";
    const magnitude = Math.abs(value).toLocaleString("en-US", {maximumFractionDigits: 4});
    if (magnitude === "0" && value !== 0) return (value < 0 ? "−" : "+") + Math.abs(value).toExponential(2);
    return (value < 0 ? "−" : value > 0 ? "+" : "") + magnitude;
  }

  if (typeof module !== "undefined") module.exports = {model, alignment, signed, point, timeline, classifyPair};
  if (typeof document === "undefined") return;

  const views = new Map();
  const live = new Map();
  const graphWork = new WeakMap();
  const element = id => document.getElementById(id);

  function queuePlot(graph, action) {
    const next = (graphWork.get(graph) || Promise.resolve()).catch(() => {}).then(action);
    graphWork.set(graph, next);
    return next;
  }

  function resizeCard(card) {
    for (const graph of card.querySelectorAll(".js-plotly-plot")) {
      queuePlot(graph, () => {
        if (graph.clientWidth && graph._fullLayout) return Plotly.relayout(graph, {autosize: true});
      }).catch(() => {});
    }
  }

  function observeCharts() {
    if (!window.ResizeObserver) return;
    const widths = new WeakMap();
    const observer = new ResizeObserver(entries => {
      for (const {target, contentRect} of entries) {
        if (widths.get(target) === contentRect.width) continue;
        widths.set(target, contentRect.width);
        resizeCard(target);
      }
    });
    document.querySelectorAll(".net-gex-card,.chart-card").forEach(card => observer.observe(card));
  }

  function plot(graph, series) {
    graph.hidden = !series.length;
    if (!series.length) return;
    const x = [], y = [], hovertext = [];
    for (const [index, row] of series.entries()) {
      if (index && row.time - series[index - 1].time > GAP_MS) {
        x.push(row.time - 1);
        y.push(null);
        hovertext.push("");
      }
      x.push(row.time);
      y.push(row.value);
      const color = row.value > 0 ? "#7adba0" : row.value < 0 ? "#ff9a9a" : "#f1f3f4";
      hovertext.push(row.value === null ? "" : `${clock.format(row.time)} ET<br><span style="color:${color}">${signed(row.value)}</span>`);
    }
    const first = x[0], last = x.at(-1);
    const ticks = first === last ? [first] : [first, Math.round((first + last) / 2), last];
    queuePlot(graph, () => {
      if (graph.hidden) return;
      return Plotly.react(graph, [{
        type: "scatter", mode: "lines+markers", x, y, connectgaps: false,
        line: {color: "#d8a900", width: 2}, marker: {size: 3},
        hovertext,
        hovertemplate: "%{hovertext}<extra></extra>"
      }], {
        hovermode: "closest",
        hoverlabel: {bgcolor: "#202124", bordercolor: "#555962", font: {color: "#f1f3f4", size: 12}},
        autosize: true, height: 190, margin: {l: 55, r: 24, b: 40, t: 10},
        paper_bgcolor: "#212121", plot_bgcolor: "#212121", font: {color: "#eee", size: 11},
        xaxis: {tickmode: "array", tickvals: ticks, ticktext: ticks.map(t => axisClock.format(t)), title: "Time (ET)"},
        yaxis: {rangemode: "tozero", zeroline: true, gridcolor: "#383838"},
        shapes: [{type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: {color: "#aaa", dash: "dot"}}]
      }, {displayModeBar: false, responsive: true});
    }).catch(() => {});
  }

  function render(symbol, draw = true) {
    const panel = views.get(symbol);
    const result = model(panel?.data, panel?.history || [], panel?.mode || "live");
    const chosen = result.selected;
    const polarity = chosen && (chosen.value > 0 ? "Positive gamma" : chosen.value < 0 ? "Negative gamma" : "Zero gamma");
    element(`net-value-${symbol}`).textContent = signed(chosen?.value);
    element(`net-unit-${symbol}`).textContent = chosen ? UNIT : "";
    const state = chosen
      ? [result.stale ? "Stale capture" : panel.label, polarity, clock.format(chosen.time) + " ET"].join(" · ")
      : result.incompatible ? "Incompatible units or expiration" : "Net GEX unavailable";
    element(`net-status-${symbol}`).textContent = state;
    element(`net-source-${symbol}`).textContent = chosen ? panel.source : "";
    for (const [index, minutes] of WINDOWS.entries()) {
      element(`net-change-${symbol}-${minutes}`).textContent = signed(result.changes[index]);
    }
    if (draw && window.Plotly) plot(element(`net-plot-${symbol}`), result.series);
    return result;
  }

  function update(symbol, data, points, mode) {
    selectedSymbol = symbol;
    const observed = point(data);
    const prior = live.get(symbol) || [];
    if (mode === "live" && observed && observed.time <= Date.now()) {
      live.set(symbol, [...prior.filter(row => {
        const previous = point(row);
        return previous.date === observed.date && previous.time !== observed.time;
      }), data].slice(-1000));
    }
    const history = mode === "live" && !points.length ? live.get(symbol) || [] : points;
    const recorded = data?._replay?.recomputed === false;
    const source = recorded ? "Stored result · archive hash verified"
      : mode === "historical" ? "Stored archive result" : "Calculated API result";
    views.set(symbol, {data, history, mode, source,
      label: mode === "historical" ? "Historical" : mode === "replay" ? "Replay" : "Live"});
    render(symbol);
    refreshAlignment();
  }

  function clearLive(symbol) {
    live.delete(symbol);
    views.set(symbol, {data: null, history: [], mode: "live", source: "", label: "Live"});
    render(symbol);
    refreshAlignment();
  }

  let selectedSymbol;
  let cached = {};
  function refreshAlignment() {
    const panels = ["SPX", "NDX"].map(symbol => views.get(symbol));
    const selected = panels.map(panel => point(panel?.data));
    const status = element("net-gex-alignment");
    const graph = element("net-alignment-timeline");
    let result = {state: "Alignment unavailable", reason: "Select matching sessions and modes"};
    const valid = selected.every(Boolean) && selected[0].date === selected[1].date &&
      panels[0].mode === panels[1].mode;
    if (graph) graph.hidden = !valid;
    if (valid) {
      const mode = panels[0].mode;
      const anchor = mode === "live" ? Date.now() : selected[selectedSymbol === "NDX" ? 1 : 0].time;
      if (cached.a !== panels[0] || cached.b !== panels[1]) {
        cached = {a: panels[0], b: panels[1], rows: timeline(
          panels.map(p => [...p.history, p.data]), selected[0].date, mode)};
      }
      const rows = cached.rows;
      const current = rows.findLast(r => r.time <= anchor);
      if (current) result = classifyPair(current.pair, anchor, mode);
      if (graph && window.Plotly && rows.length && cached.marker !== current?.time) {
        cached.marker = current?.time;
        const times = rows.map(r => r.time);
        const ends = [...new Set([times[0], times.at(-1)])];
        const tooltip = r => {
          const captures = r.pair.map((p,i) => (i ? "NDX " : "SPX ") + (p ?
            signed(p.value) + " · " + clock.format(p.time) + " ET · age " + (r.time-p.time)/1000 + " s" : "missing"));
          const skew = r.pair.every(Boolean) ? " · skew " + Math.abs(r.pair[0].time-r.pair[1].time)/1000 + " s" : "";
          return [clock.format(r.time) + " ET · " + palette[r.state][0], ...captures, r.reason + skew].join("<br>");
        };
        queuePlot(graph, () => Plotly.react(graph, [{
          x: times, y: times.map(() => 0), mode: "markers", type: "scatter",
          marker: {size: 5, color: rows.map(r => palette[r.state][1]),
            symbol: rows.map(r => r.state === "At zero" ? "circle-open" : "circle")},
          hovertext: rows.map(tooltip), hovertemplate: "%{hovertext}<extra></extra>"
        }], {height: 65, margin: {l: 38,r: 38,t: 4,b: 22}, paper_bgcolor: "transparent",
          plot_bgcolor: "transparent", font: {color: "#aaa"}, showlegend: false,
          xaxis: {fixedrange: true, tickvals: ends, ticktext: ends.map(t => axisClock.format(t)+" ET")},
          yaxis: {visible: false, fixedrange: true, range: [-1,1]},
          shapes: current ? [{type:"line", x0:current.time,x1:current.time,y0:-0.8,y1:0.8,line:{color:"#ddd",width:1}}] : []
        }, {displayModeBar:false,responsive:true})).catch(() => {});
      }
    }
    status.textContent = palette[result.state][0];
    status.setAttribute("data-alignment", palette[result.state][0]);
    status.title = result.reason;
  }

  observeCharts();
  setInterval(() => {
    for (const symbol of views.keys()) render(symbol, false);
    refreshAlignment();
  }, 15_000);
  window.GEXNetGex = {update, clearLive, queuePlot};
})();
