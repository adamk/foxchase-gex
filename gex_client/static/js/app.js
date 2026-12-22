/* Shared authorization presentation; token ownership belongs to the backend. */
const GexAuthorization = (() => {
  function view(status, now = Date.now()) {
    const deadline = Date.parse(status.next_reauth_due_at || "");
    const valid = Number.isFinite(deadline);
    const remaining = valid ? Math.max(0, Math.ceil(Number.isFinite(status._remaining) ? status._remaining : (deadline - now) / 1000)) : null;
    const required = status.reauth_required === true || status.state === "reauth_required" || (valid && remaining === 0);
    const tier = required ? "required" : !valid ? "unknown" : remaining <= 86400 ? "24h" : remaining <= 259200 ? "72h" : "healthy";
    const time = remaining === null ? "Time remaining unavailable" : `${Math.floor(remaining/86400)}d ${Math.floor(remaining%86400/3600)}h ${Math.floor(remaining%3600/60)}m ${remaining%60}s remaining`;
    return {tier, text: `Schwab Authorization · ${required ? "Reauthorization required" : status.reauthorization_pending ? "Authorization pending" : tier === "healthy" ? "Authorized" : tier === "unknown" ? "Status unknown" : tier === "24h" ? "Reauthorize within 24 hours" : "Reauthorize within 72 hours"} · ${valid ? "Deadline " + new Date(deadline).toISOString() : "Deadline unavailable"} · ${time}`};
  }
  let status = null;
  let received = 0;
  function render() {
    if (!status) return;
    const label = document.getElementById("operator-auth-label");
    const action = document.getElementById("operator-reauthorize-link");
    if (!label || !action) return;
    const state = view({...status, _remaining: typeof status.remaining_seconds === "number" ? Math.max(0, status.remaining_seconds - (performance.now() - received) / 1000) : undefined});
    label.textContent = state.text;
    action.dataset.authState = state.tier === "healthy" ? "healthy" : "reauth_required";
    label.dataset.warningTier = state.tier;
    if (label.style) label.style.color = state.tier === "required" ? "#ff7777" : ["72h", "24h"].includes(state.tier) ? "#f5c76b" : "";
  }
  if (typeof window !== "undefined") setInterval(render, 1000);
  return {view, update(value) { status = value; received = performance.now(); render(); }};
})();

const COLLECTOR_ONLY = typeof document !== "undefined" && document.body?.dataset?.collectorOnly === "true";
const SYNTHETIC_DATA = typeof document !== "undefined" && document.body?.dataset?.synthetic === "true";
const CHART_SYMBOLS = ["NDX", "SPX"];
const SCALE_STORAGE_KEY = "foxchase-gex-scale";
// The API's chart values are raw "shares per $ move", not millions.
// Keep presets in that same unit so a fixed range has no hidden conversion.
const SCALE_OPTIONS = Object.freeze({
  NDX: Object.freeze([25, 35, 75, 100, 200, 300, 400, 500, 1000]),
  SPX: Object.freeze([5, 10, 25, 50, 75, 100, 200, 300])
});
const GEX_BAR_GAP = 0.08;
const GEX_LABEL_SPACING_PX = 30;
const CLASSIFICATION_TONE_CLASSES = Object.freeze({
  "gamma pin": "chart-classification--gamma-pin",
  "mixed gamma": "chart-classification--mixed",
  "forward positive ramp": "chart-classification--positive",
  "backward positive ramp": "chart-classification--positive",
  "forward negative ramp": "chart-classification--negative",
  "backward negative ramp": "chart-classification--negative"
});
const CLASSIFICATION_CLASSES = Object.freeze([
  "chart-classification--neutral",
  ...new Set(Object.values(CLASSIFICATION_TONE_CLASSES))
]);

const $ = id => document.getElementById(id);
let sessionId = "";

function readScale(symbol) {
  try {
    const stored = localStorage.getItem(`${SCALE_STORAGE_KEY}-${symbol}`);
    if (stored === "auto") return stored;
    if (SCALE_OPTIONS[symbol].some(value => String(value) === stored)) return stored;
  } catch (_) {
    // Storage can be unavailable in privacy-restricted browser contexts.
  }
  return "auto";
}

function saveScale(symbol, value) {
  try {
    localStorage.setItem(`${SCALE_STORAGE_KEY}-${symbol}`, value);
  } catch (_) {
    // The control still works for the current page when storage is unavailable.
  }
}

function finiteGexValues(data) {
  return (Array.isArray(data?.strikes) ? data.strikes : [])
    .map(row => Number(row.gex))
    .filter(Number.isFinite)
    .map(Math.abs);
}

function resolveScaleRange(data, state) {
  const selected = state?.scale ?? "auto";
  if (selected !== "auto") {
    const magnitude = Number(selected);
    if (Number.isFinite(magnitude) && magnitude > 0) return [-magnitude, magnitude];
  }

  const values = finiteGexValues(data);
  const maximum = Math.max(1, ...values);
  const target = maximum * 1.2;
  const prior = Number(state?.autoEdge);

  // Hold a stable auto range for modest refresh-to-refresh movement, but always
  // expand immediately when a new bar would otherwise lose its padding.
  const edge = Number.isFinite(prior) && target >= prior * 0.8 && target <= prior * 1.2
    ? prior
    : target;
  if (state) state.autoEdge = edge;
  return [-edge, edge];
}

function formatStrikeTick(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "";
  return number.toLocaleString("en-US", {
    maximumFractionDigits: Number.isInteger(number) ? 0 : 2
  });
}

function selectReadableTicks(strikes, chartHeight) {
  const values = (Array.isArray(strikes) ? strikes : [])
    .map(Number)
    .filter(Number.isFinite);
  if (!values.length) return {values: [], labels: [], step: 1};

  const measuredHeight = Number(chartHeight);
  const usableHeight = Number.isFinite(measuredHeight) && measuredHeight > 0
    ? Math.max(240, measuredHeight)
    : 620;
  const maxLabels = Math.max(2, Math.floor(usableHeight / GEX_LABEL_SPACING_PX));
  const step = Math.max(1, Math.ceil(values.length / maxLabels));
  const indices = [];

  for (let index = 0; index < values.length; index += step) indices.push(index);
  if (indices[indices.length - 1] !== values.length - 1) {
    indices.push(values.length - 1);
  }

  return {
    values: indices.map(index => values[index]),
    labels: indices.map(index => formatStrikeTick(values[index])),
    step
  };
}

function chartHeightPixels() {
  const chart = $("gexChart");
  const directHeight = Number(chart?.clientHeight);
  if (Number.isFinite(directHeight) && directHeight > 0) return directHeight;

  const measuredHeight = Number(chart?.getBoundingClientRect?.().height);
  if (Number.isFinite(measuredHeight) && measuredHeight > 0) return measuredHeight;

  const card = chart?.closest?.(".chart-card");
  const cardHeight = Number(card?.clientHeight);
  if (Number.isFinite(cardHeight) && cardHeight > 0) return Math.max(240, cardHeight - 138);

  return 620;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, character => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;"
  })[character]);
}

function showError(message = "") {
  const box = $("error");
  box.textContent = message;
  box.hidden = !message;
}

function showChartError(state, message = "") {
  const box = $(`chart-error-${state.symbol}`);
  box.textContent = message;
  box.hidden = !message;
}

function clearClassification(symbol) {
  const badge = $(`classification-${symbol}`);
  if (!badge) return;
  badge.textContent = "";
  badge.hidden = true;
  badge.classList.remove(...CLASSIFICATION_CLASSES);
  badge.classList.add("chart-classification--neutral");
}

function classificationToneClass(primary) {
  const key = typeof primary === "string" ? primary.trim().toLowerCase() : "";
  return CLASSIFICATION_TONE_CLASSES[key] || "chart-classification--neutral";
}

function renderClassification(data, state) {
  clearClassification(state.symbol);
  const badge = $(`classification-${state.symbol}`);
  const primary = typeof data?.patterns?.primary === "string"
    ? data.patterns.primary.trim()
    : "";
  if (!badge || !primary) return;
  badge.textContent = primary;
  badge.classList.remove("chart-classification--neutral");
  badge.classList.add(classificationToneClass(primary));
  badge.hidden = false;
}

function renderChart(data, state) {
  const rows = (Array.isArray(data.strikes) ? data.strikes : [])
    .filter(row => Number.isFinite(Number(row.strike)) && Number.isFinite(Number(row.gex)))
    .sort((a, b) => Number(a.strike) - Number(b.strike));
  const strikes = rows.map(row => Number(row.strike));
  const positive = rows.map(row => Number(row.gex) > 0 ? Number(row.gex) : 0);
  const negative = rows.map(row => Number(row.gex) < 0 ? Number(row.gex) : 0);
  const range = resolveScaleRange({strikes: rows}, state);
  const tickSelection = selectReadableTicks(strikes, chartHeightPixels());
  const spot = Number(data.spot);

  const traces = [
    {
      type: "bar", orientation: "h", y: strikes, x: negative,
      marker: {color: "rgb(225, 0, 0)", line: {color: "rgba(255,255,255,.08)", width: .5}},
      hovertemplate: "Strike %{y}<br>GEX %{x:.2f}<extra></extra>"
    },
    {
      type: "bar", orientation: "h", y: strikes, x: positive,
      marker: {color: "rgb(0, 155, 90)", line: {color: "rgba(255,255,255,.08)", width: .5}},
      hovertemplate: "Strike %{y}<br>GEX %{x:.2f}<extra></extra>"
    }
  ];
  const shapes = [];
  const annotations = [];
  if (Number.isFinite(spot)) {
    shapes.push({
      type: "line", xref: "x", yref: "y",
      x0: range[0], x1: range[1], y0: spot, y1: spot,
      line: {color: "#d8bf00", width: 1, dash: "dot"}
    });
    annotations.push({
      xref: "x", yref: "y", x: range[1], y: spot,
      text: spot.toFixed(2), showarrow: false,
      xanchor: "right", yanchor: "bottom", font: {color: "#d8bf00", size: 12}
    });
  }
  const layout = {
    paper_bgcolor: "#2b2b2b", plot_bgcolor: "#2b2b2b",
    font: {color: "#e8e8e8", size: 12},
    autosize: true,
    margin: {l: 62, r: 24, t: 18, b: 34},
    barmode: "overlay", bargap: GEX_BAR_GAP, showlegend: false,
    xaxis: {
      range, autorange: false, zeroline: true, zerolinecolor: "#777", zerolinewidth: 1,
      gridcolor: "#3d3d3d", tickfont: {color: "#f0f0f0", size: 10}
    },
    yaxis: {
      tickmode: "array", tickvals: tickSelection.values, ticktext: tickSelection.labels,
      separatethousands: false,
      gridcolor: "#303030", tickfont: {color: "#f0f0f0", size: 10}
    },
    shapes,
    annotations
  };
  const id = `gexChart-${state.symbol}`;
  const plot = () => Plotly.react(id, traces, layout, {displayModeBar: false, responsive: true});
  if (typeof window !== "undefined" && window.GEXNetGex) {
    window.GEXNetGex.queuePlot($(id), plot).catch(() => showChartError(state, "Strike chart unavailable"));
  } else {
    plot();
  }
}

function formatHistoricalTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", hour: "numeric", minute: "2-digit", second: "2-digit"
  }).format(date);
}

function formatAge(value) {
  const stamp = new Date(value);
  if (Number.isNaN(stamp.getTime())) return "age unavailable";
  const seconds = Math.max(0, Math.round((Date.now() - stamp.getTime()) / 1000));
  if (seconds < 60) return `${seconds}s old`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m old`;
  return `${Math.floor(minutes / 60)}h old`;
}

function setGlobalStatus(text) {
  $("updated").textContent = text;
}

function chartSessionId(symbol) {
  return `${sessionId}-${symbol.toLowerCase()}`;
}

function updateNetGex(state, data = null, points = [], mode = "live") {
  if (typeof window !== "undefined") window.GEXNetGex?.update(state.symbol, data, points, mode);
}

function renderResult(data, state, historical = false, replay = null) {
  clearTimeout(state.collectorExpiry);
  const chart = $(`gexChart-${state.symbol}`);
  if (chart) chart.hidden = false;
  state.collectorUnavailable = false;
  state.data = data;
  state.historical = historical;
  renderClassification(data, state);
  renderChart(data, state);
  updateNetGex(state, data, historical ? state.historyTimeline : replay?.points || [],
    historical ? "historical" : replay?.mode || "live");
  const stamp = data.captured_at || data.updated_at;
  const time = formatHistoricalTime(stamp);
  if (historical) {
    $(`chart-status-${state.symbol}`).textContent =
      `${state.symbol} historical · ${data.historical_date} · ${time || "time unavailable"} ET`;
    $(`chart-mode-${state.symbol}`).textContent = "historical · local archive";
  } else {
    $(`chart-status-${state.symbol}`).textContent =
      `${state.symbol} updated ${time || "time unavailable"} ET · ${formatAge(stamp)}`;
    $(`chart-mode-${state.symbol}`).textContent = SYNTHETIC_DATA ? "synthetic · local" :
      data.collector_snapshot ? "collector · local" : "live · local";
    if (data.collector_snapshot) {
      const remaining = 120000 - Math.max(Date.now() - Date.parse(stamp), data.client_cache_age_seconds * 1000);
      state.collectorExpiry = setTimeout(() => {
        if (state.data === data && !state.historical) {
          clearCollectorChart(state);
          showChartError(state, "Fresh collector data unavailable.");
        }
      }, Math.max(0, remaining));
    }
  }
  $(`expiration-${state.symbol}`).textContent =
    `expiration · ${data.expiration_date || "—"}`;
  $(`unit-${state.symbol}`).textContent = data.unit || "shares per $ move";
  showChartError(state);
}

function clearCollectorChart(state) {
  clearTimeout(state.collectorExpiry);
  state.data = null;
  state.collectorUnavailable = true;
  const chart = $(`gexChart-${state.symbol}`);
  if (chart) chart.hidden = true;
  clearClassification(state.symbol);
  updateNetGex(state);
  $(`chart-mode-${state.symbol}`).textContent = "collector · unavailable";
  $(`chart-status-${state.symbol}`).textContent = "waiting for fresh data";
  updateGlobalStatus();
}

function updateGlobalStatus() {
  if (CHART_SYMBOLS.some(symbol => chartStates[symbol].collectorUnavailable)) {
    setGlobalStatus("waiting for fresh collector data");
    return;
  }
  const historical = CHART_SYMBOLS.filter(symbol => chartStates[symbol].historical);
  setGlobalStatus(historical.length
    ? `${historical.length} chart${historical.length === 1 ? "" : "s"} showing local history`
    : SYNTHETIC_DATA ? "synthetic · NDX + SPX · illustrative data" :
      COLLECTOR_ONLY ? "NDX + SPX · local collector" : "live · NDX + SPX · local Schwab data");
}

async function loadGex(state) {
  if (typeof window !== "undefined" && window.GEXLiveReplay?.ownsChart(state.symbol)) return;
  if (state.loadInFlight) return;
  state.loadInFlight = true;
  const epoch = state.historyEpoch;
  $(`chart-status-${state.symbol}`).textContent =
    COLLECTOR_ONLY ? `reading ${state.symbol} from collector…` : `loading ${state.symbol} from local Schwab connection…`;
  showChartError(state);
  try {
    const response = await fetch(`/api/gex/${state.symbol}`, {
      headers: {"X-GEX-Session": chartSessionId(state.symbol)}, cache: "no-store"
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "GEX request failed");
    if (epoch === state.historyEpoch && !$(`history-session-${state.symbol}`)?.value &&
        !(typeof window !== "undefined" && window.GEXLiveReplay?.ownsChart(state.symbol)))
      renderResult(data, state, false, COLLECTOR_ONLY ?
        {mode: "live", points: window.GEXLiveReplay?.states[state.symbol]?.points || []} : null);
  } catch (error) {
    if (epoch !== state.historyEpoch || $(`history-session-${state.symbol}`)?.value ||
        (typeof window !== "undefined" && window.GEXLiveReplay?.ownsChart(state.symbol))) return;
    if (COLLECTOR_ONLY || state.data?.collector_snapshot) {
      clearCollectorChart(state);
      showChartError(state, error.message);
      return;
    }
    updateNetGex(state);
    clearClassification(state.symbol);
    showChartError(state, error.message);
    $(`chart-status-${state.symbol}`).textContent = "not connected";
  } finally {
    state.loadInFlight = false;
  }
}

async function refreshLiveState(state) {
  if (typeof window !== "undefined" && window.GEXLiveReplay) {
    await window.GEXLiveReplay.refreshSymbol(state.symbol);
    if (window.GEXLiveReplay.ownsChart(state.symbol)) return;
  }
  await loadGex(state);
}

async function loadHistorySessions(state) {
  const picker = $(`history-session-${state.symbol}`);
  const selected = picker.value;
  try {
    const response = await fetch(`/api/history/${state.symbol}/sessions`, {cache: "no-store"});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "history lookup failed");
    const sessions = data.sessions || [];
    picker.innerHTML = `<option value="">live</option>` + sessions.map(session =>
      `<option value="${escapeHtml(session.date)}">${escapeHtml(session.date)} · ${session.captures} snapshots</option>`
    ).join("") + (sessions.length ? "" : `<option value="" disabled>no archived sessions yet</option>`);
    picker.value = sessions.some(session => session.date === selected) ? selected : "";
    if (!picker.value) {
      state.historyTimeline = [];
      $(`history-time-field-${state.symbol}`).hidden = true;
    }
  } catch (_) {
    picker.innerHTML = `<option value="">live</option><option value="" disabled>archive unavailable</option>`;
    state.historyTimeline = [];
    $(`history-time-field-${state.symbol}`).hidden = true;
  }
}

async function loadHistoryTimeline(state) {
  const epoch = ++state.historyEpoch;
  ++state.snapshotEpoch;
  state.historyTimeline = [];
  clearTimeout(state.historyLoadTimer);
  const day = $(`history-session-${state.symbol}`).value;
  updateNetGex(state, null, [], day ? "historical" : "live");
  if (!day) {
    state.historical = false;
    $(`history-time-field-${state.symbol}`).hidden = true;
    await refreshLiveState(state);
    updateGlobalStatus();
    return;
  }
  $(`chart-status-${state.symbol}`).textContent =
    `loading ${state.symbol} archive for ${day}…`;
  showChartError(state);
  try {
    const response = await fetch(`/api/history/${state.symbol}/${day}/timeline`, {cache: "no-store"});
    const data = await response.json();
    if (epoch !== state.historyEpoch) return;
    if (!response.ok) throw new Error(data.error || "historical session failed");
    state.historyTimeline = data.timeline || [];
    const slider = $(`history-time-${state.symbol}`);
    slider.min = "0";
    slider.max = String(Math.max(0, state.historyTimeline.length - 1));
    slider.value = slider.max;
    $(`history-time-field-${state.symbol}`).hidden = state.historyTimeline.length === 0;
    await loadHistoricalSnapshot(state);
  } catch (error) {
    if (epoch !== state.historyEpoch) return;
    clearClassification(state.symbol);
    showChartError(state, error.message);
    $(`chart-status-${state.symbol}`).textContent = "historical archive unavailable";
  }
  updateGlobalStatus();
}

async function loadHistoricalSnapshot(state) {
  const epoch = ++state.snapshotEpoch;
  const day = $(`history-session-${state.symbol}`).value;
  const index = Number($(`history-time-${state.symbol}`).value || 0);
  const point = state.historyTimeline[index];
  $(`history-time-label-${state.symbol}`).textContent =
    point ? formatHistoricalTime(point.captured_at) : "";
  updateNetGex(state, null, [], "historical");
  if (!day || !point) return;
  try {
    const response = await fetch(
      `/api/history/${state.symbol}/${day}/snapshot?index=${encodeURIComponent(index)}`,
      {cache: "no-store"}
    );
    const data = await response.json();
    if (epoch !== state.snapshotEpoch || day !== $(`history-session-${state.symbol}`).value ||
        index !== Number($(`history-time-${state.symbol}`).value)) return;
    if (!response.ok) throw new Error(data.error || "historical snapshot failed");
    if (data.captured_at !== point.captured_at) throw new Error("Historical timestamp mismatch");
    renderResult(data, state, true);
  } catch (error) {
    if (epoch !== state.snapshotEpoch || day !== $(`history-session-${state.symbol}`).value) return;
    clearClassification(state.symbol);
    showChartError(state, error.message);
  }
}

async function refreshAll() {
  const button = $("refresh");
  button.disabled = true;
  showError();
  try {
    await Promise.all(CHART_SYMBOLS.map(symbol => {
      const state = chartStates[symbol];
      return $(`history-session-${symbol}`).value
        ? loadHistoricalSnapshot(state)
        : refreshLiveState(state);
    }));
  } finally {
    button.disabled = false;
    updateGlobalStatus();
  }
}

async function heartbeat() {
  try {
    const response = await fetch("/api/presence", {
      method: "POST", headers: {"X-GEX-Session": sessionId}, cache: "no-store"
    });
    const data = await response.json();
    const online = Number(data.online);
    if (!response.ok || !Number.isFinite(online)) throw new Error("Presence unavailable");
    $("active-sessions").textContent = String(Math.max(0, Math.trunc(online)));
  } catch (_) {
    $("active-sessions").textContent = "—";
  }
}

async function checkSetup() {
  if (SYNTHETIC_DATA) { $("setup-card").hidden = true; return true; }
  try {
    const response = await fetch("/api/setup-status", {cache: "no-store"});
    if (!response.ok) throw new Error("Setup status unavailable");
    const setup = await response.json();
    const card = $("setup-card");
    const ready = setup.ready === true;
    const credentialsConfigured = setup.client_id_configured === true
      && setup.client_secret_configured === true;
    const firstRun = setup.client_id_configured === false
      && setup.client_secret_configured === false
      && setup.token_configured === false;
    card.hidden = ready || !firstRun;
    const continueLink = $("local-auth-continue");
    if (continueLink) continueLink.hidden = !setup.authorization_pending;
    if (!ready && firstRun) {
      const state = [
        `Client ID: ${setup.client_id_configured ? "configured" : "missing"}`,
        `Client Secret: ${setup.client_secret_configured ? "configured" : "missing"}`,
        `OAuth token: ${setup.token_configured ? "configured" : "missing"}`
      ];
      $("setup-state").textContent = state.join("  •  ");
      setGlobalStatus("Schwab connection setup required");
    } else if (!ready && credentialsConfigured) {
      setGlobalStatus(setup.authorization_pending
        ? "Schwab authorization pending"
        : "Schwab authorization required");
    }
    return ready;
  } catch (_) {
    const card = $("setup-card");
    if (card) card.hidden = true;
    const continueLink = $("local-auth-continue");
    if (continueLink) continueLink.hidden = true;
    return false;
  }
}

function formatRemainingAuthTime(value) {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) return "remaining time unavailable";
  const seconds = value;
  const whole = Math.floor(seconds);
  const days = Math.floor(whole / 86400);
  const hours = Math.floor((whole % 86400) / 3600);
  return String(days) + "d " + String(hours) + "h remaining";
}

function hideOperatorAuthStatus() {
  const strip = $("operator-auth-strip");
  const label = $("operator-auth-label");
  const reauthorize = $("operator-reauthorize-link");
  const logout = $("operator-logout-link");
  if (strip) strip.hidden = true;
  if (label) label.textContent = "";
  if (reauthorize) reauthorize.hidden = true;
  if (logout) logout.hidden = true;
}

async function loadOperatorAuthStatus() {
  const strip = $("operator-auth-strip");
  if (!strip) return;
  try {
    const response = await fetch("/api/operator/auth-status", {
      cache: "no-store",
      credentials: "same-origin"
    });
    if (response.status === 401 || !response.ok) {
      hideOperatorAuthStatus();
      return;
    }
    const status = await response.json();
    const label = $("operator-auth-label");
    const reauthorize = $("operator-reauthorize-link");
    const logout = $("operator-logout-link");
    if (!label || !reauthorize || !logout) return;
    const localOperatorAccess = document.body?.dataset?.localOperatorAccess === "true";

    // Always offer proactive authorization; both dashboards share presentation.
    if (!["healthy", "due_soon", "reauth_required"].includes(status.state)) {
      hideOperatorAuthStatus();
      return;
    }
    reauthorize.hidden = false;
    reauthorize.href = localOperatorAccess ? "/setup" : "/operator/reauthorize-schwab";
    GexAuthorization.update(status);
    reauthorize.dataset.authState = status.state;
    reauthorize.target = localOperatorAccess ? "_self" : "_blank";
    reauthorize.rel = "noopener noreferrer";
    logout.href = "/operator/logout";
    logout.hidden = localOperatorAccess;
    strip.hidden = false;
  } catch (_) {
    hideOperatorAuthStatus();
  }
}

function startOperatorAuthStatusRefresh() {
  setInterval(loadOperatorAuthStatus, 30_000);
  const localOperatorAccess = document.body?.dataset?.localOperatorAccess === "true";
  if (localOperatorAccess) setInterval(checkSetup, 5_000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      loadOperatorAuthStatus();
      if (localOperatorAccess) checkSetup();
    }
  });
}

function isMarketRefreshWindow() {
  if (SYNTHETIC_DATA) return true;
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", hour12: false,
    weekday: "short", hour: "2-digit", minute: "2-digit"
  }).formatToParts(new Date());
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
  const minutes = Number(values.hour) * 60 + Number(values.minute);
  return !["Sat", "Sun"].includes(values.weekday) && minutes >= 565 && minutes <= 970;
}

const chartStates = Object.fromEntries(CHART_SYMBOLS.map(symbol => [symbol, {
  symbol,
  data: null,
  historical: false,
  historyTimeline: [],
  historyLoadTimer: null,
  historyEpoch: 0,
  snapshotEpoch: 0,
  loadInFlight: false,
  scale: readScale(symbol),
  autoEdge: null
}]));

if (typeof window !== "undefined") window.GEXReplayHost = { chartStates, renderResult, updateNetGex, collectorOnly: COLLECTOR_ONLY, loadGex };

function initCommunityPresence() {
  const toggle = $("community-opt-in");
  const count = $("community-count");
  if (!toggle || !count) return;
  const key = "foxchase-gex-community-opt-in-v1";
  let pending = null;
  let blocked = false;
  function enabled() {
    try { return !blocked && localStorage.getItem(key) === "yes"; }
    catch (_) { return false; }
  }
  async function sync() {
    toggle.checked = enabled();
    if (!toggle.checked) {
      pending?.abort();
      pending = null;
      count.textContent = "Off";
      return;
    }
    if (pending) return;
    const current = new AbortController();
    pending = current;
    const timeout = setTimeout(() => current.abort(), 8000);
    if (count.textContent === "Off") count.textContent = "Connecting…";
    try {
      const response = await fetch("/api/presence/community", {
        method: "POST", cache: "no-store", credentials: "omit", redirect: "error",
        headers: {"X-GEX-Session": sessionId, "X-GEX-Community": "opt-in"},
        signal: current.signal
      });
      const data = await response.json();
      if (!response.ok || !Number.isSafeInteger(data.online) || data.online < 0) throw Error();
      if (pending === current && enabled()) count.textContent = String(data.online);
    } catch (_) {
      if (pending === current && enabled()) count.textContent = "Unavailable";
    } finally {
      clearTimeout(timeout);
      if (pending === current) pending = null;
    }
  }
  toggle.addEventListener("change", () => {
    try {
      if (toggle.checked) localStorage.setItem(key, "yes");
      else localStorage.removeItem(key);
      blocked = false;
    } catch (_) {
      blocked = true;
      toggle.checked = false;
      pending?.abort();
      pending = null;
      count.textContent = "Storage unavailable";
      return;
    }
    sync();
  });
  window.addEventListener("storage", event => {
    if (event.key === key || event.key === null) sync();
  });
  sync();
  setInterval(sync, 30_000);
}

function boot() {
  loadOperatorAuthStatus();
  startOperatorAuthStatusRefresh();
  const sessionKey = "foxchase-gex-browser-session";
  sessionId = sessionStorage.getItem(sessionKey);
  if (!sessionId) {
    sessionId = crypto.randomUUID();
    sessionStorage.setItem(sessionKey, sessionId);
  }

  $("refresh").addEventListener("click", refreshAll);
  for (const symbol of CHART_SYMBOLS) {
    const state = chartStates[symbol];
    const scale = $(`scale-${symbol}`);
    scale.value = state.scale;
    scale.addEventListener("change", () => {
      state.scale = scale.value;
      saveScale(symbol, state.scale);
      if (state.data) renderChart(state.data, state);
    });

    $(`history-session-${symbol}`).addEventListener("change", () => {
      window.GEXLiveReplay?.syncSymbol(symbol);
      loadHistoryTimeline(state);
    });
    $(`history-time-${symbol}`).addEventListener("input", () => {
      const index = Number($(`history-time-${symbol}`).value || 0);
      const point = state.historyTimeline[index];
      $(`history-time-label-${symbol}`).textContent = point ? formatHistoricalTime(point.captured_at) : "";
      ++state.snapshotEpoch;
      updateNetGex(state, null, [], "historical");
      clearTimeout(state.historyLoadTimer);
      state.historyLoadTimer = setTimeout(() => loadHistoricalSnapshot(state), 100);
    });
  }

  heartbeat();
  initCommunityPresence();
  Promise.all(CHART_SYMBOLS.map(symbol => loadHistorySessions(chartStates[symbol]))).then(async () => {
    const ready = await checkSetup();
    if (!ready) return;
    if (isMarketRefreshWindow()) {
      await Promise.all(CHART_SYMBOLS.map(symbol => refreshLiveState(chartStates[symbol])));
      updateGlobalStatus();
    } else {
      setGlobalStatus("connected · auto-refresh paused outside market hours");
    }
  });
  setInterval(heartbeat, 30_000);
  setInterval(() => {
    if (!isMarketRefreshWindow()) return;
    const liveStates = CHART_SYMBOLS
      .map(symbol => chartStates[symbol])
      .filter(state => !$(`history-session-${state.symbol}`).value);
    Promise.all(liveStates.map(refreshLiveState)).then(updateGlobalStatus);
  }, 30_000);
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    CHART_SYMBOLS, SCALE_OPTIONS, resolveScaleRange,
    classificationToneClass, clearClassification, renderClassification,
    loadGex, selectReadableTicks, loadOperatorAuthStatus,
    startOperatorAuthStatusRefresh, checkSetup, formatRemainingAuthTime, authorizationView: GexAuthorization.view
  };
}

if (typeof document !== "undefined") boot();
