/* Presentation of calculated API values. */
(() => {
  const UNIT = "shares per $ move";
  const WINDOWS = [5, 15, 30];
  const STALE_MS = 90_000;
  const GAP_MS = 120_000;
  // Scheduled U.S. cash-market 13:00 ET closes through 2028.
  const EARLY_CLOSES = new Set([
    "2023-07-03", "2023-11-24",
    "2024-07-03", "2024-11-29", "2024-12-24",
    "2025-07-03", "2025-11-28", "2025-12-24",
    "2026-11-27", "2026-12-24",
    "2027-11-26",
    "2028-07-03", "2028-11-24"
  ]);
  const easternOffset = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", timeZoneName: "longOffset"
  });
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

  function sessionChart(series, date) {
    if (!date) return {points: [], range: []};
    const midday = Date.parse(`${date}T16:00:00Z`);
    const offset = easternOffset.formatToParts(midday).find(p => p.type === "timeZoneName").value.slice(3);
    const close = EARLY_CLOSES.has(date) ? "13:00" : "16:00";
    const range = [Date.parse(`${date}T09:30:00${offset}`), Date.parse(`${date}T${close}:00${offset}`)];
    return {range, points: series.filter(p => p.time >= range[0] && p.time <= range[1])};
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
    return {time, date, value: compatible && Number.isFinite(value) ? value : null,
      method: typeof method === "string" ? method.trim() : "", incompatible: !compatible && Number.isFinite(value)};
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
    if (a.mode !== b.mode || a.selected.date !== b.selected.date || Math.abs(a.selected.time - b.selected.time) > 60_000 ||
        !a.selected.method || a.selected.method !== b.selected.method) return "Alignment unavailable";
    const signs = [Math.sign(a.selected.value), Math.sign(b.selected.value)];
    if (signs.includes(0)) return "At zero";
    if (signs[0] !== signs[1]) return "Divergent";
    return signs[0] > 0 ? "Both positive" : "Both negative";
  }

  function signed(value) {
    if (!Number.isFinite(value)) return "Unavailable";
    const magnitude = Math.abs(value).toLocaleString("en-US", {maximumFractionDigits: 4});
    if (magnitude === "0" && value !== 0) return (value < 0 ? "−" : "+") + Math.abs(value).toExponential(2);
    return (value < 0 ? "−" : value > 0 ? "+" : "") + magnitude;
  }

  if (typeof module !== "undefined") module.exports = {model, alignment, signed, point, sessionChart};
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

  function plot(graph, {points: series, range}) {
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
    const [first, last] = range;
    const ticks = [first, (first + last) / 2, last];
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
        xaxis: {range, tickmode: "array", tickvals: ticks, ticktext: ticks.map(t => axisClock.format(t)), title: "Time (ET)"},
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
    if (draw && window.Plotly) plot(element(`net-plot-${symbol}`), sessionChart(result.series, chosen?.date));
    return result;
  }

  function update(symbol, data, points, mode) {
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

  function refreshAlignment() {
    const models = ["SPX", "NDX"].map(symbol => render(symbol, false));
    element("net-gex-alignment").textContent = alignment(...models);
  }

  observeCharts();
  setInterval(refreshAlignment, 15_000);
  window.GEXNetGex = {update, queuePlot};
})();
