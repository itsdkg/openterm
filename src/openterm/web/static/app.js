/* openterm web view: command bar, watchlist rail and view renderers. */
"use strict";

const $ = (sel) => document.querySelector(sel);
const SERIES = ["#5eead4", "#f0b86e", "#a78bfa", "#60a5fa", "#f472b6", "#a3e635", "#fb923c", "#e2e8f0"];
const state = { line: "", meta: null, history: [], pos: 0, timer: null };

function store(key, value) {
  try {
    if (value === undefined) return JSON.parse(localStorage.getItem(key) || "null");
    localStorage.setItem(key, JSON.stringify(value));
  } catch (_) { return null; }
  return null;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function num(v, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(v)) return "-";
  if (typeof v === "string") return esc(v);
  const a = Math.abs(v);
  for (const [size, suf] of [[1e12, "T"], [1e9, "B"], [1e6, "M"]]) if (a >= size) return (v / size).toFixed(2) + suf;
  if (a > 0 && a < 0.01) return v.toFixed(4);
  return v.toLocaleString(undefined, { minimumFractionDigits: a >= 1000 && Number.isInteger(v) ? 0 : digits, maximumFractionDigits: digits });
}
const pct = (v) => (v === null || v === undefined ? "-" : (v > 0 ? "+" : "") + v.toFixed(2) + "%");
const cls = (v) => (v > 0 ? "up" : v < 0 ? "down" : "muted");

async function api(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

async function run(line, quiet = false) {
  line = line.trim();
  if (!line) return;
  if (!quiet) $("#status").textContent = `Running ${line.toUpperCase()} …`;
  let view;
  try {
    view = await api(`/api/run?q=${encodeURIComponent(line)}`);
  } catch (err) {
    $("#status").textContent = `Server not reachable (${err.message}). Is openterm web still running?`;
    return;
  }
  render(view);
  if (view.kind !== "message") {
    state.line = view.command || line;
    try { history.replaceState(null, "", `?q=${encodeURIComponent(state.line)}`); } catch (_) { /* ignore */ }
  }
  const t = new Date().toLocaleTimeString();
  $("#status").innerHTML = view.kind === "message"
    ? `<span class="${view.data.level === "error" ? "down" : "warn"}">${esc(view.title)}</span>`
    : `${esc(view.command)} · updated ${t} · ${esc(view.source)}${view.stale ? ' · <span class="warn">STALE (cached)</span>' : ""}`;
  if ((view.command || "").startsWith("WATCH")) loadRail();
}

function head(view) {
  return `<div class="viewhead"><span class="title">${esc(view.title)}</span><span class="muted">${esc(view.source)}</span>${view.stale ? '<span class="stale">STALE</span>' : ""}</div>`;
}

function notes(view) {
  if (!view.notes || !view.notes.length) return "";
  return `<ul class="notes">${view.notes.map((n) => `<li class="${/cached|unavailable/i.test(n) ? "warn" : ""}">${esc(n)}</li>`).join("")}</ul>`;
}

function table(spec, clickable = false) {
  const cols = spec.columns || [];
  const textCols = new Set(cols.map((c, i) => (/^(holder|description|form|link|measure|value|date reported|filed|period|usage|what it shows|example|name)$/i.test(c) ? i : -1)));
  const cell = (v, i, row) => {
    const col = cols[i] || "";
    if (typeof v === "number") {
      if (/^pct/i.test(col)) return `<td class="${/change/i.test(col) ? cls(v) : ""}">${(v * 100).toFixed(2)}%</td>`;
      if (/corr/i.test(col)) return `<td>${v.toFixed(2)}</td>`;
      if (/%/.test(col) || /%/.test(row[0])) {
        const signedCol = /return|drawdown/i.test(col) || /growth/i.test(row[0]);
        return `<td class="${signedCol ? cls(v) : ""}">${signedCol && v > 0 ? "+" : ""}${v.toFixed(1)}</td>`;
      }
      return `<td>${num(v)}</td>`;
    }
    const s = v === null || v === undefined ? "-" : String(v);
    if (/^https?:\/\//.test(s)) return `<td class="text"><a href="${esc(s)}" target="_blank" rel="noopener">open</a></td>`;
    return `<td class="${textCols.has(i) ? "text" : ""}">${esc(s)}</td>`;
  };
  const body = (spec.rows || []).map((r) => {
    const attr = clickable ? ` class="click" data-cmd="${esc(r[0])}"` : "";
    return `<tr${attr}>${r.map((v, i) => cell(v, i, r)).join("")}</tr>`;
  }).join("");
  return `${spec.title ? `<h3>${esc(spec.title)}</h3>` : ""}<div class="scrollx"><table class="data"><thead><tr>${cols.map((c, i) => `<th class="${textCols.has(i) ? "text" : ""}">${esc(c)}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table></div>${spec.note ? `<p class="tablenote">${esc(spec.note)}</p>` : ""}`;
}

const renderers = {
  message(view) {
    return `<div class="message ${esc(view.data.level)}"><b>${esc(view.title)}</b><br>${esc(view.data.text)}</div>`;
  },
  profile(view, el) {
    const p = view.data.profile, d = view.data;
    const rows = Object.entries(p.fields).map(([k, v]) => {
      let s = v;
      if (/margin|equity$/i.test(k) && typeof v === "number") s = (v * 100).toFixed(1) + "%";
      else if (/yield/i.test(k) && typeof v === "number") s = v.toFixed(2) + "%";
      else if (k === "Employees") s = Number(v).toLocaleString();
      else if (k === "Website") s = `<a href="${esc(v)}" target="_blank" rel="noopener">${esc(v)}</a>`;
      else s = num(v);
      return `<tr><td class="text muted">${esc(k)}</td><td class="text">${s}</td></tr>`;
    }).join("");
    const change = d.change !== undefined ? `<span class="${cls(d.change)}">${d.change > 0 ? "+" : ""}${d.change.toFixed(2)} (${pct(d.change_pct)})</span>` : "";
    el.innerHTML = `${head(view)}
      <div class="statline"><span class="price">${num(p.price)} <span class="muted small">${esc(p.currency)}</span></span>${change}</div>
      <div class="profile">
        <div><h3>Key figures</h3><div class="scrollx"><table class="data">${rows}</table></div></div>
        <div><h3>Last 3 months</h3><div class="chartbox small" id="spark"></div><h3 style="margin-top:14px">Business</h3><p class="summary">${esc(p.summary)}</p></div>
      </div>${notes(view)}`;
    if (d.spark && d.spark.length) {
      const color = d.spark[d.spark.length - 1] >= d.spark[0] ? "#6ee7a8" : "#f87171";
      OTChart.mount($("#spark"), { series: [{ name: p.symbol, color, values: d.spark }], labels: d.spark_dates || [], area: true });
    }
    return null;
  },
  chart(view, el) {
    const d = view.data, s = d.stats;
    const color = (s.change_pct || 0) >= 0 ? "#6ee7a8" : "#f87171";
    const periods = ["1D", "5D", "1M", "3M", "6M", "YTD", "1Y", "2Y", "5Y", "10Y", "MAX"];
    el.innerHTML = `${head(view)}
      <div class="statline"><span>Last <b>${num(s.last)}</b></span><span class="${cls(s.change_pct)}">${d.period} ${pct(s.change_pct)}</span>
      <span>High <b>${num(s.high)}</b></span><span>Low <b>${num(s.low)}</b></span>
      <span class="muted">Vol ${s.volatility_pct === null ? "-" : s.volatility_pct.toFixed(1) + "%"} ann.</span>
      <span class="muted">Max DD ${pct(s.max_drawdown_pct)}</span><span class="muted">${s.bars} bars (${d.interval})</span></div>
      <nav class="quick" style="margin-bottom:8px">${periods.map((p) => `<button type="button" data-cmd="${esc(d.symbol)} GP ${p}" ${p === d.period ? 'style="border-color:var(--accent);color:var(--accent)"' : ""}>${p}</button>`).join("")}</nav>
      <div class="chartbox" id="chart"></div>${notes(view)}`;
    OTChart.mount($("#chart"), {
      series: [{ name: d.symbol, color, values: d.bars.map((b) => b.close) }],
      labels: d.bars.map((b) => b.date), volume: d.bars.map((b) => b.volume), area: true,
    });
    return null;
  },
  quotes(view) {
    const q = view.data;
    const groups = q.some((x) => x.group), names = q.some((x) => x.name !== x.symbol);
    let last = null;
    const rows = q.map((x) => {
      const g = groups ? `<td class="text sand">${x.group !== last ? esc(x.group) : ""}</td>` : "";
      last = x.group;
      const ch = x.change === null ? "-" : (x.change > 0 ? "+" : "") + num(x.change, Math.abs(x.change) < 1 ? 4 : 2);
      return `<tr class="click" data-cmd="${esc(x.symbol)} GP 1Y">${g}<td class="text"><b>${esc(x.symbol)}</b></td>${names ? `<td class="text">${esc(x.name)}</td>` : ""}
        <td>${num(x.price, x.price !== null && x.price < 20 ? 4 : 2)}</td><td class="${cls(x.change)}">${ch}</td><td class="${cls(x.change_pct)}">${pct(x.change_pct)}</td><td class="muted">${esc(x.as_of)}</td></tr>`;
    }).join("");
    return `${head(view)}<div class="scrollx"><table class="data"><thead><tr>${groups ? '<th class="text">Region</th>' : ""}<th class="text">Symbol</th>${names ? '<th class="text">Name</th>' : ""}<th>Last</th><th>Change</th><th>Change %</th><th>As of</th></tr></thead><tbody>${rows}</tbody></table></div><p class="tablenote">Click a row to open its chart.</p>${notes(view)}`;
  },
  news(view) {
    const items = view.data.map((n) => `<li><a href="${esc(n.url)}" target="_blank" rel="noopener">${esc(n.title)}</a><div class="meta">${esc(n.publisher)} · ${esc(n.published)}</div></li>`).join("");
    return `${head(view)}<ul class="news">${items}</ul>${notes(view)}`;
  },
  curve(view, el) {
    const d = view.data;
    const series = [{ name: `Latest (${d.date})`, color: SERIES[0], values: d.points.map((p) => p.rate), width: 2.4 }];
    Object.entries(d.compare || {}).forEach(([k, pts], i) => series.push({ name: k, color: SERIES[i + 1], values: pts.map((p) => p.rate) }));
    const spreads = Object.entries(d.spreads || {}).map(([k, v]) => `<span>${esc(k)} <b class="${cls(v)}">${v === null ? "-" : (v > 0 ? "+" : "") + v.toFixed(0)}</b></span>`).join("");
    const tbl = { columns: ["Tenor", ...series.map((s) => s.name)], rows: d.points.map((p, i) => [p.tenor, ...series.map((s) => s.values[i])]) };
    el.innerHTML = `${head(view)}<div class="statline">${spreads}</div>
      <div class="legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("")}</div>
      <div class="chartbox" id="chart"></div>${table(tbl)}${notes(view)}`;
    OTChart.mount($("#chart"), { series, labels: d.points.map((p) => p.tenor), markers: true, yFmt: (v) => v.toFixed(2) + "%" });
    return null;
  },
  compare(view, el) {
    const d = view.data;
    const names = Object.keys(d.lines);
    const longest = names.reduce((a, b) => (d.lines[a].length >= d.lines[b].length ? a : b));
    const series = names.map((n, i) => ({ name: n, color: SERIES[i % SERIES.length], values: d.lines[n].map((p) => p[1]) }));
    el.innerHTML = `${head(view)}<div class="legend"><span class="muted">Growth of 100</span>${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("")}</div>
      <div class="chartbox" id="chart"></div>${table(d.table)}${notes(view)}`;
    OTChart.mount($("#chart"), { series, labels: d.lines[longest].map((p) => p[0]), baseline: 100, yFmt: (v) => v.toFixed(0) });
    return null;
  },
  tables(view) { return head(view) + view.data.map((t) => table(t)).join("") + notes(view); },
  table(view) { return head(view) + table(view.data) + notes(view); },
  help(view) {
    const spec = { ...view.data, rows: view.data.rows.map((r) => [r[0], r[1], r[2]]) };
    return head(view) + table(spec) + notes(view);
  },
};

function render(view) {
  const el = $("#view");
  const fn = renderers[view.kind] || ((v) => `<pre>${esc(JSON.stringify(v.data, null, 2))}</pre>`);
  const html = fn(view, el);
  if (html !== null) el.innerHTML = html;
}

async function loadRail() {
  try {
    const view = await api(`/api/run?q=${encodeURIComponent("WATCH")}`);
    if (view.kind !== "quotes") { $("#rail").innerHTML = `<tr><td class="muted">${esc(view.data.text || "")}</td></tr>`; return; }
    $("#rail").innerHTML = view.data.map((q) => `<tr data-cmd="${esc(q.symbol)} DES"><td><b>${esc(q.symbol)}</b></td><td class="num">${num(q.price)}</td><td class="num ${cls(q.change_pct)}">${pct(q.change_pct)}</td></tr>`).join("");
    $("#railnote").textContent = view.stale ? "cached data (source unreachable)" : `refreshed ${new Date().toLocaleTimeString()}`;
  } catch (_) {
    $("#railnote").textContent = "server not reachable";
  }
}

function tickClock() { $("#clock").textContent = new Date().toISOString().replace("T", " ").slice(0, 19) + " UTC"; }

async function init() {
  state.history = store("openterm.history") || [];
  state.pos = state.history.length;
  try {
    state.meta = await api("/api/meta");
    $("#completions").innerHTML = state.meta.completions.map((c) => `<option value="${esc(c)}">`).join("");
    if (state.meta.demo) $("#mode").innerHTML = '<span class="warn">DEMO DATA</span>';
    else if (state.meta.offline) $("#mode").innerHTML = '<span class="warn">OFFLINE</span>';
  } catch (_) { /* server down: run() reports it */ }

  $("#cmdform").addEventListener("submit", (e) => {
    e.preventDefault();
    const line = $("#cmd").value.trim();
    if (!line) return;
    if (state.history[state.history.length - 1] !== line) state.history.push(line);
    state.history = state.history.slice(-100);
    state.pos = state.history.length;
    store("openterm.history", state.history);
    $("#cmd").value = "";
    run(line);
  });
  $("#cmd").addEventListener("keydown", (e) => {
    if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
    e.preventDefault();
    state.pos = Math.max(0, Math.min(state.history.length, state.pos + (e.key === "ArrowUp" ? -1 : 1)));
    $("#cmd").value = state.history[state.pos] || "";
  });
  document.addEventListener("click", (e) => {
    const t = e.target.closest("[data-cmd]");
    if (t && !e.target.closest("a")) run(t.dataset.cmd);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && document.activeElement !== $("#cmd")) { e.preventDefault(); $("#cmd").focus(); }
  });

  tickClock();
  setInterval(tickClock, 1000);
  const every = ((state.meta && state.meta.refresh_seconds) || 30) * 1000;
  setInterval(() => {
    loadRail();
    const head = state.line.split(" ")[0];
    if (["WATCH", "WEI", "FX"].includes(head) || state.line.endsWith(" Q")) run(state.line, true);
  }, every);

  loadRail();
  const q = new URLSearchParams(location.search).get("q");
  run(q || "WEI");
}

init();
