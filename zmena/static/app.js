/* Zmena dashboard — vanilla JS + Chart.js + Leaflet
   Principles: answer first, plain words (science one hover away), every number gets a verdict. */
"use strict";

// ================================================================== utilities
const $ = (s, el = document) => el.querySelector(s);
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const api = async (p) => { const r = await fetch(p).catch(() => { throw Object.assign(new Error(`${p}: offline`), { offline: true }); }); if (!r.ok) throw Object.assign(new Error(`${p}: ${r.status}`), { status: r.status }); return r.json(); };
const isNum = (x) => typeof x === "number" && isFinite(x);
const sum = (a) => a.reduce((s, x) => s + (x || 0), 0);

const fmt = {
  n: (x, d = 0) => (isNum(x) ? x.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d }) : "–"),
  signed: (x, d = 0) => (isNum(x) ? (x > 0 ? "+" : x < 0 ? "−" : "") + fmt.n(Math.abs(x), d) : "–"),
  dur(s) {
    if (!isNum(s)) return "–";
    s = Math.round(s);
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
    return h ? `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${m}:${String(x).padStart(2, "0")}`;
  },
  hmin(s) { if (!isNum(s)) return "–"; const m = Math.round(s / 60); return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`; },
  pace(secPerKm) {
    if (!isNum(secPerKm) || secPerKm <= 0) return "–";
    const s = Math.round(secPerKm);
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  },
  paceSpeed: (ms) => (isNum(ms) && ms > 0 ? fmt.pace(1000 / ms) + " /km" : "–"),
  km: (m, d = 2) => (isNum(m) && m > 0 ? `${fmt.n(m / 1000, d)} km` : "–"),
  date: (t) => new Date(t * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }),
  dt: (t) => new Date(t * 1000).toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }),
  rel(t) { // calendar days, not 24-hour periods: last night's session is "Yesterday"
    const day0 = (x) => { const d = new Date(x); d.setHours(0, 0, 0, 0); return d.getTime(); };
    const days = Math.round((day0(Date.now()) - day0(t * 1000)) / 86400000);
    const time = new Date(t * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
    if (days <= 0) return `Today, ${time}`;
    if (days === 1) return `Yesterday, ${time}`;
    if (days < 7) return new Date(t * 1000).toLocaleDateString(undefined, { weekday: "long" }) + `, ${time}`;
    return fmt.date(t);
  },
  hm: (t) => new Date(t * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }),
  dshort: (iso) => new Date(iso + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" }),
};

// ================================================================== glossary (plain name, meaning, method)
const G = {
  readiness: ["Readiness", "How prepared your body is to train hard today, 0–100.", "Zmena score: HRV vs baseline 35%, sleep 25%, resting HR 20%, training form 20%."],
  fitness: ["Fitness", "Your training base — roughly the average daily load of the last 6 weeks. Higher means more trained.", "CTL: 42-day exponentially weighted average of daily hrTSS (Banister / Coggan)."],
  fatigue: ["Fatigue", "How much recent training your body is still carrying — mostly the last week.", "ATL: 7-day exponentially weighted average of daily hrTSS."],
  form: ["Form", "Fitness minus fatigue. Negative = tired from training (normal while building), positive = fresh.", "TSB = yesterday's CTL − ATL. −10…−30 productive, below −30 risky, +5…+25 race-fresh."],
  acwr: ["Load spike", "This week's training compared with what you're used to. 0.8–1.3 is the safe zone; above 1.5 injury risk rises.", "Acute:chronic workload ratio, EWMA 7 d / 28 d (Williams et al. 2017)."],
  load: ["Training load", "How hard a session was for your body. 100 ≈ one hour at the hardest pace you could hold for an hour.", "hrTSS: Banister TRIMP from second-by-second heart rate, normalised to your lactate threshold."],
  te: ["Training effect", "Garmin's 0–5 rating of how much a session improves fitness. 2–3 maintains, 3–4 improves, 4–5 highly improves, 5 overreaching.", "Decoded from the watch's FIT file (Firstbeat EPOC model)."],
  vo2max: ["VO₂max (Garmin)", "The watch's estimate of your maximum oxygen uptake — your aerobic engine size.", "Decoded from undocumented FIT message 140, field 7 × 3.5 / 65536."],
  vdot: ["VDOT", "The aerobic fitness your actual race-pace efforts demonstrate. Usually lower than Garmin's VO₂max — it includes running economy.", "Daniels & Gilbert oxygen-cost equations, best effort ≥ 3 km in the last 120 days."],
  ef: ["Efficiency", "Speed per heartbeat. Rising over weeks = your aerobic fitness is improving.", "Efficiency factor: normalized graded pace (m/min) ÷ average HR."],
  decoupling: ["Heart-rate drift", "How much your heart rate crept up relative to pace from the first to the second half. Under 5% = strong aerobic base for that duration.", "Aerobic decoupling Pa:HR (Friel)."],
  gap: ["Grade-adjusted pace", "Your pace converted to flat-ground effort — uphills count as faster, downhills as slower.", "Minetti et al. (2002) energy cost of running on gradients."],
  route_eff: ["Route efficiency", "Orienteering: the straight line between two controls divided by the distance you actually ran. 100% is impossible in real terrain; 75–90% is a clean leg, and a low number points to a detour or a mistake.", "Great-circle distance between where the lap before and this lap were pressed ÷ the lap's GPS distance."],
  ngp: ["Normalized pace", "Grade-adjusted pace weighted for surges — what the run felt like for your body.", "30-sample rolling GAP, 4th-power mean (as in normalized power)."],
  if: ["Intensity", "How hard the run was relative to your threshold pace. 0.75 easy, 0.85 steady, 0.95–1.05 race-hard.", "Intensity factor = normalized graded pace ÷ Daniels threshold pace."],
  trimp: ["TRIMP", "Banister's training impulse — minutes weighted exponentially by heart-rate intensity.", "Banister (1991), male/female coefficients."],
  recovery: ["Recovery time", "Garmin's estimate of hours until you're ready for another hard effort.", "Decoded from FIT message 140, field 9."],
  pc: ["Performance condition", "Garmin's real-time read on how you're running versus your normal fitness, −20…+20.", "Decoded from FIT message 140, field 17."],
  cadence: ["Cadence", "Steps per minute. Most runners sit 160–180; higher usually means shorter, lighter steps.", "Garmin colour bands: <153 low … >183 very high."],
  gct: ["Ground contact", "Milliseconds each foot spends on the ground per step. Lower is generally more economical.", "Garmin bands: <218 excellent, 218–248 good, 249–277 average, 278–308 below, >308 low."],
  vo: ["Bounce", "How far you rise and fall each step (vertical oscillation).", "Garmin bands: <6.4 cm excellent … >11.5 cm low."],
  vr: ["Vertical ratio", "Bounce divided by step length — lower means more of your energy goes forward.", "Garmin bands: <6.1% excellent … >10.1% low."],
  e1rm: ["Estimated 1-rep max", "The heaviest single rep you could probably lift, estimated from a set of several reps.", "Mean of Epley and Brzycki formulas; reliable for sets of ≤ 12 reps."],
  volume: ["Volume", "Total weight moved: reps × weight, summed over all sets.", "Volume load (tonnage)."],
  hrv: ["HRV", "Heart-rate variability overnight. Higher than your normal = recovered; well below = stressed or fatigued.", "rMSSD, 5-min readings, Garmin HRV Status baseline."],
  rhr: ["Resting heart rate", "Your lowest steady heart rate of the day. A rise of 5+ bpm above normal often signals fatigue or illness.", "From the watch's all-day monitoring."],
  cs: ["Critical speed", "The fastest pace you can sustain for roughly 30–60 minutes — your aerobic ceiling.", "Linear distance-time model over best 1–10 km efforts (Monod & Scherrer); D′ = distance you can run above it."],
  balance: ["Energy balance", "Calories eaten minus calories burned. Negative = deficit (weight loss), positive = surplus.", "7-day average intake vs MacroFactor's adaptive expenditure estimate."],
  protein: ["Protein per kg", "Daily protein relative to body weight. 1.6–2.2 g/kg maximises muscle gain.", "Morton et al. (2018) meta-analysis."],
};
const info = (k) => (G[k] ? `<button class="info" type="button" data-g="${k}" aria-label="What is ${esc(G[k][0])}?">i</button>` : "");
const term = (k, label) => `${label || G[k][0]}${info(k)}`;

// floating tooltip for [data-g] (glossary) and [data-tip] (free text); clamped to the viewport
const tipEl = $("#tip");
function showTip(el) {
  const g = el.dataset.g && G[el.dataset.g];
  tipEl.innerHTML = g ? `<b>${esc(g[0])}</b>${esc(g[1])}<div class="how">${esc(g[2])}</div>` : esc(el.dataset.tip);
  tipEl.style.display = "block";
  const r = el.getBoundingClientRect(), w = tipEl.offsetWidth, h = tipEl.offsetHeight;
  let x = r.left + r.width / 2 - w / 2, y = r.bottom + 8;
  x = Math.max(8, Math.min(x, innerWidth - w - 8));
  if (y + h > innerHeight - 8) y = r.top - h - 8;
  tipEl.style.left = x + "px"; tipEl.style.top = y + "px";
}
document.addEventListener("mouseover", (e) => { const el = e.target.closest("[data-g],[data-tip]"); if (el) showTip(el); });
document.addEventListener("mouseout", (e) => { if (e.target.closest("[data-g],[data-tip]")) tipEl.style.display = "none"; });
document.addEventListener("focusin", (e) => { const el = e.target.closest("[data-g]"); if (el) showTip(el); });
document.addEventListener("focusout", () => { tipEl.style.display = "none"; });
document.addEventListener("click", (e) => { // touch screens have no hover: a tap shows the explanation
  const el = e.target.closest("[data-g],[data-tip]");
  if (el && !e.target.closest("a, button:not(.info)")) showTip(el); else if (!el) tipEl.style.display = "none";
});

// ================================================================== sports (fixed colour slot per sport)
const SPORT_GROUPS = [
  { key: "running", label: "Running", slot: 1 },
  { key: "strength_training", label: "Strength", slot: 2 },
  { key: "breathing", label: "Breathwork", slot: 3 },
  { key: "yoga", label: "Yoga", slot: 4 },
  { key: "other", label: "Other", slot: 5 },
];
const sportKey = (r) => (r.sport === "training" || r.sport === "fitness_equipment" ? r.sub_sport : r.sport) || "other";
const sportGroup = (k) => SPORT_GROUPS.find((g) => g.key === k) || SPORT_GROUPS[4];
const sportName = (r) => {
  const k = sportKey(r);
  return ({ strength_training: "Strength", breathing: "Breathwork", yoga: "Yoga", running: "Run",
    indoor_rowing: "Indoor rowing", rowing: "Rowing", jump_rope: "Jump rope", lap_swimming: "Pool swim",
    swimming: "Swim", walking: "Walk", indoor_walking: "Indoor walk", cardio_training: "Cardio", cycling: "Ride" })[k]
    || (k || "Activity").replace(/_/g, " ");
};
const seriesColor = (slot) => css(`--series-${slot}`);
const sportColor = (r) => seriesColor(sportGroup(sportKey(r)).slot);
// A sport always shows as colour + glyph together: identity is never colour alone.
const GLYPH = {
  running: `<circle cx="14.6" cy="4.4" r="1.9"/><path d="M8 21l3.2-6.1 3.3 2.6V22M6 11.2l3.6-3.4 3.6.9 2.4 3.4h3.4M11.2 14.9l1.7-6.2"/>`,
  strength_training: `<path d="M6.5 7v10M3.5 9.5v5M17.5 7v10M20.5 9.5v5M6.5 12h11"/>`,
  breathing: `<path d="M3 8.5h10.5a2.8 2.8 0 1 0-2.8-2.8M3 15.5h14a2.8 2.8 0 1 1-2.8 2.8M3 12h7"/>`,
  yoga: `<circle cx="12" cy="4.6" r="1.9"/><path d="M4 19c3.2 0 5.4-1.2 8-4 2.6 2.8 4.8 4 8 4M12 8.5v6.5M6.5 11.5l5.5 2 5.5-2"/>`,
  other: `<path d="M3 12h4l2.2-5.5 4.6 11 2.2-5.5H21"/>`,
  rest: `<path d="M19.5 14.6A7.8 7.8 0 1 1 9.4 4.5a6.2 6.2 0 0 0 10.1 10.1z"/>`,
  done: `<path d="M5 12.5l4.5 4.5L19 7.5"/>`,
  unavailable: `<circle cx="12" cy="12" r="8"/><path d="M6.5 17.5l11-11"/>`,
  sauna: `<path d="M7 20c-2-2.4 2-4.6 0-7s2-4.6 0-7M12 20c-2-2.4 2-4.6 0-7s2-4.6 0-7M17 20c-2-2.4 2-4.6 0-7s2-4.6 0-7"/>`,
  cold: `<path d="M12 3v18M4.2 7.5l15.6 9M4.2 16.5l15.6-9M9.6 4.6 12 7l2.4-2.4M9.6 19.4 12 17l2.4 2.4"/>`,
  roller: `<rect x="3" y="7.5" width="18" height="7.5" rx="3.75"/><path d="M7.5 7.5v7.5M16.5 7.5v7.5M4 19.5h16"/>`,
  orienteering: `<path d="M5 21V3.5M5 4h13v8.5H5"/><path d="M5 4l13 8.5" />`,
};
const KIND_SPORT = { lower: "strength_training", upper: "strength_training", full: "strength_training", full_b: "strength_training",
  threshold: "running", intervals: "running", easy: "running", long: "running", zone2: "running" };
const glyph = (k) => `<svg viewBox="0 0 24 24" aria-hidden="true">${GLYPH[k] || GLYPH.other}</svg>`;
function sportBadge(key, label = "") { // key: a sport key or a plan kind
  const sk = KIND_SPORT[key] || key, g = SPORT_GROUPS.find((x) => x.key === sk);
  const off = ["rest", "done", "unavailable"].includes(sk);
  return `<span class="sbadge${off ? " off" : ""}" style="${g ? `--sc:var(--series-${g.slot})` : ""}"${label ? ` title="${esc(label)}"` : ""}>${glyph(GLYPH[sk] ? sk : "other")}</span>`;
}
const zoneColors = () => [1, 2, 3, 4, 5].map((i) => css(`--seq-${i}`));
const alpha = (hex, a) => hex + Math.round(a * 255).toString(16).padStart(2, "0");

// ================================================================== charts
let charts = [];
let map = null;
const destroyAll = () => { charts.forEach((c) => c.destroy()); charts = []; if (map) { map.remove(); map = null; } };

Chart.defaults.font.family = 'system-ui, -apple-system, "Segoe UI", sans-serif';
Chart.defaults.font.size = 12.5;

Chart.register({ // shaded reference band, drawn under the data
  id: "band",
  beforeDatasetsDraw(chart, _a, o) {
    if (!o || o.from == null) return;
    const { ctx, chartArea: a, scales: { y } } = chart;
    const top = Math.max(y.getPixelForValue(o.to), a.top), bottom = Math.min(y.getPixelForValue(o.from), a.bottom);
    ctx.save(); ctx.fillStyle = o.color; ctx.fillRect(a.left, top, a.right - a.left, bottom - top); ctx.restore();
  },
});
Chart.register({ // vertical crosshair at the hovered index (line charts)
  id: "crosshair",
  afterDatasetsDraw(chart) {
    const act = chart.tooltip && chart.tooltip.getActiveElements();
    if (!act || !act.length || chart.config.type !== "line") return;
    const x = act[0].element.x, { ctx, chartArea: a } = chart;
    ctx.save(); ctx.strokeStyle = css("--axis"); ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x, a.top); ctx.lineTo(x, a.bottom); ctx.stroke(); ctx.restore();
  },
});

const optFmt = new WeakMap(); // options object -> its value formatter, so the table view shows the same units
function options({ yFmt, legend = false, stacked = false, reverse = false, min, max, band, xMax = 7, tipTitle, yTicks = 5 } = {}) {
  const text2 = css("--text-secondary");
  const o = {
    responsive: true, maintainAspectRatio: false, animation: false,
    interaction: { mode: "index", intersect: false },
    plugins: {
      legend: { display: legend },
      tooltip: {
        backgroundColor: css("--surface-1"), titleColor: css("--text-primary"), bodyColor: css("--text-primary"),
        borderColor: css("--border"), borderWidth: 1, padding: 10, boxPadding: 4, cornerRadius: 8,
        titleFont: { weight: "600" }, usePointStyle: true,
        callbacks: {
          title: tipTitle,
          label: (c) => ` ${c.dataset.label}: ${c.parsed.y == null ? "–" : yFmt ? yFmt(c.parsed.y) : fmt.n(c.parsed.y, 1)}`,
        },
      },
      band: band || {},
    },
    scales: {
      x: { stacked, grid: { display: false }, border: { color: css("--axis") },
        ticks: { color: text2, maxTicksLimit: xMax, maxRotation: 0, autoSkip: true, autoSkipPadding: 14 } },
      y: { stacked, reverse, min, max, grid: { color: css("--grid") }, border: { display: false },
        ticks: { color: text2, maxTicksLimit: yTicks, callback: (v) => (yFmt ? yFmt(v) : fmt.n(v, Number.isInteger(v) ? 0 : 1)) } },
    },
  };
  if (yFmt) optFmt.set(o, yFmt);
  return o;
}
const line = (label, data, color, fill = false) => ({
  label, data, borderColor: color, backgroundColor: fill ? alpha(color, 0.1) : color, fill,
  borderWidth: 2, pointRadius: 0, pointHoverRadius: 5, pointHoverBorderWidth: 2,
  pointHoverBorderColor: css("--surface-1"), pointHoverBackgroundColor: color, tension: 0.25, spanGaps: true,
  borderCapStyle: "round", borderJoinStyle: "round",
});
const dots = (label, data, color) => ({ ...line(label, data, color), showLine: false, pointRadius: 4, pointBorderWidth: 2,
  pointBorderColor: css("--surface-1"), pointBackgroundColor: color });
const trendLine = (label, data, color) => ({ ...line(label, data, color), pointRadius: 3, pointBackgroundColor: color, pointBorderWidth: 0 });
const bars = (label, data, color, stacked = false) => ({
  label, data, backgroundColor: color, maxBarThickness: 24, borderSkipped: "start",
  borderRadius: stacked ? 0 : { topLeft: 4, topRight: 4 }, borderColor: css("--surface-1"), borderWidth: stacked ? { top: 2 } : 0,
});
// meta (optional): { dates: ISO date per point -> time-range chips; ids: activity id per point -> click opens it;
//   range: default range key; group: charts that share x (and hover sync) change range together; name: for the CSV }
function chart(id, type, labels, datasets, opts, meta = {}) {
  const el = document.getElementById(id);
  if (!el) return null;
  const hasData = datasets.some((d) => (d.data || []).some((v) => isNum(v) || (v && isNum(v.y))));
  if (!hasData) { // say so in words instead of drawing empty axes
    el.parentElement.classList.add("is-empty");
    el.parentElement.innerHTML = `<div class="chart-empty">No data yet<span>Your watch hasn't recorded this.</span></div>`;
    return null;
  }
  if (meta.ids && opts.plugins?.tooltip) {
    opts.onClick = (e, _els, ch) => {
      const p = ch.getElementsAtEventForMode(e, "index", { intersect: false }, false)[0];
      const aid = p && meta.ids[(cmeta.get(ch).off || 0) + p.index];
      if (aid != null) location.hash = `#/activity/${aid}`;
    };
    opts.plugins.tooltip.callbacks.footer = () => "Click to open";
    opts.plugins.tooltip.footerColor = css("--text-tertiary");
    opts.plugins.tooltip.footerFont = { weight: "400", size: 11.5 };
    el.style.cursor = "pointer";
  }
  const c = new Chart(el, { type, data: { labels, datasets }, options: opts });
  charts.push(c);
  cmeta.set(c, { id, ...meta, defRange: meta.range, range: undefined, off: 0, fmt: optFmt.get(opts), // range: what's applied now
    full: { labels: labels.slice(), data: datasets.map((d) => (d.data || []).slice()),
      bg: datasets.map((d) => (Array.isArray(d.backgroundColor) ? d.backgroundColor.slice() : null)) } });
  chartTools(c, el);
  return c;
}

// ------------------------------------------------------------------ chart tools: range, legend toggles, table, CSV, full screen
const cmeta = new WeakMap();
const RANGES = [["4W", 28], ["3M", 91], ["6M", 182], ["1Y", 365], ["All", 0]];
const RANGE_KEY = (id) => `zmena.range.${id}`;
const TOOL_SVG = {
  table: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2 3h12v10H2zM2 6.3h12M2 9.6h12M6 3v10"/></svg>',
  csv: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2v8M4.5 6.5 8 10l3.5-3.5M3 13h10"/></svg>',
  expand: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 6V2.5H6M10 2.5h3.5V6M13.5 10v3.5H10M6 13.5H2.5V10"/></svg>',
  chart: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2 13 6 8l3 3 5-7"/></svg>',
};
const isoDaysAgo = (n) => { const t = new Date(); t.setDate(t.getDate() - n); return localIso(t); };
const localIso = (t) => `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
const groupCharts = (c) => { const g = cmeta.get(c).group; return g ? charts.filter((o) => cmeta.get(o)?.group === g) : [c]; };

function rangeStart(dates, days) {
  if (!days) return 0;
  const cut = isoDaysAgo(days), i = dates.findIndex((d) => d > cut);
  return i < 0 ? dates.length : i;
}
function applyRange(c, key, only = false) {
  for (const ch of only ? [c] : groupCharts(c)) {
    const m = cmeta.get(ch), days = (RANGES.find((r) => r[0] === key) || RANGES[4])[1];
    const i = m.dates ? rangeStart(m.dates, days) : 0;
    m.off = i; m.range = key;
    ch.data.labels = m.full.labels.slice(i);
    ch.data.datasets.forEach((ds, k) => { ds.data = m.full.data[k].slice(i); if (m.full.bg[k]) ds.backgroundColor = m.full.bg[k].slice(i); });
    ch.update("none");
    const tbl = ch.canvas.closest(".chart-box")?.nextElementSibling;
    if (tbl?.classList.contains("ctable") && !tbl.hidden) tbl.innerHTML = chartTableHtml(ch);
  }
}
function chartRows(c) { // what's on screen now: the selected range, every series
  const m = cmeta.get(c), ds = c.data.datasets;
  return c.data.labels.map((l, i) => ({ label: l, date: m.dates ? m.dates[m.off + i] : null, id: m.ids ? m.ids[m.off + i] : null,
    values: ds.map((d) => { const v = d.data[i]; return v && typeof v === "object" ? v.y : v; }) }));
}
function chartTableHtml(c) {
  const m = cmeta.get(c), f = m.fmt || ((v) => fmt.n(v, Math.abs(v) < 10 ? 2 : 1));
  const rows = chartRows(c).reverse(); // newest first
  const head = `<tr><th>${m.dates ? "Date" : ""}</th>${c.data.datasets.map((d) => `<th class="num">${esc(d.label)}</th>`).join("")}</tr>`;
  const body = rows.map((r) => `<tr${r.id != null ? ` class="click" onclick="${go(r.id)}"` : ""}><td>${esc(String(r.label))}</td>${
    r.values.map((v) => `<td class="num">${isNum(v) ? esc(f(v)) : "–"}</td>`).join("")}</tr>`).join("");
  return `<table class="tbl"><thead>${head}</thead><tbody>${body}</tbody></table>`;
}
function chartCsv(c) {
  const q = (s) => (/[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s);
  const m = cmeta.get(c), rows = chartRows(c);
  const head = [m.dates ? "date" : "label", ...c.data.datasets.map((d) => d.label)];
  return [head, ...rows.map((r) => [r.date || String(r.label), ...r.values.map((v) => (isNum(v) ? String(v) : ""))])]
    .map((r) => r.map((x) => q(String(x))).join(",")).join("\r\n") + "\r\n";
}
function downloadText(name, text, type = "text/csv") {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: type + ";charset=utf-8" })); a.download = name;
  document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function chartTools(c, el) {
  const m = cmeta.get(c), box = el.closest(".chart-box"), cardEl = box && box.closest(".card");
  if (!box || !cardEl) return;
  const old = box.previousElementSibling?.classList.contains("ctools") ? box.previousElementSibling : null; // a redraw replaces its tools
  if (old) { const ol = old.querySelector(".legend"); if (ol) box.before(ol); old.remove(); }
  if (box.nextElementSibling?.classList.contains("ctable")) box.nextElementSibling.remove();
  box.hidden = false;
  const lead = groupCharts(c)[0], first = lead === c; // a group shares one range control
  if (!first && cmeta.get(lead).range) applyRange(c, cmeta.get(lead).range, true); // drawn after the leader: catch up
  const span = m.dates && m.dates.length > 1 ? (Date.now() - new Date(m.dates[0] + "T12:00:00")) / 864e5 : 0;
  const ranges = span > 35 && first ? RANGES.filter(([, d]) => !d || (d < span && rangeStart(m.dates, d) < m.dates.length - 1)) : [];
  const bar = document.createElement("div");
  bar.className = "ctools";
  const name = m.name || cardEl.querySelector("h2")?.textContent.trim() || m.id;
  bar.innerHTML = `${ranges.length > 2 ? `<div class="crange" role="group" aria-label="Time range">${ranges.map(([k]) =>
      `<button type="button" data-r="${k}">${k}</button>`).join("")}</div>` : ""}<span class="sp"></span>
    <button type="button" class="cbtn" data-t="table" aria-pressed="false" aria-label="Show as table: ${esc(name)}" title="Table">${TOOL_SVG.table}</button>
    <button type="button" class="cbtn" data-t="csv" aria-label="Download CSV: ${esc(name)}" title="Download CSV">${TOOL_SVG.csv}</button>
    ${first ? `<button type="button" class="cbtn" data-t="expand" aria-label="Full screen: ${esc(name)}" title="Full screen">${TOOL_SVG.expand}</button>` : ""}`;
  // the card's static legend, if it sits right above this chart, moves into the bar and becomes series toggles
  const lg = box.previousElementSibling?.classList.contains("legend") ? box.previousElementSibling : null;
  if (lg && c.data.datasets.length > 1) {
    lg.querySelectorAll("span").forEach((s, k) => {
      if (k >= c.data.datasets.length) return;
      const b = document.createElement("button"); b.type = "button"; b.className = "lg-t"; b.innerHTML = s.innerHTML;
      b.setAttribute("aria-pressed", "true"); b.title = "Show or hide this series";
      b.addEventListener("click", () => {
        const on = c.isDatasetVisible(k), shown = c.data.datasets.filter((_d, j) => c.isDatasetVisible(j)).length;
        if (on && shown === 1) return; // keep at least one series on screen
        c.setDatasetVisibility(k, !on); c.update(); b.setAttribute("aria-pressed", String(!on));
      });
      s.replaceWith(b);
    });
  }
  if (lg) bar.prepend(lg);
  box.before(bar);
  const tbl = document.createElement("div"); tbl.className = "ctable"; tbl.hidden = true; box.after(tbl);

  const setRange = (k) => {
    bar.querySelectorAll("[data-r]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.r === k)));
    applyRange(c, k);
  };
  bar.querySelectorAll("[data-r]").forEach((b) => b.addEventListener("click", () => {
    try { localStorage.setItem(RANGE_KEY(m.id), b.dataset.r); } catch { /* private mode */ }
    setRange(b.dataset.r);
  }));
  if (ranges.length > 2) {
    let saved = null; try { saved = localStorage.getItem(RANGE_KEY(m.id)); } catch { /* ignore */ }
    const want = [saved, m.defRange, "All"].find((k) => k && ranges.some((r) => r[0] === k));
    if (want !== "All") setRange(want); else { m.range = "All"; bar.querySelector('[data-r="All"]').setAttribute("aria-pressed", "true"); }
  }
  bar.querySelector('[data-t="table"]').addEventListener("click", (e) => {
    const b = e.currentTarget, show = tbl.hidden;
    if (show) { tbl.innerHTML = chartTableHtml(c); tbl.style.setProperty("--h", Math.max(box.offsetHeight, 200) + "px"); }
    tbl.hidden = !show; box.hidden = show;
    b.setAttribute("aria-pressed", String(show)); b.innerHTML = show ? TOOL_SVG.chart : TOOL_SVG.table;
    b.title = show ? "Chart" : "Table"; b.setAttribute("aria-label", `${show ? "Show as chart" : "Show as table"}: ${name}`);
  });
  bar.querySelector('[data-t="csv"]').addEventListener("click", () =>
    downloadText(`zmena-${(name || m.id).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")}${m.range && m.range !== "All" ? "-" + m.range.toLowerCase() : ""}.csv`, chartCsv(c)));
  bar.querySelector('[data-t="expand"]')?.addEventListener("click", () => toggleExpand(cardEl));
}
// Full screen moves the card to <body> (an animated page wrapper would otherwise trap position:fixed)
// and leaves a placeholder of the same size so the page doesn't jump; closing puts it back.
function toggleExpand(cardEl, force) {
  const on = force ?? !cardEl.classList.contains("c-expanded");
  document.querySelectorAll(".c-expanded").forEach((x) => { if (x !== cardEl) toggleExpand(x, false); });
  document.body.classList.toggle("c-exp-open", on);
  if (on && !cardEl.classList.contains("c-expanded")) {
    const ph = document.createElement("div"); ph.className = "c-placeholder"; ph.style.height = cardEl.offsetHeight + "px";
    cardEl.before(ph); cardEl._ph = ph; document.body.appendChild(cardEl); cardEl.classList.add("c-expanded");
    cardEl.setAttribute("role", "dialog"); cardEl.setAttribute("aria-modal", "true");
  } else if (!on && cardEl.classList.contains("c-expanded")) {
    cardEl.classList.remove("c-expanded"); cardEl.removeAttribute("role"); cardEl.removeAttribute("aria-modal");
    if (cardEl._ph?.isConnected) cardEl._ph.replaceWith(cardEl); else cardEl.remove(); // the page changed underneath: drop it
    cardEl._ph = null;
  }
  cardEl.querySelectorAll('[data-t="expand"]').forEach((b) => {
    b.innerHTML = on ? '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 3.5l9 9M12.5 3.5l-9 9"/></svg>' : TOOL_SVG.expand;
    b.title = on ? "Close full screen" : "Full screen"; b.setAttribute("aria-pressed", String(on));
  });
  if (on) cardEl.querySelector('[data-t="expand"]')?.focus();
}
document.addEventListener("keydown", (e) => {
  const x = document.querySelector(".c-expanded");
  if (e.key === "Escape" && x) toggleExpand(x, false);
});
document.addEventListener("click", (e) => { // the backdrop is body::after, so a click on it lands on <body>
  if (e.target === document.body && document.body.classList.contains("c-exp-open")) document.querySelectorAll(".c-expanded").forEach((x) => toggleExpand(x, false));
});
window.addEventListener("hashchange", () => document.querySelectorAll(".c-expanded").forEach((x) => toggleExpand(x, false)));
function syncHover(group, follow) { // hovering one chart highlights the same index on the others (and moves the map cursor)
  group = group.filter(Boolean);
  group.forEach((c) => {
    c.canvas.addEventListener("mouseleave", () => follow && follow(null));
    c.options.onHover = (_e, els) => {
      const idx = els.length ? els[0].index : null;
      if (follow) follow(idx);
      group.forEach((o) => {
        if (o === c) return;
        const pt = idx == null ? null : o.getDatasetMeta(0).data[idx];
        const act = pt ? [{ datasetIndex: 0, index: idx }] : [];
        o.setActiveElements(act);
        o.tooltip.setActiveElements(act, pt ? { x: pt.x, y: pt.y } : { x: 0, y: 0 });
        o.update("none");
      });
    };
  });
}

// ================================================================== HTML helpers
const card = (title, sub, body, cls = "") =>
  `<div class="card ${cls}">${title ? `<h2>${title}</h2>` : ""}${sub ? `<p class="card-sub">${sub}</p>` : ""}${body}</div>`;
const section = (title, hint = "") => `<div class="section"><h2>${title}</h2>${hint ? `<span class="hint">${hint}</span>` : ""}</div>`;
const canvas = (id, size = "") => `<div class="chart-box ${size}"><canvas id="${id}"></canvas></div>`;
const tile = (label, value, note = "", spark = "") =>
  `<div class="card tile"><div class="label">${label}</div><div class="value">${value}</div>${note ? `<div class="note">${note}</div>` : ""}${spark ? `<div class="tspark">${spark}</div>` : ""}</div>`;
// Auto-scaled sparkline for a tile: a trend glance, not a chart (no axes; the full chart sits below it)
function trendSpark(vals, color, { zero = false, label = "" } = {}) {
  const v = vals.map((x) => (isNum(x) ? x : null)), known = v.filter(isNum);
  if (known.length < 2) return "";
  const w = 200, h = 36;
  let lo = Math.min(...known), hi = Math.max(...known);
  if (zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
  if (hi - lo < 1e-9) { hi += 1; lo -= 1; }
  const y = (x) => (h - 3 - ((x - lo) / (hi - lo)) * (h - 6)).toFixed(1), X = (i) => ((i / (v.length - 1)) * (w - 4) + 2).toFixed(1);
  let d = "", pen = false;
  v.forEach((x, i) => { if (x == null) { pen = false; return; } d += `${pen ? "L" : "M"}${X(i)},${y(x)}`; pen = true; });
  const li = v.length - 1 - [...v].reverse().findIndex(isNum);
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="${esc(label)}">` +
    (zero ? `<line x1="0" x2="${w}" y1="${y(0)}" y2="${y(0)}" stroke="var(--axis)" stroke-dasharray="2 3" vector-effect="non-scaling-stroke"/>` : "") +
    `<path d="${d}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>` +
    `<circle cx="${X(li)}" cy="${y(v[li])}" r="3" fill="${color}"/></svg>`;
}
// "11.29 km" → the number, then its unit small (a unit never wraps onto its own line). Durations like "1 h 5 min" stay as they are.
const unit = (txt) => { const m2 = String(txt).match(/^([\d.,:]+)\s*(.*)$/); return m2 && m2[2] && !/\d/.test(m2[2]) ? `${m2[1]}<small>${esc(m2[2])}</small>` : esc(txt); };
// A page with nothing to show yet: its hero, then one card that says how to fill it (never a wall of empty charts)
function emptyPage(app, topic, eyebrow, title, h, text) {
  app.innerHTML = phero({ eyebrow, title, topic }) + `<div class="card empty-state"><span class="sbadge" style="--sc:var(--series-${topic === "strength" ? 2 : 1})">${glyph(topic === "strength" ? "strength_training" : "running")}</span>
    <h2>${esc(h)}</h2><p class="muted">${esc(text)}</p><a class="btn ghost" href="#/learn/${topic}">Learn the basics in the Library</a></div>`;
}
// One hero per page, the Library's pattern: what this page is, its few headline numbers, one action.
// stats: [value, label, note?]; topic tints the glow and draws the topic's line art.
function phero({ eyebrow = "", title, text = "", stats = [], topic = "", side = "", cls = "" }) {
  return `<section class="phero${topic ? " t-" + topic : ""} ${cls}">
    ${topic && TOPIC_ART[topic] ? `<div class="ph-art" aria-hidden="true">${TOPIC_ART[topic]}</div>` : ""}
    <div class="ph-main">${eyebrow ? `<div class="eyebrow">${eyebrow}</div>` : ""}<h1 class="ph-title">${title}</h1>${text ? `<p class="ph-text">${text}</p>` : ""}
      ${stats.length ? `<div class="ph-stats">${stats.map(([v, l, note]) => `<div class="ph-s"><b>${v}</b><span>${l}</span>${note ? `<em>${note}</em>` : ""}</div>`).join("")}</div>` : ""}</div>
    ${side ? `<div class="ph-side">${side}</div>` : ""}</section>`;
}
const chip = (level, text) => `<span class="chip lv-${level}">${esc(text)}</span>`;
function table(headers, rows, { numCols = [], onclick } = {}) {
  const th = headers.map((h, i) => `<th class="${numCols.includes(i) ? "num" : ""}">${h}</th>`).join("");
  const tr = rows.map((r) => `<tr ${onclick ? `class="click" onclick="${onclick(r.__row)}"` : ""}>${r.cells
    .map((c, i) => `<td class="${numCols.includes(i) ? "num" : ""}">${c}</td>`).join("")}</tr>`).join("");
  return `<div class="scroll"><table><thead><tr>${th}</tr></thead><tbody>${tr}</tbody></table></div>`;
}
const legend = (items) => `<div class="legend">${items.map(([c, l]) => `<span><i style="background:${c}"></i>${l}</span>`).join("")}</div>`;
const ICON = { good: "✓", warning: "!", critical: "!", info: "i" };
const insightList = (items, limit = 6) => items.length
  ? `<div class="insights">${items.slice(0, limit).map((i) => `<div class="insight"><div class="ic ${i.level}">${ICON[i.level]}</div>
      <div><div class="t">${esc(i.title)}<span class="area">${esc(i.area)}</span></div><div class="b">${esc(i.body)}</div></div></div>`).join("")}</div>`
  : `<div class="muted">Nothing stands out — keep doing what you're doing.</div>`;
// A page's own insights; nothing when there are none (no "nothing stands out" box on every page)
const insightCard = (all, area) => { const xs = all.filter((x) => x.area === area); return xs.length ? card("", "", insightList(xs, 4), "ins-card") : ""; };
function segmented(parts) { // tall segmented bar: one whole split into parts
  const total = sum(parts.map((p) => p.value));
  if (!total) return `<div class="muted">No data</div>`;
  const segs = parts.filter((p) => p.value > 0).map((p) => {
    const pct = (p.value / total) * 100;
    return `<div data-tip="${esc(p.label)}: ${esc(p.text)} (${pct.toFixed(0)}%)" style="flex:${p.value};background:${p.color};
      color:${p.ink || "#fff"};height:28px;border-radius:4px;display:flex;align-items:center;padding-left:8px;
      font-size:12.5px;font-weight:600;overflow:hidden;white-space:nowrap">${pct >= 8 ? pct.toFixed(0) + "%" : ""}</div>`;
  }).join("");
  return `<div style="display:flex;gap:2px">${segs}</div><div style="margin-top:10px">` +
    legend(parts.filter((p) => p.value > 0).map((p) => [p.color, `${p.label} · ${p.text}`])) + "</div>";
}
const verdictRow = (k, v, level, note) =>
  `<div class="verdict"><div class="k">${k}</div><div class="v">${v}${level ? " " + chip(level[0], level[1]) : ""}</div>${note ? `<div class="x">${note}</div>` : ""}</div>`;

// ================================================================== verdict scales
const band = (v, cuts, labels, higherBetter = true) => { // returns [level, word]
  if (!isNum(v)) return null;
  let i = cuts.findIndex((c) => v < c); if (i === -1) i = cuts.length;
  const lv = higherBetter ? labels : labels.slice().reverse();
  return lv[i];
};
const V = {
  form: (t) => band(t, [-30, -10, 5, 25], [["critical", "Overreaching"], ["warning", "Tired"], ["info", "Building"], ["good", "Fresh"], ["info", "Detraining"]]),
  acwr: (a) => band(a, [0.8, 1.3, 1.5], [["info", "Low"], ["good", "Safe"], ["warning", "High"], ["critical", "Very high"]]),
  readiness: (s) => band(s, [55, 75], [["critical", "Take it easy"], ["warning", "Moderate"], ["good", "Ready"]]),
  te: (t) => band(t, [1, 2, 3, 4, 5], [["info", "None"], ["info", "Minor"], ["info", "Maintaining"], ["good", "Improving"], ["good", "Highly improving"], ["warning", "Overreaching"]]),
  decoupling: (d) => band(d, [5, 10], [["good", "Aerobically solid"], ["warning", "Some drift"], ["critical", "Big drift"]]),
  cadence: (c) => band(c, [153, 164, 174, 183], [["critical", "Low"], ["warning", "Below avg"], ["info", "Average"], ["good", "Good"], ["good", "Excellent"]]),
  gct: (g) => band(g, [218, 249, 278, 309], [["good", "Excellent"], ["good", "Good"], ["info", "Average"], ["warning", "Below avg"], ["critical", "Low"]]),
  vo: (v) => band(v, [6.4, 8.2, 9.8, 11.6], [["good", "Excellent"], ["good", "Good"], ["info", "Average"], ["warning", "Below avg"], ["critical", "Low"]]),
  vr: (v) => band(v, [6.1, 7.5, 8.7, 10.2], [["good", "Excellent"], ["good", "Good"], ["info", "Average"], ["warning", "Below avg"], ["critical", "Low"]]),
  if: (x) => band(x, [0.75, 0.85, 0.95, 1.05], [["info", "Easy"], ["info", "Steady"], ["warning", "Tempo"], ["warning", "Threshold"], ["critical", "Race-hard"]]),
};

// ================================================================== router & theme
const routes = { "": renderToday, today: renderToday, activities: renderActivities, activity: renderActivity,
  running: renderRunning, strength: renderStrength, health: renderHealth, nutrition: renderNutrition, training: renderTraining, profile: renderProfile, goals: renderGoals, plan: renderPlan, learn: renderLearn, progress: renderProgress };
async function route() {
  const [name, arg] = location.hash.replace(/^#\/?/, "").split("/");
  const current = name === "activity" ? "activities" : name === "today" ? "" : name;
  document.querySelectorAll("nav a").forEach((a) => a.classList.toggle("active", a.dataset.route === current));
  const inMore = !!document.querySelector("nav a.sec.active");
  $("#nav").classList.remove("open");
  $("#more-tab").classList.toggle("active", inMore);
  $("#more-tab").setAttribute("aria-expanded", "false");
  destroyAll();
  tipEl.style.display = "none";
  const app = $("#app");
  app.innerHTML = `<div class="empty">Loading…</div>`;
  try { await (routes[name] || renderToday)(app, arg); } catch (e) {
    const gone = e.status === 404, offline = !!e.offline; // only a failed fetch means the server is down; a bug in a page is not that
    app.innerHTML = `<div class="card empty-state"><h2>${gone ? "Nothing here" : offline ? "Zmena isn't running" : "This page didn't load"}</h2>
      <p class="muted">${gone ? "This link points to something that isn't in your data: an old bookmark, or an activity from another data folder."
        : offline ? "The dashboard lost its connection. Start it again with <code>python -m zmena serve</code>, then reload."
        : "Something went wrong on our side. Reloading usually fixes it; if not, the terminal running Zmena shows the details."}</p>
      <a class="btn" href="#/">Back to Today</a></div>`;
    console.error(e);
  }
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);
$("#more-tab").addEventListener("click", (e) => { // phones: the data pages live behind "More"
  e.stopPropagation();
  const open = $("#nav").classList.toggle("open");
  $("#more-tab").setAttribute("aria-expanded", String(open));
});
document.addEventListener("click", (e) => { if (!e.target.closest("#nav")) $("#nav").classList.remove("open"); });
const go = (id) => `location.hash='#/activity/${id}'`;
const themes = ["auto", "dark", "light"];
function applyTheme(t) {
  if (t === "auto") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  $("#theme-btn").textContent = `Theme: ${t}`;
}
$("#theme-btn").addEventListener("click", () => {
  const t = themes[(themes.indexOf(localStorage.theme || "auto") + 1) % 3];
  localStorage.theme = t; applyTheme(t); route();
});
applyTheme(localStorage.theme || "auto");
const head = (title, sub) => `<div class="page-head"><h1>${title}</h1>${sub ? `<p class="sub">${sub}</p>` : ""}</div>`;

// ================================================================== Today
function activityRows(list) {
  if (!list.length) return `<p class="muted" style="margin:0">No activities yet.</p>`;
  return `<div class="alist">${list.map((a) => `<a class="arow" href="#/activity/${a.id}">
    ${sportBadge(sportKey(a))}
    <div><div class="name">${esc(sportName(a))}</div><div class="when">${fmt.rel(a.start_time_t)}</div></div>
    <div class="stat"><div>${a.distance_m > 100 ? fmt.km(a.distance_m) : fmt.hmin(a.moving_s)}</div>
      <div class="s2">${a.distance_m > 100 ? fmt.hmin(a.moving_s) + " · " : ""}load ${fmt.n(a.load)}</div></div></a>`).join("")}</div>`;
}

// One voice on Today: the headline comes from the plan; readiness explains it, never contradicts it.
function todayHeadline(plan, r, adh) {
  const t = plan.days[0], s = r.score;
  const nx = plan.days.slice(1).find((x) => !["rest", "done", "unavailable"].includes(x.kind));
  const next = nx ? ` Next up: ${nx.title.replace("Strength: ", "")} on ${nx.weekday}.` : "";
  if (adh && ["done", "partial", "moved"].includes(adh.status) || t.kind === "done")
    return `Done for today. Eat, sleep, and let it sink in.${next}`;
  if (t.kind === "unavailable") return `No training today: you marked it unavailable.${next}`;
  if (t.kind === "rest")
    return (s != null && s >= 75 ? "Rest day, and you're well recovered: it will pay off in the next session." :
      "Rest day: your body is still absorbing recent training.") + next;
  const base = `Today: ${t.title.replace("Strength: ", "")}, ${t.minutes} min.`;
  if (s == null) return base;
  if (s < 55) return `${base} Readiness is low, so keep it light or swap it for a rest day.`;
  return `${base} ${s >= 75 ? "You're ready for it." : "Fine to train; hold back if something feels off."}`;
}

// Readiness as a ring: the number is the hero, the arc shows how much of 100 it is
function readyRing(score) {
  const R = 54, C = 2 * Math.PI * R, f = isNum(score) ? Math.max(0, Math.min(1, score / 100)) : 0;
  return `<svg class="ring" viewBox="0 0 132 132" role="img" aria-label="Readiness ${score ?? "unknown"} of 100">
    <circle cx="66" cy="66" r="${R}" class="ring-track"/>
    <circle cx="66" cy="66" r="${R}" class="ring-val" stroke-dasharray="${(C * f).toFixed(1)} ${C.toFixed(1)}" transform="rotate(-90 66 66)"/>
    <text x="66" y="74" text-anchor="middle" class="ring-n">${score ?? "–"}</text>
    <text x="66" y="96" text-anchor="middle" class="ring-l">READINESS</text></svg>`;
}

// The scoreboard: what to do today first, readiness beside it as the reason
function todayHero(plan, r, adh, rv) {
  const t = plan.days[0];
  const st = adh && ["done", "partial", "moved", "swapped"].includes(adh.status) ? ADH[adh.status] : null;
  const off = ["rest", "done", "unavailable"].includes(t.kind);
  const meta = off ? "" : `${t.minutes} min · ${intensity(t)}`; // a rest day needs no "Rest" subtitle
  const comps = r.components.map((c) => `<div class="th-c" data-tip="${esc(c.name + ": " + c.detail)}"><span>${c.name}</span><b>${c.score}</b>
    <div class="meter"><span style="width:${c.score}%"></span></div></div>`).join("");
  return `<section class="today-hero">
    <div class="th-main">
      <div class="eyebrow">Today's session${t.deload ? " · deload week" : ""}</div>
      <h2 class="th-title">${sportBadge(t.kind)}${esc(t.title)}</h2>
      ${st || meta ? `<div class="th-meta">${st ? `<span class="adh a-${st[2]}">${st[0]} ${st[1]}</span> <span>${esc(adh.note)}</span>` : esc(meta)}</div>` : ""}
      <p class="th-advice">${esc(todayHeadline(plan, r, adh))}</p>
      ${t.steps.length && !st ? `<ul class="th-steps">${t.steps.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      <div class="th-acts"><a class="btn" href="#/plan">See the week</a>${learnLink(t.kind)}
        ${isNum(r.recovery_left_h) && r.recovery_left_h > 0 ? `<span class="th-rec">Garmin recovery: ${fmt.n(r.recovery_left_h)} h left</span>` : ""}</div>
    </div>
    <div class="th-side">
      ${readyRing(r.score)}
      ${rv ? chip(rv[0], rv[1]) : ""}
      <div class="th-comps">${comps}</div>
    </div>
  </section>`;
}

function renderWelcome(app) { // first run: no activities yet
  app.innerHTML = `
    ${head("Welcome to Zmena", "See what's changing: your training, recovery and progress, from your own Garmin.")}
    <div class="card welcome">
      <h2>Get your first numbers in about two minutes</h2>
      <ol class="steps">
        <li><b>Plug your Garmin watch into this computer</b> with its USB cable.</li>
        <li><b>Open a terminal in the Zmena folder and run</b> <code>python -m zmena watch</code>. It copies your activities, sleep and HRV, then analyses them.</li>
        <li><b>Reload this page.</b> Your readiness, athlete shape and a first training plan appear.</li>
      </ol>
      <p class="muted">Have a Garmin Connect export instead? Run <code>python -m zmena import &lt;folder&gt;</code>. Your data never leaves this computer.</p>
    </div>
    ${section("What you'll get")}
    <div class="grid g3">
      ${card("Know what to do today", "", `<p class="muted" style="margin:0">A 7-day plan with real weights and paces from your own data, adjusted to how recovered you are.</p>`)}
      ${card("See your athlete shape", "", `<p class="muted" style="margin:0">Engine, speed, strength, volume, consistency and recovery, compared with real population norms.</p>`)}
      ${card("Level up", "", `<p class="muted" style="margin:0">Goals with honest forecasts and 13 skills that unlock as you improve.</p>`)}
    </div>`;
}

function withinReach(g) { // skills closest to their next level, and your goals
  const near = g.skills.filter((s) => s.next != null && s.value != null && s.progress >= 0.5)
    .sort((a, b) => b.progress - a.progress).slice(0, 3);
  const gap = (s) => s.unit === "time" ? `${fmt.n(Math.max(1, s.value - s.next))} s faster` : `${unitFmt(Math.abs(s.next - s.value), s.unit)} more`;
  const skillRows = near.map((s) => `<div class="kv"><span><b>${esc(s.name)}</b> <span class="muted">→ Level ${s.level + 1}</span></span>
    <span>${gap(s)}</span></div>`).join("");
  const goalRows = g.goals.slice(0, 3).map((x) => `<div class="kv"><span><b>${esc(x.label.replace(" (est. 1RM)", ""))}</b> <span class="muted">${unitFmt(x.current, x.unit)} → ${unitFmt(x.target, x.unit)}</span></span>
    <span>${x.done ? "Done" : isNum(x.progress) ? Math.round(x.progress * 100) + "%" : "–"}</span></div>${x.done ? "" : `<div class="fc small" style="margin:-4px 0 8px">${forecastText(x)}</div>`}`).join("");
  return (skillRows ? `<h3 class="area-h" style="margin-top:0">Almost unlocked</h3>${skillRows}` : "") +
    `<h3 class="area-h">Your goals</h3>` + (goalRows || `<p class="muted" style="margin:0">No goals yet. <a href="#/goals">Set one</a>.</p>`);
}

// Session RPE on Foster's CR-10 scale: heart rate can't see lifting, so how hard it felt sets the load
const RPE_WORDS = { 1: "Very easy", 2: "Easy", 3: "Moderate", 4: "Somewhat hard", 5: "Hard", 6: "Hard", 7: "Very hard", 8: "Very hard", 9: "Near max", 10: "Maximal" };
function rpeWidget(id, current = null) {
  return `<div class="rpe" data-rpe-for="${id}">
    <div class="rpe-scale" role="group" aria-label="How hard was it, 1 to 10">${[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((n) =>
      `<button type="button" data-rpe="${n}" class="${current === n ? "on" : ""}" aria-pressed="${current === n}" title="${n}: ${RPE_WORDS[n]}">${n}</button>`).join("")}</div>
    <div class="rpe-ends muted small"><span>Very easy</span><span>Hard</span><span>Maximal</span></div>
    <div class="rpe-msg small"></div></div>`;
}
function wireRpe(root, onSaved) {
  root.querySelectorAll("[data-rpe-for]").forEach((w) => w.querySelectorAll("[data-rpe]").forEach((b) => b.addEventListener("click", async () => {
    const n = Number(b.dataset.rpe), msg = w.querySelector(".rpe-msg");
    const res = await post(`/api/activity/${w.dataset.rpeFor}/rpe`, { rpe: n });
    if (!res.ok) { msg.textContent = "Could not save."; return; }
    const out = await res.json();
    w.querySelectorAll("[data-rpe]").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b); });
    msg.textContent = `Saved: ${n}, ${RPE_WORDS[n].toLowerCase()}. Training load for this session is now ${fmt.n(out.load)}.`;
    if (onSaved) onSaved(out);
  })));
}

async function renderToday(app) {
  const [d, plan, gl] = await Promise.all([api("/api/overview"), api("/api/plan"), api("/api/goals")]);
  const todayAdh = (await api("/api/adherence?days=7")).days.find((x) => x.date === todayIso());
  const L = d.load, r = d.readiness;
  if (!L.dates.length) return renderWelcome(app);
  const i = L.dates.length - 1, i28 = Math.max(0, i - 28);
  const ctlChange = L.ctl[i28] > 1 ? ((L.ctl[i] - L.ctl[i28]) / L.ctl[i28]) * 100 : null;
  const fv = V.form(L.tsb[i]), av = V.acwr(L.acwr[i]), rv = V.readiness(r.score);
  const hour = new Date().getHours();
  const greet = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  app.innerHTML = `
    ${head(greet, new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" }))}
    ${todayHero(plan, r, todayAdh, rv)}
    <a class="pc-cta" href="#/progress/4"><span class="pc-play" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M8 5.5v13l11-6.5z"/></svg></span>
      <span><b>Play your progress check</b><span class="muted">Your last 4 weeks as a one-minute story</span></span></a>

    ${d.rpe_prompt ? card("How hard was your last lift?",
      `${fmt.rel(d.rpe_prompt.start_time_t)} · ${d.rpe_prompt.minutes} min of strength. Heart rate can't see lifting, so how hard it felt sets its training load.`,
      rpeWidget(d.rpe_prompt.id), "rpe-card") : ""}

    <div class="grid g-2-1">
      ${card(`What Zmena noticed <span class="count">${d.insights.length}</span>`, "", insightList(d.insights, 3) + (d.insights.length > 3 ? `<button class="more-btn" id="more-ins" type="button">Show all ${d.insights.length}</button>` : ""))}
      ${card(`Within reach <a class="more" href="#/goals">Goals →</a>`, "", withinReach(gl))}
    </div>

    ${section("Training status")}
    <div class="grid g4">
      ${tile(term("fitness"), fmt.n(L.ctl[i]), isNum(ctlChange) ? `<span class="${ctlChange >= 0 ? "delta-up" : "delta-down"}">${ctlChange >= 0 ? "▲" : "▼"} ${fmt.n(Math.abs(ctlChange))}%</span> vs 4 weeks ago` : "",
        trendSpark(L.ctl.slice(-42), seriesColor(1), { label: "Fitness, last 6 weeks" }))}
      ${tile(term("fatigue"), fmt.n(L.atl[i]), "last ~7 days", trendSpark(L.atl.slice(-42), seriesColor(2), { label: "Fatigue, last 6 weeks" }))}
      ${tile(term("form"), fmt.signed(L.tsb[i]), fv ? chip(fv[0], fv[1]) : "", trendSpark(L.tsb.slice(-42), css("--text-secondary"), { zero: true, label: "Form, last 6 weeks; dashed line is zero" }))}
      ${tile(term("acwr"), fmt.n(L.acwr[i], 2) + "<small>×</small>", av ? chip(av[0], av[1]) : "", trendSpark(L.acwr.slice(-42), css("--text-secondary"), { label: "Load spike, last 6 weeks" }))}
    </div>
    <div class="grid g-2-1">
      ${card("Fitness and fatigue", "Fitness rises when you train consistently; fatigue spikes after hard weeks.",
        legend([[seriesColor(1), "Fitness"], [seriesColor(2), "Fatigue"]]) + canvas("pmc") +
        `<div style="margin-top:14px"><div class="card-sub" style="margin:0 0 6px">${term("form")} — above zero is fresh, below is tired</div>${canvas("tsb", "xs")}</div>`)}
      ${card("Recent activities", "", activityRows(d.recent))}
    </div>
    <div class="grid g2">
      ${card("Training time per week", "Hours by activity type",
        legend(SPORT_GROUPS.map((g) => [seriesColor(g.slot), g.label])) + canvas("weekly"))}
      ${card(term("load", "Daily training load"), "Last 6 weeks. Shaded band = 80–130% of your average day in this period.", canvas("dload"))}
    </div>`;

  wireRpe(app);
  const moreBtn = $("#more-ins");
  if (moreBtn) moreBtn.addEventListener("click", () => { moreBtn.parentElement.innerHTML = insightList(d.insights, 99); });
  const lbl = L.dates.map(fmt.dshort), pm = { dates: L.dates, group: "pmc", range: "3M" }; // whole history; range chips pick the window
  const pmc = chart("pmc", "line", lbl, [line("Fitness", L.ctl, seriesColor(1), true), line("Fatigue", L.atl, seriesColor(2))], options({}),
    { ...pm, name: "Fitness and fatigue" });
  const tsb = L.tsb;
  const tsbChart = chart("tsb", "bar", lbl, [{ ...bars("Form", tsb, tsb.map((v) => (v >= 0 ? css("--div-pos") : css("--div-neg")))), maxBarThickness: 6, borderRadius: 2 }],
    options({ yTicks: 3, xMax: 6 }), { ...pm, name: "Form" });
  syncHover([pmc, tsbChart]);

  const W = d.weekly, wl = W.map((w) => fmt.dshort(w.week));
  const hoursFor = (g) => W.map((w) => Object.entries(w.hours).reduce((acc, [k, v]) =>
    acc + ((SPORT_GROUPS.some((x) => x.key === k) ? k : "other") === g.key ? v : 0), 0));
  chart("weekly", "bar", wl, SPORT_GROUPS.map((g) => bars(g.label, hoursFor(g), seriesColor(g.slot), true)),
    options({ stacked: true, yFmt: (v) => fmt.n(v, v < 10 ? 1 : 0) + " h" }), { dates: W.map((w) => w.week), range: "3M" });
  const s42 = Math.max(0, L.dates.length - 42);
  const recent = L.load.slice(s42), avg = sum(recent) / recent.length;
  chart("dload", "bar", L.dates.slice(s42).map(fmt.dshort), [bars("Load", recent, seriesColor(1))],
    options({ band: { from: avg * 0.8, to: avg * 1.3, color: alpha(css("--good"), 0.10) } }));
  maybeTour();
}

// ---------- first-run tour: three steps on Today, shown once. Esc, Skip or a click outside ends it.
const TOUR_KEY = "zmena.tour.v1";
const TOUR = [
  { el: ".th-main", title: "Your session for today", body: "Zmena plans every day from your focus, your goals and how recovered you are. Each session says why it's there." },
  { el: ".th-side", title: "Readiness", body: "One score from sleep, HRV, resting heart rate and recent load. Low readiness makes the plan back off by itself." },
  { el: 'nav a[data-route="plan"]', title: "Your week", body: "The full 7 days, real weights and paces, and how much of the plan you actually did. Move or skip any day." },
];
function maybeTour() {
  let seen = true;
  try { seen = localStorage.getItem(TOUR_KEY) === "done"; } catch (e) { /* private mode: never nag */ }
  if (!seen && $(".today-hero")) tourStep(0);
}
function endTour() {
  try { localStorage.setItem(TOUR_KEY, "done"); } catch (e) { /* ignore */ }
  document.querySelectorAll(".tour-pop").forEach((x) => x.remove());
  document.querySelectorAll(".tour-focus").forEach((x) => x.classList.remove("tour-focus"));
  document.removeEventListener("keydown", tourKey); window.removeEventListener("hashchange", endTour);
}
function tourKey(e) { if (e.key === "Escape") endTour(); }
function tourStep(i) {
  document.querySelectorAll(".tour-pop").forEach((x) => x.remove());
  document.querySelectorAll(".tour-focus").forEach((x) => x.classList.remove("tour-focus"));
  const st = TOUR[i], target = st && [...document.querySelectorAll(st.el)].find((x) => x.offsetParent !== null);
  if (!target) return endTour();
  target.classList.add("tour-focus");
  if (i === 0) { document.addEventListener("keydown", tourKey); window.addEventListener("hashchange", endTour); }
  const pop = document.createElement("div");
  pop.className = "tour-pop"; pop.setAttribute("role", "dialog"); pop.setAttribute("aria-labelledby", "tour-t");
  pop.innerHTML = `<div class="tour-n">${i + 1} of ${TOUR.length}</div><h3 id="tour-t">${esc(st.title)}</h3><p>${esc(st.body)}</p>
    <div class="tour-acts"><button type="button" class="tour-skip">${i < TOUR.length - 1 ? "Skip tour" : ""}</button>
    <button type="button" class="btn tour-next">${i < TOUR.length - 1 ? "Next" : "Got it"}</button></div>`;
  document.body.appendChild(pop);
  pop.querySelector(".tour-skip").addEventListener("click", endTour);
  pop.querySelector(".tour-next").addEventListener("click", () => (i < TOUR.length - 1 ? tourStep(i + 1) : endTour()));
  // place it: below the target if there's room, else above; never off-screen
  const fixedTarget = getComputedStyle(target.closest("nav") || target).position === "fixed";
  if (!fixedTarget) target.scrollIntoView({ block: "center", behavior: "instant" });
  const t = target.getBoundingClientRect(), pw = pop.offsetWidth, ph = pop.offsetHeight, M = 12;
  const nav = $("#nav"), nr = nav.getBoundingClientRect(); // the phone tab bar is fixed at the bottom: stay above it
  const floor = getComputedStyle(nav).position === "fixed" && nr.top > innerHeight / 2 ? nr.top : innerHeight;
  let top = t.bottom + M <= floor - ph - M ? t.bottom + M : t.top - ph - M;
  let left = t.left > innerWidth / 2 && t.right + M + pw > innerWidth ? t.left - pw - M : t.left;
  if (t.right + M + pw < innerWidth && t.width < 260) { left = t.right + M; top = t.top; } // a nav link: to its side
  pop.style.top = Math.max(M, Math.min(top, floor - ph - M)) + "px";
  pop.style.left = Math.max(M, Math.min(left, innerWidth - pw - M)) + "px";
  pop.querySelector(".tour-next").focus({ preventScroll: true });
}

// ================================================================== Activities
async function renderActivities(app) {
  const rows = await api("/api/activities"); // newest first
  if (!rows.length) {
    app.innerHTML = phero({ eyebrow: "Your training log", title: "Activities", text: "Every session your watch recorded shows up here after a sync." }) +
      `<div class="card empty-state"><h2>No activities yet</h2><p class="muted">Plug in your watch and run <code>python -m zmena watch</code>.</p></div>`;
    return;
  }
  let filter = "all", weeksShown = 8;
  const mondayOf = (t) => { const d = new Date(t * 1000); d.setHours(12, 0, 0, 0); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return localIso(d); };
  const g = (r) => sportGroup(sportKey(r)).key;
  const since = (days) => rows.filter((r) => r.start_time_t * 1000 > Date.now() - days * 864e5);
  const last28 = since(28), runKm = sum(last28.filter((r) => g(r) === "running").map((r) => r.distance_m || 0)) / 1000;
  const counts = {}; rows.forEach((r) => { counts[g(r)] = (counts[g(r)] || 0) + 1; });
  const cell = (v, l, cls = "") => `<span class="mc ${cls}"><b>${v}</b><i>${l}</i></span>`;
  const row = (a) => {
    const run = a.sport === "running", dist = a.distance_m > 100;
    return `<a class="mrow" href="#/activity/${a.id}">${sportBadge(sportKey(a), sportName(a))}
      <span class="mr-t"><b>${esc(a.orienteering ? "Orienteering" : sportName(a))}</b><span>${new Date(a.start_time_t * 1000).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })} · ${fmt.hm(a.start_time_t)}</span></span>
      ${cell(dist ? fmt.km(a.distance_m) : "–", "distance", dist ? "" : "nil")}${cell(fmt.hmin(a.moving_s), "time")}
      ${cell(run ? fmt.paceSpeed(a.avg_speed) : a.volume_kg ? fmt.n(a.volume_kg / 1000, 1) + " t" : "–", run ? "pace" : a.volume_kg ? "volume" : "", run || a.volume_kg ? "opt" : "opt nil")}
      ${cell(a.avg_hr ?? "–", "avg HR", "opt" + (a.avg_hr ? "" : " nil"))}${cell(fmt.n(a.load), "load")}</a>`;
  };
  const draw = () => {
    const shown = rows.filter((r) => filter === "all" || g(r) === filter);
    const weeks = []; // [monday, rows] in order, newest first
    shown.forEach((r) => { const k = mondayOf(r.start_time_t); if (!weeks.length || weeks[weeks.length - 1][0] !== k) weeks.push([k, []]); weeks[weeks.length - 1][1].push(r); });
    $("#list").innerHTML = weeks.slice(0, weeksShown).map(([wk, rs]) => {
      const secs = sum(rs.map((r) => r.moving_s || 0)), km = sum(rs.filter((r) => g(r) === "running").map((r) => r.distance_m || 0)) / 1000;
      const bySport = SPORT_GROUPS.map((sg) => [sg, sum(rs.filter((r) => g(r) === sg.key).map((r) => r.moving_s || 0))]).filter(([, s]) => s > 0);
      return `<section class="wk"><header class="wk-h"><h2>${wk === mondayOf(Date.now() / 1000) ? "This week" : "Week of " + fmt.dshort(wk)}</h2>
        <span class="wk-sum">${rs.length} session${rs.length === 1 ? "" : "s"} · ${fmt.hmin(secs)}${km >= 0.1 ? ` · ${fmt.n(km, 1)} km run` : ""}</span>
        <span class="wk-bar" role="img" aria-label="${esc(bySport.map(([sg, s]) => `${sg.label} ${fmt.hmin(s)}`).join(", "))}">${bySport.map(([sg, s]) =>
          `<i style="flex:${s};background:var(--series-${sg.slot})" data-tip="${esc(`${sg.label}: ${fmt.hmin(s)}`)}"></i>`).join("")}</span></header>
        <div class="wk-rows">${rs.map(row).join("")}</div></section>`;
    }).join("") + (weeks.length > weeksShown ? `<button type="button" class="more-btn wk-more" id="wk-more">Show older weeks (${weeks.length - weeksShown} more)</button>` : "");
    const more = $("#wk-more");
    if (more) more.addEventListener("click", () => { weeksShown += 8; draw(); });
    document.querySelectorAll(".filters button").forEach((b) => { b.classList.toggle("on", b.dataset.f === filter); b.setAttribute("aria-pressed", String(b.dataset.f === filter)); });
  };
  app.innerHTML = `${phero({ eyebrow: "Your training log", title: "Activities", topic: "hybrid",
      text: `${rows.length} sessions from your watch, newest first. Open one for its splits, zones and map.`,
      stats: [[last28.length, "sessions", "last 4 weeks"], [fmt.n(sum(last28.map((r) => r.moving_s || 0)) / 3600, 1) + "<small>h</small>", "training", "last 4 weeks"],
        [fmt.n(runKm, runKm < 100 ? 1 : 0) + "<small>km</small>", "running", "last 4 weeks"], [rows.length, "in total", "since " + fmt.dshort(localIso(new Date(rows[rows.length - 1].start_time_t * 1000)))]] })}
    <div class="filters" role="group" aria-label="Sport"><button type="button" data-f="all">All · ${rows.length}</button>${SPORT_GROUPS.filter((sg) => counts[sg.key]).map((sg) =>
      `<button type="button" data-f="${sg.key}"><i class="fdot" style="background:var(--series-${sg.slot})"></i>${sg.label} · ${counts[sg.key]}</button>`).join("")}</div>
    <div id="list" class="wk-list"></div>`;
  document.querySelectorAll(".filters button").forEach((b) => b.addEventListener("click", () => { filter = b.dataset.f; weeksShown = 8; draw(); }));
  draw();
}

// ================================================================== Activity detail
function activitySummary(a, m) {
  const parts = [];
  if (a.sport === "running" && a.distance_m) {
    const ifv = V.if(m.intensity_factor);
    parts.push(`${fmt.km(a.distance_m, 1)} ${ifv ? ifv[1].toLowerCase() : ""} run at ${fmt.paceSpeed(a.avg_speed)}`.replace("  ", " ") + ".");
    if (isNum(m.decoupling_pct)) parts.push(m.decoupling_pct < 5 ? "Heart rate stayed steady relative to pace — a solid aerobic effort."
      : m.decoupling_pct < 10 ? "Heart rate drifted up a little in the second half."
      : "Heart rate drifted up a lot in the second half — the pace was beyond your current aerobic base (or it was a progression run).");
  } else if (a.sub_sport === "strength_training" && m.work_sets) {
    parts.push(`${m.work_sets} working sets, ${fmt.n(m.total_reps)} reps, ${fmt.n(m.volume_kg)} kg moved in ${fmt.hmin(a.moving_s)}.`);
  } else {
    parts.push(`${sportName(a)} for ${fmt.hmin(a.moving_s)}.`);
  }
  const te = V.te(a.aerobic_te);
  if (te) parts.push(`Training effect: ${te[1].toLowerCase()} (${fmt.n(a.aerobic_te, 1)}).`);
  return parts.join(" ");
}

async function renderActivity(app, id) {
  const d = await api(`/api/activity/${id}`);
  const a = d.activity, m = d.metrics, S = d.streams;
  const isRun = a.sport === "running";
  const zc = zoneColors(), zb = d.zones.map(Math.round);
  const sets = d.sets.filter((x) => x.set_type === "active");
  const zones = [1, 2, 3, 4, 5].map((z) => m[`z${z}_s`] || 0);
  const zoneParts = zones.map((v, k) => ({ value: v, color: zc[k], ink: k < 2 ? "#0b0b0b" : "#fff", text: fmt.dur(v),
    label: `Zone ${k + 1} (${k === 0 ? `<${zb[0]}` : k === 4 ? `≥${zb[3]}` : `${zb[k - 1]}–${zb[k] - 1}`} bpm)` }));

  // ---- verdict panel
  const groups = [];
  const effort = [
    verdictRow(term("load"), fmt.n(m.load), null, isNum(m.trimp) ? `TRIMP ${fmt.n(m.trimp)} · Garmin load ${fmt.n(a.garmin_load)}` : ""),
    isNum(a.aerobic_te) ? verdictRow(term("te"), `${fmt.n(a.aerobic_te, 1)} / ${fmt.n(a.anaerobic_te, 1)}`, V.te(a.aerobic_te), "aerobic / anaerobic") : "",
    isNum(m.intensity_factor) ? verdictRow(term("if"), fmt.n(m.intensity_factor, 2), V.if(m.intensity_factor)) : "",
    isNum(a.recovery_min) ? verdictRow(term("recovery"), fmt.n(a.recovery_min / 60) + " h") : "",
  ].join("");
  groups.push(["Effort", effort]);
  if (a.sub_sport === "strength_training") {
    const src = { you: "your rating", watch: "rated on the watch", default: "not rated yet: counted as 7, very hard" }[d.rpe_source];
    groups.push(["How hard it felt", `<div class="rpe-box"><p class="muted small" style="margin:0 0 8px">Sets this session's training load (session RPE × minutes). Now: ${src}.</p>${rpeWidget(a.id, d.rpe_source === "default" ? null : d.rpe)}</div>`]);
  }
  if (isRun) {
    groups.push(["Efficiency", [
      isNum(m.decoupling_pct) ? verdictRow(term("decoupling"), fmt.n(m.decoupling_pct, 1) + "%", V.decoupling(m.decoupling_pct),
        isNum(m.hr_drift_bpm) ? `HR ${fmt.signed(m.hr_drift_bpm, 0)} bpm in the 2nd half` : "") : "",
      verdictRow(term("gap"), fmt.paceSpeed(m.gap_speed)),
      verdictRow(term("ef"), fmt.n(m.efficiency_factor, 2)),
      isNum(m.vdot) ? verdictRow(term("vdot", "VDOT of best stretch"), fmt.n(m.vdot, 1)) : "",
    ].join("")]);
    groups.push(["Running form", [
      isNum(m.cadence_spm) ? verdictRow(term("cadence"), fmt.n(m.cadence_spm) + " spm", V.cadence(m.cadence_spm)) : "",
      isNum(a.avg_stance_ms) ? verdictRow(term("gct"), fmt.n(a.avg_stance_ms) + " ms", V.gct(a.avg_stance_ms)) : "",
      isNum(a.avg_vert_osc_mm) ? verdictRow(term("vo"), fmt.n(a.avg_vert_osc_mm / 10, 1) + " cm", V.vo(a.avg_vert_osc_mm / 10)) : "",
      isNum(a.avg_vert_ratio) ? verdictRow(term("vr"), fmt.n(a.avg_vert_ratio, 1) + "%", V.vr(a.avg_vert_ratio)) : "",
    ].join("")]);
  }
  const verdictHtml = groups.filter(([, h]) => h).map(([t, h]) => `<div class="group-title">${t}</div><div class="verdicts">${h}</div>`).join("");

  // ---- stream charts (single series each -> one colour)
  const useDist = isRun && S.distance_m.filter(isNum).length > 20;
  const t0 = S.t[0] || 0;
  const xl = S.t.map((t, k) => (useDist ? fmt.n((S.distance_m[k] || 0) / 1000, 2) : fmt.n((t - t0) / 60, 0)));
  const has = (arr) => arr && arr.filter((v) => isNum(v) && v > 0).length > 10;
  const pct = (arr, q) => { const s = arr.filter(isNum).sort((x, y) => x - y); return s[Math.floor(q * (s.length - 1))]; };
  const streams = [
    ["hr", "Heart rate", S.hr, (v) => fmt.n(v) + " bpm"],
    ["pace", "Pace", isRun ? S.speed.map((v) => (v > 0.8 ? 1000 / v : null)) : null, (v) => fmt.pace(v), true],
    ["alt", "Elevation", S.alt_m, (v) => fmt.n(v) + " m"],
    ["power", "Power", S.power, (v) => fmt.n(v) + " W"],
    ["cad", "Cadence", isRun ? S.cadence.map((v) => (v ? v * 2 : null)) : null, (v) => fmt.n(v) + " spm"],
    ["gct", "Ground contact", S.stance_ms, (v) => fmt.n(v) + " ms"],
    ["resp", "Breathing rate", S.resp, (v) => fmt.n(v, 1) + " /min"],
    ["stress", "Stress", S.stress, (v) => fmt.n(v)],
  ].filter((s) => has(s[2]));

  const watchAll = [
    ["Calories", a.calories ? a.calories + " kcal" : null], ["Ascent / descent", isNum(a.ascent_m) ? `${a.ascent_m} / ${a.descent_m ?? "–"} m` : null],
    ["Avg / max HR", a.avg_hr ? `${a.avg_hr} / ${a.max_hr} bpm` : null], ["Power avg / normalized", a.avg_power ? `${a.avg_power} / ${a.normalized_power ?? "–"} W` : null],
    ["Step length", isNum(a.avg_step_len_mm) ? fmt.n(a.avg_step_len_mm / 1000, 2) + " m" : null],
    ["Breathing avg / max", isNum(a.avg_resp) ? `${fmt.n(a.avg_resp, 1)} / ${fmt.n(a.max_resp, 0)} /min` : null],
    ["Performance condition", isNum(a.performance_condition) ? fmt.signed(a.performance_condition) : null],
    ["VO₂max after this", fmt.n(a.vo2max, 1)], ["RPE / feel", isNum(a.rpe) ? `${a.rpe} / ${a.feel ?? "–"}` : null],
    ["Edwards TRIMP", fmt.n(m.edwards_trimp)], ["rTSS", fmt.n(m.rtss)], ["Normalized pace", isRun ? fmt.paceSpeed(m.ngp_speed) : null],
    ["Avg stress", fmt.n(a.avg_stress)], ["Device", a.device],
  ].filter(([, v]) => v != null && v !== "–");

  const title = a.profile_name || sportName(a), sk = sportKey(a);
  const topic = { running: "running", strength_training: "strength", breathing: "breathing" }[sk] || "hybrid";
  const work = sets.length ? exerciseCards(sets) : "";
  app.innerHTML = `
    ${phero({ eyebrow: `<a class="ph-back" href="#/activities">← Activities</a> · ${esc(sportName(a))} · ${esc(fmt.dt(a.start_time_t))}`, title: `${sportBadge(sk)}${esc(title)}`,
      topic, cls: "act-hero", text: esc(activitySummary(a, m)),
      stats: [
        isRun ? [unit(fmt.km(a.distance_m)), "distance"] : [unit(fmt.hmin(a.moving_s)), "duration"],
        isRun ? [fmt.dur(a.moving_s), "moving time"] : m.volume_kg ? [fmt.n(m.volume_kg) + "<small>kg</small>", term("volume")] : [fmt.n(a.calories) + "<small>kcal</small>", "calories"],
        ...(isRun ? [[unit(fmt.paceSpeed(a.avg_speed)), "pace"]] : []),
        [(a.avg_hr ?? "–") + "<small>bpm</small>", "avg heart rate", a.max_hr ? `max ${a.max_hr}` : ""],
        [fmt.n(m.load), term("load")],
        isNum(a.aerobic_te) ? [fmt.n(a.aerobic_te, 1), term("te", "training effect"), V.te(a.aerobic_te) ? chip(...V.te(a.aerobic_te)) : ""]
          : [d.rpe_source === "default" ? "–" : `${d.rpe}<small>/10</small>`, "how hard", d.rpe_source === "default" ? "not rated yet" : d.rpe_source === "you" ? "your rating" : "watch rating"],
      ] })}
    ${d.suggest_orienteering ? `<div class="card o-sugg">${sportBadge("running")}<div><b>This looks like orienteering</b>
      <p class="muted">${d.laps.filter((l) => l.trigger === "manual").length} laps pressed by hand at uneven distances. Show them as controls, with each leg's route efficiency?</p>
      <div class="o-btns"><button type="button" class="btn" data-otag="true">Show as a course</button><button type="button" class="btn ghost" data-otag="false">Not orienteering</button></div></div></div>` : ""}
    <div class="grid ${d.track.length ? "g-2-1" : "g2"}">
      ${d.track.length ? mapCard(d, isRun) : ""}
      ${card("How it went", "", verdictHtml)}
      ${!d.track.length && zones.some((v) => v) ? card("Heart-rate zones", `Based on your threshold heart rate (${d.profile.lthr} bpm)`, segmented(zoneParts)) : ""}
    </div>
    ${d.track.length && zones.some((v) => v) ? card("Heart-rate zones", `Based on your threshold heart rate (${d.profile.lthr} bpm)`, segmented(zoneParts)) : ""}
    ${streams.length ? section("Second by second", useDist ? "x-axis: distance (km) · hover to compare charts" : "x-axis: minutes · hover to compare charts") +
      `<div class="card">${streams.map(([k, name]) => `<div class="card-sub" style="margin:${k === streams[0][0] ? 0 : 14}px 0 4px;font-weight:600;color:var(--text-primary)">${name}</div>${canvas("s_" + k, "xs")}`).join("")}</div>` : ""}
    ${sets.length ? section("The work", `${sets.length} working sets · ${term("e1rm", "estimated 1-rep max")} from your best set`) + work +
      `<details class="fold sets-fold"><summary><span class="fold-t">Every set</span><span class="fold-s">Set by set, with time under load</span></summary><div class="card">` +
      table(["#", "Exercise", "Reps", "Weight", "Time", "Est. 1RM"], sets.map((s, k) => ({
        cells: [k + 1, esc(exName(s.exercise)), s.reps ?? "–", s.weight_kg ? s.weight_kg + " kg" : "–", fmt.dur(s.duration_s),
          s.weight_kg && s.reps && s.reps <= 12 ? fmt.n(e1rmJS(s.weight_kg, s.reps), 1) + " kg" : "–"] })), { numCols: [0, 2, 3, 4, 5] }) + `</div></details>` : ""}
    ${d.best_efforts.length ? section("Best efforts in this run") + card("", "Fastest stretch for each distance within this run",
      table(["Distance", "Time", "Pace", "Starts at", "VDOT"], d.best_efforts.map((b) => ({ cells: [fmt.km(b.distance_m, b.distance_m < 1000 ? 1 : 0), fmt.dur(b.time_s),
        fmt.pace(b.time_s / (b.distance_m / 1000)) + " /km", fmt.dur(b.start_offset_s), fmt.n(vdotJS(b.distance_m, b.time_s), 1)] })), { numCols: [1, 2, 3, 4] })) : ""}
    ${d.course ? courseSection(d) : ""}
    ${d.laps.length > 1 && d.laps.length < 120 && !d.course ? section("Splits", isRun ? "bar = speed, fastest lap full width · seconds per km vs your average pace" : "") + card("", "", splitsTable(d.laps, isRun)) : ""}
    <div class="card" style="margin-top:16px"><details class="more"><summary>All recorded metrics</summary>
      <div class="verdicts" style="margin-top:8px">${watchAll.map(([k, v]) => verdictRow(k, esc(v))).join("")}</div></details></div>`;

  const mv = d.track.length ? drawRunMap(d, isRun) : null;
  app.querySelectorAll("[data-otag]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    const res = await post(`/api/activity/${a.id}/tags`, { orienteering: b.dataset.otag === "true" ? true : b.dataset.otag === "false" ? false : null }).catch(() => null);
    if (!res || !res.ok) { b.disabled = false; return; }
    await route();
    const c = $("#course") || $("#map"); if (c) c.scrollIntoView({ block: "start" });
  }));
  wireRpe(app, () => setTimeout(() => { if (location.hash === `#/activity/${a.id}`) route(); }, 1400)); // the new load shows in the hero
  const color = seriesColor(1);
  syncHover(streams.map(([k, name, data, f, reverse]) => chart("s_" + k, "line", xl, [line(name, data, color, k === "alt")], options({
    yFmt: f, reverse, xMax: 10, yTicks: 4, ...streamRange(data, reverse),
    tipTitle: (it) => (useDist ? `${it[0].label} km` : `${it[0].label} min`),
  }))), mv ? (i) => mv.follow(i == null ? null : S.t[i] - a.start_time_t) : null);
}

// ================================================================== run maps
// Three base maps (streets, topographic, satellite), the route coloured by pace or heart rate on the sequential
// ramp (darker = faster or harder), km markers, and a cursor that follows the charts. Orienteering runs get the
// course drawn the IOF way, in overprint purple: triangle start, numbered circles, double-circle finish.
const O_PURPLE = "#b0168f";
const MAP_KEY = "zmena.map.base", MAP_COLOR_KEY = "zmena.map.colour";
const MAP_SEQ = ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96"]; // = --seq-1..5 of the light theme
function baseLayers() {
  const osm = "© <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap</a> contributors";
  return {
    Streets: L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: osm }),
    Topographic: L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", { maxZoom: 17, attribution: `${osm}, SRTM · map style © <a href="https://opentopomap.org">OpenTopoMap</a> (CC-BY-SA)` }),
    Satellite: L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", { maxZoom: 19, attribution: "Imagery © Esri, Maxar, Earthstar Geographics" }),
  };
}
function mapCard(d, isRun) {
  const hasHr = d.route.some((p) => p[5]), hasSpd = isRun && d.route.some((p) => p[4] > 0.5);
  const modes = [["pace", "Pace", hasSpd], ["hr", "Heart rate", hasHr], ["plain", "Route", true]].filter((m) => m[2]);
  const canMark = isRun && !d.course && !d.suggest_orienteering && d.laps.length >= 3 && !d.tags.orienteering;
  return `<div class="card map-card"><div class="map-bar">
      ${modes.length > 1 ? `<div class="rq-seg" role="group" aria-label="Colour the route by">${modes.map(([k, l]) => `<button type="button" data-mc="${k}" aria-pressed="false">${l}</button>`).join("")}</div>` : ""}
      <div class="map-legend" aria-live="polite"></div></div>
    <div id="map" role="region" aria-label="Map of the route"></div>
    ${canMark || d.tags.orienteering === false ? `<div class="map-foot"><button type="button" class="linkbtn" data-otag="true">Orienteering? Show the laps as controls</button></div>` : ""}</div>`;
}
function drawRunMap(d, isRun) {
  const R = d.route;
  const P = R.map((p) => [p[0], p[1]]);
  const handle = { follow() {} };
  try {
    map = L.map("map", { scrollWheelZoom: false, zoomSnap: 0.5 });
    map.fitBounds(L.latLngBounds(P), { padding: [20, 20] }); // a view first: vector layers need one
    const layers = baseLayers(), saved = localStorage.getItem(MAP_KEY);
    const startLayer = layers[saved] || (d.course ? layers.Topographic : layers.Streets);
    startLayer.addTo(map);
    L.control.layers(layers, null, { position: "topright" }).addTo(map);
    map.on("baselayerchange", (e) => localStorage.setItem(MAP_KEY, e.name));
    const fg = "#0b0b0b", halo = "#ffffff"; // map tiles stay light in dark mode, so the ink does too
    L.polyline(P, { color: halo, weight: 8, opacity: 0.85, interactive: false }).addTo(map); // a surface ring under the route (drawn first)
    const routeLayer = L.layerGroup().addTo(map), extras = L.layerGroup().addTo(map), courseLayer = L.layerGroup().addTo(map);
    const seq = MAP_SEQ; // the light theme's ramp in both themes: the tiles underneath are always light
    const paint = (mode) => {
      routeLayer.clearLayers();
      const lg = $(".map-legend");
      const raw = mode === "pace" ? R.map((p) => (p[4] > 0.5 ? p[4] : null)) : mode === "hr" ? R.map((p) => p[5] || null) : null;
      const val = raw && raw.map((v, i) => { // a rolling mean over ~20 points, so GPS jitter doesn't turn the line into confetti
        if (v == null) return null; let s = 0, n = 0;
        for (let j = Math.max(0, i - 10); j <= Math.min(raw.length - 1, i + 10); j++) if (raw[j] != null) { s += raw[j]; n++; }
        return s / n; });
      if (!val) { L.polyline(P, { color: d.course ? fg : seriesColor(1), weight: d.course ? 3 : 4, opacity: 0.95 }).addTo(routeLayer); if (lg) lg.innerHTML = ""; return; }
      const s = val.filter(isNum).sort((x, y) => x - y);
      const q = (f) => s[Math.floor(f * (s.length - 1))];
      const cuts = [0.2, 0.4, 0.6, 0.8].map(q); // quintiles: each colour covers a fifth of the run
      const bin = (v) => (v == null ? -1 : cuts.filter((c) => v > c).length);
      let start = 0;
      for (let i = 1; i <= R.length; i++) {
        if (i === R.length || bin(val[i]) !== bin(val[start])) {
          const b = bin(val[start]);
          L.polyline(P.slice(start, Math.min(i + 1, R.length)), { color: b < 0 ? css("--text-tertiary") : seq[b], weight: 5, opacity: 1, lineCap: "butt" }).addTo(routeLayer);
          start = i;
        }
      }
      const lab = (v) => (mode === "pace" ? fmt.pace(1000 / v) : fmt.n(v));
      if (lg) lg.innerHTML = `<span>${mode === "pace" ? `Slower · ${lab(q(0.05))}` : `${lab(q(0.05))} bpm`}</span><span class="ml-ramp" role="img" aria-label="Colour ramp, light to dark">${seq.map((c) => `<i style="background:${c}"></i>`).join("")}</span><span>${mode === "pace" ? `${lab(q(0.95))} /km · Faster` : `${lab(q(0.95))} bpm`}</span>`;
    };
    const buttons = [...document.querySelectorAll("[data-mc]")];
    const pick = (m) => { buttons.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mc === m))); paint(m); };
    buttons.forEach((b) => b.addEventListener("click", () => { localStorage.setItem(MAP_COLOR_KEY, b.dataset.mc); pick(b.dataset.mc); }));
    const want = localStorage.getItem(MAP_COLOR_KEY);
    pick(buttons.some((b) => b.dataset.mc === want) ? want : d.course ? "plain" : buttons.length ? buttons[0].dataset.mc : "plain");
    if (!d.course) { // km markers, start and finish
      const total = (R[R.length - 1] || [])[3] || 0, every = total > 60000 ? 5000 : total > 25000 ? 2000 : 1000;
      let next = every;
      R.forEach((p) => { if (p[3] != null && p[3] >= next) {
        L.marker([p[0], p[1]], { icon: L.divIcon({ className: "kmk", html: `<span>${Math.round(next / 1000)}</span>`, iconSize: [22, 22] }), keyboard: false, interactive: false }).addTo(extras);
        next += every; } });
      L.marker(P[0], { icon: L.divIcon({ className: "mk mk-s", html: "<span></span>", iconSize: [16, 16] }), title: "Start" }).addTo(extras);
      L.marker(P[P.length - 1], { icon: L.divIcon({ className: "mk mk-f", html: "<span></span>", iconSize: [18, 18] }), title: "Finish" }).addTo(extras);
    } else drawCourse(d.course, courseLayer);
    const cur = L.circleMarker(P[0], { radius: 7, color: halo, weight: 2.5, fillColor: fg, fillOpacity: 1, interactive: false });
    handle.follow = (tOff) => {
      if (tOff == null) { cur.remove(); return; }
      let lo = 0, hi = R.length - 1; // the route point nearest in time (route is sorted by time)
      while (lo < hi) { const mid = (lo + hi) >> 1; if (R[mid][2] < tOff) lo = mid + 1; else hi = mid; }
      cur.setLatLng(P[lo]); if (!map.hasLayer(cur)) cur.addTo(map);
    };
    handle.showLeg = (leg) => {
      courseLayer.eachLayer((l) => { if (l.options.legHi) courseLayer.removeLayer(l); });
      if (!leg) { map.fitBounds(L.latLngBounds(P), { padding: [20, 20] }); return; }
      const pts = R.filter((p) => p[2] >= leg.from_s && p[2] <= leg.to_s).map((p) => [p[0], p[1]]);
      if (pts.length < 2) return;
      L.polyline(pts, { color: halo, weight: 9, opacity: 0.9, legHi: true, interactive: false }).addTo(courseLayer);
      L.polyline(pts, { color: "#0b0b0b", weight: 4.5, opacity: 1, legHi: true, interactive: false }).addTo(courseLayer);
      map.fitBounds(L.latLngBounds(pts), { padding: [48, 48], maxZoom: 17 });
    };
    map.fitBounds(L.latLngBounds(P), { padding: [20, 20] });
  } catch (e) { console.warn("map unavailable", e); $("#map").innerHTML = `<div class="empty">Map unavailable (offline?)</div>`; }
  if (d.course) wireCourse(d, handle);
  return handle;
}
// IOF overprint, sized as on a 1:10 000 map: circles 75 m across, triangle sides 105 m, finish rings 60 and 90 m
function drawCourse(c, layer) {
  const lat0 = c.start[0], k = Math.cos((lat0 * Math.PI) / 180);
  const toM = ([la, lo]) => [(lo - c.start[1]) * 111320 * k, (la - lat0) * 110540];
  const toLL = ([x, y]) => [lat0 + y / 110540, c.start[1] + x / (111320 * k)];
  const st = { color: O_PURPLE, weight: 2.5, opacity: 0.95, fill: false, interactive: false };
  const pts = [c.start, ...c.controls, c.finish].map(toM);
  const rad = (i) => (i === 0 ? 45 : i === pts.length - 1 ? 45 : 37.5);
  const [sx, sy] = pts[0], [nx, ny] = pts[1] || [sx, sy + 1], ang = Math.atan2(ny - sy, nx - sx), R3 = 105 / Math.sqrt(3);
  L.polygon([0, 1, 2].map((i) => toLL([sx + R3 * Math.cos(ang + (i * 2 * Math.PI) / 3), sy + R3 * Math.sin(ang + (i * 2 * Math.PI) / 3)])), st).addTo(layer);
  c.controls.forEach((ll, i) => {
    L.circle(ll, { ...st, radius: 37.5 }).addTo(layer);
    const [x, y] = pts[i + 1], [px, py] = pts[i], [qx, qy] = pts[i + 2]; // number on the outside of the bend, clear of both legs
    let ox = (x - px) / (Math.hypot(x - px, y - py) || 1) + (x - qx) / (Math.hypot(x - qx, y - qy) || 1), oy = (y - py) / (Math.hypot(x - px, y - py) || 1) + (y - qy) / (Math.hypot(x - qx, y - qy) || 1);
    const n = Math.hypot(ox, oy) || 1; ox /= n; oy /= n;
    L.marker(toLL([x + ox * 62, y + oy * 62]), { icon: L.divIcon({ className: "oc-n", html: `<span>${i + 1}</span>`, iconSize: [28, 22] }), interactive: false, keyboard: false }).addTo(layer);
  });
  L.circle(c.finish, { ...st, radius: 30 }).addTo(layer);
  L.circle(c.finish, { ...st, radius: 45 }).addTo(layer);
  for (let i = 0; i + 1 < pts.length; i++) { // leg lines, stopping at the symbols
    const [ax, ay] = pts[i], [bx, by] = pts[i + 1], L0 = Math.hypot(bx - ax, by - ay), ra = i === 0 ? R3 * 0.75 : rad(i), rb = rad(i + 1);
    if (L0 <= ra + rb + 5) continue;
    const ux = (bx - ax) / L0, uy = (by - ay) / L0;
    L.polyline([toLL([ax + ux * ra, ay + uy * ra]), toLL([bx - ux * rb, by - uy * rb])], st).addTo(layer);
  }
}
function courseSection(d) {
  const c = d.course, L0 = c.legs, eff = (v) => (v == null ? "–" : Math.round(v * 100) + "%");
  const extra = c.straight_m ? Math.round((c.run_m / c.straight_m - 1) * 100) : null;
  const costly = L0.filter((l) => l.costly).length;
  const rows = L0.map((l) => `<tr class="leg${l.costly ? " costly" : ""}" data-leg="${l.n - 1}">
      <td><button type="button" class="legbtn" aria-label="Show leg ${l.n === 1 ? "start" : l.n - 1} to ${l.to === "F" ? "finish" : l.to} on the map">${l.n === 1 ? "S" : l.n - 1}–${l.to}</button>${l.costly ? ` ${chip("warning", "Costly")}` : ""}</td>
      <td class="num">${fmt.dur(l.time_s)}</td><td class="num">${fmt.n(l.run_m)} m</td><td class="num">${fmt.n(l.straight_m)} m</td>
      <td class="num"><span class="effcell"><span class="effbar" style="--w:${(l.efficiency || 0) * 100}%"></span><b>${eff(l.efficiency)}</b></span></td>
      <td class="num">${l.pace_s_km ? fmt.pace(l.pace_s_km) : "–"}</td><td class="num">${l.hr ?? "–"}</td><td class="num">${isNum(l.climb_m) ? fmt.n(l.climb_m) + " m" : "–"}</td></tr>`).join("");
  return `<div id="course">${section("Course", `${c.controls.length} controls · pick a leg to see your route`)}
    <div class="o-sum">
      <div><b>${eff(c.efficiency)}</b><span>route efficiency</span><em>straight lines ÷ distance run</em></div>
      <div><b>${isNum(extra) ? "+" + extra + "%" : "–"}</b><span>extra distance</span><em>${fmt.n(c.run_m)} m run for ${fmt.n(c.straight_m)} m of straight lines</em></div>
      <div><b>${eff(c.median_efficiency)}</b><span>typical leg</span><em>median; 75–90% is a clean leg</em></div>
      <div><b>${costly}</b><span>costly leg${costly === 1 ? "" : "s"}</span><em>slowest per straight-line km</em></div></div>
    <div class="card"><div class="scroll"><table class="legs"><thead><tr><th>Leg</th><th class="num">Time</th><th class="num">Ran</th><th class="num">Straight</th>
      <th class="num">${term("route_eff", "Efficiency")}</th><th class="num">Pace</th><th class="num">HR</th><th class="num">Climb</th></tr></thead><tbody>${rows}</tbody></table></div>
      <div class="o-foot"><button type="button" class="linkbtn" id="leg-all">Show the whole course</button><button type="button" class="linkbtn" data-otag="false">Not orienteering</button></div></div></div>`;
}
function wireCourse(d, mv) {
  const rows = [...document.querySelectorAll("tr.leg")];
  const sel = (i) => { rows.forEach((r) => r.classList.toggle("on", Number(r.dataset.leg) === i)); if (mv.showLeg) mv.showLeg(i == null ? null : d.course.legs[i]); };
  rows.forEach((r) => r.querySelector(".legbtn").addEventListener("click", () => { const i = Number(r.dataset.leg); sel(r.classList.contains("on") ? null : i); $("#map").scrollIntoView({ block: "nearest", behavior: "smooth" }); }));
  const all = $("#leg-all"); if (all) all.addEventListener("click", () => sel(null));
}

const exName = (x) => { const t = String(x || "unlabeled").replace(/_/g, " "); return t.charAt(0).toUpperCase() + t.slice(1); };
// A strength session read like a training log: one card per exercise, its sets as chips, the best set's estimated 1RM
function exerciseCards(sets) {
  const groups = [];
  sets.forEach((x) => { const g = groups.find((y) => y.name === x.exercise); if (g) g.sets.push(x); else groups.push({ name: x.exercise, sets: [x] }); });
  return `<div class="exs">${groups.map((g) => {
    const e1 = Math.max(0, ...g.sets.filter((x) => x.weight_kg && x.reps && x.reps <= 12).map((x) => e1rmJS(x.weight_kg, x.reps)));
    const vol = sum(g.sets.map((x) => (x.weight_kg || 0) * (x.reps || 0)));
    return `<div class="ex"><div class="ex-h"><b>${esc(exName(g.name))}</b><span>${g.sets.length} set${g.sets.length === 1 ? "" : "s"}</span></div>
      <div class="ex-sets">${g.sets.map((x) => `<span class="setc"><b>${x.reps ?? "–"}</b>${x.weight_kg ? `<i>× ${fmt.n(x.weight_kg, x.weight_kg % 1 ? 1 : 0)} kg</i>` : `<i>reps</i>`}</span>`).join("")}</div>
      <div class="ex-f">${e1 ? `<span>est. 1RM <b>${fmt.n(e1, 1)} kg</b></span>` : "<span>bodyweight</span>"}${vol ? `<span>${fmt.n(vol)} kg moved</span>` : ""}</div></div>`;
  }).join("")}</div>`;
}
// Splits: columns the watch never filled are dropped; for runs a bar shows each lap's speed against the fastest
function splitsTable(laps, isRun) {
  const cols = [["Lap", (l) => l.idx + 1, true], ["Time", (l) => fmt.dur(l.moving_s), true], ["Distance", (l) => fmt.km(l.distance_m), true],
    [isRun ? "Pace" : "Speed", (l) => (isRun ? fmt.paceSpeed(l.avg_speed) : fmt.n((l.avg_speed || 0) * 3.6, 1) + " km/h"), laps.some((l) => l.avg_speed)],
    ["Avg HR", (l) => l.avg_hr ?? "–", laps.some((l) => l.avg_hr)], ["Max HR", (l) => l.max_hr ?? "–", laps.some((l) => l.max_hr)],
    ["Power", (l) => l.avg_power ?? "–", laps.some((l) => l.avg_power)],
    ["Cadence", (l) => (l.avg_cadence ? (isRun ? l.avg_cadence * 2 : l.avg_cadence) : "–"), laps.some((l) => l.avg_cadence)]].filter((c) => c[2]);
  const top = Math.max(...laps.map((l) => l.avg_speed || 0));
  const bar = isRun && top > 0;
  const tot = sum(laps.map((l) => l.distance_m || 0)), avgPace = tot ? sum(laps.map((l) => l.moving_s || 0)) / (tot / 1000) : 0;
  const head = cols.map((c) => c[0]), at = head.indexOf("Pace");
  if (bar) head.splice(at + 1, 0, "");
  return table(head, laps.map((l) => { const cells = cols.map((c) => c[1](l));
    if (bar) { const dv = l.avg_speed ? Math.round(1000 / l.avg_speed - avgPace) : null; // + = slower than the run's average pace
      cells.splice(at + 1, 0, `<span class="lapcell"><span class="lapbar" style="--w:${((l.avg_speed || 0) / top) * 100}%"></span>${isNum(dv) ? `<em class="${dv < 0 ? "delta-up" : dv > 0 ? "delta-down" : ""}">${dv === 0 ? "avg" : (dv > 0 ? "+" : "−") + Math.abs(dv) + " s"}</em>` : ""}</span>`); }
    return { cells }; }), { numCols: head.map((_, i) => i).filter((i) => i > 0 && !(bar && i === at + 1)) });
}

// y-range from the 1st-99th percentile with padding, so sensor spikes and dropouts don't flatten the line
function streamRange(data, reverse) {
  const s = data.filter((v) => isNum(v) && v > 0).sort((x, y) => x - y);
  if (!s.length) return {};
  const lo = s[Math.floor(0.01 * (s.length - 1))], hi = s[Math.floor((reverse ? 0.98 : 0.995) * (s.length - 1))];
  const pad = Math.max((hi - lo) * 0.12, 1);
  return { min: Math.max(0, lo - pad), max: hi + pad };
}

function vdotJS(d, t) {
  const m = t / 60, v = d / m;
  return (-4.6 + 0.182258 * v + 0.000104 * v * v) / (0.8 + 0.1894393 * Math.exp(-0.012778 * m) + 0.2989558 * Math.exp(-0.1932605 * m));
}
const e1rmJS = (w, r) => (r > 1 ? (w * (1 + r / 30) + (w * 36) / (37 - r)) / 2 : w);

// ================================================================== Running
async function renderRunning(app) {
  const [d, ov] = await Promise.all([api("/api/running"), api("/api/overview")]);
  const R = d.runs, P = d.paces;
  if (!R.length) return emptyPage(app, "running", "Running", "Your engine and your speed", "No runs yet",
    "Record a run with GPS on your watch and sync. Your paces, race predictions, personal bests and fitness trends build from the first one.");
  const garminPR = (dist) => d.garmin_prs.find((g) => g.sport === "running" && g.kind === "fastest" && Math.abs(g.distance_m - dist) < 2);
  const longest = d.garmin_prs.find((g) => g.sport === "running" && g.kind === "longest");
  const tot = d.lifetime_totals.find((t) => t.sport === "running");
  const lastRun = R[R.length - 1];
  const paceRows = P ? [
    ["Easy", `${fmt.pace(P.easy[0])}–${fmt.pace(P.easy[1])}`, "Most of your running (~80%). Builds the aerobic base and durability."],
    ["Marathon", fmt.pace(P.marathon), "Long steady efforts at goal marathon pace."],
    ["Threshold", fmt.pace(P.threshold), "\"Comfortably hard\". 20–40 min total, e.g. 4 × 8 min with 1 min rest."],
    ["Interval", fmt.pace(P.interval), "3–5 min repeats with equal recovery. Raises VO₂max."],
    ["Repetition", fmt.pace(P.repetition), "200–400 m fast reps with full rest. Speed and form."],
  ] : [];
  const hasGarmin = d.predictions.some((p) => isNum(p.garmin));
  const two = (k) => R.filter((r) => r.km >= 2 && isNum(r[k]) && r[k] > 0).length >= 2;
  const FORM = [["cadence", card(term("cadence"), "", canvas("cad", "short")), "cadence"], ["gct_ms", card(term("gct"), "", canvas("gct", "short")), "ground contact"],
    ["vo_mm", card(term("vo"), "", canvas("vo", "short")), "bounce"], ["step_mm", card("Step length", "", canvas("step", "short")), "step length"]];
  const formCards = FORM.filter(([k]) => two(k)), formMissing = FORM.filter(([k]) => !two(k)).map((f) => f[2]);
  app.innerHTML = `
    ${phero({ eyebrow: "Running", title: "Your engine and your speed", topic: "running",
      text: `${R.length} run${R.length === 1 ? "" : "s"}${lastRun ? `, the last one on ${fmt.dshort(lastRun.date)}` : ""}. Paces, race predictions and whether your aerobic fitness is moving.`,
      stats: [[fmt.n(d.vdot, 1), term("vdot", "Race fitness"), d.vdot_source ? `from ${fmt.km(d.vdot_source.distance_m, 0)} in ${fmt.dur(d.vdot_source.time_s)}` : ""],
        [fmt.n(lastRun ? lastRun.vo2max : null, 1), term("vo2max"), "watch estimate"],
        [d.critical_speed ? unit(fmt.paceSpeed(d.critical_speed)) : "–", term("cs"), d.d_prime ? `plus ${fmt.n(d.d_prime)} m above it` : ""],
        tot ? [fmt.n(tot.distance_m / 1000) + "<small>km</small>", "on this watch", `${tot.sessions} runs${longest ? ` · longest ${fmt.km(longest.value, 1)}` : ""}`]
          : [unit(fmt.km(sum(R.map((r) => r.km * 1000)), 0)), "run in Zmena", `${R.length} runs`]] })}
    ${insightCard(ov.insights, "running")}
    ${section("Your paces", "per km, from your current race fitness (Daniels)")}
    ${paceRows.length ? `<div class="zones">${paceRows.map((r, i) => `<div class="zone" style="--zc:var(--seq-${i + 1})"><div class="zn">${["Conversational", "Steady", "Comfortably hard", "Hard", "Fast and relaxed"][i]}</div><b>${r[0]}</b>
      <div class="zbpm">${r[1]}<small> /km</small></div><p class="muted">${esc(r[2])}</p></div>`).join("")}</div>` : card("", "", `<p class="muted" style="margin:0">Run a hard 3–10 km effort and Zmena sets your paces from it.</p>`)}
    ${card("Race predictions", `${hasGarmin ? "Three" : "Two"} independent models: when they agree, trust them. Half and full marathon assume you've done the long-run training.`,
      table(["Race", "Zmena (VDOT)", "Riegel", ...(hasGarmin ? ["Garmin"] : [])], d.predictions.map((p) => ({ cells: [`<b>${p.label}</b>`, fmt.dur(p.vdot), fmt.dur(p.riegel), ...(hasGarmin ? [fmt.dur(p.garmin)] : [])] })), { numCols: hasGarmin ? [1, 2, 3] : [1, 2] }), "preds")}
    ${section("Personal bests", "found anywhere inside your runs, second by second")}
    ${d.prs.length ? `<div class="prs">${d.prs.map((p) => { const g = garminPR(p.distance_m), fresh = p.recent && Math.abs(p.recent.time_s - p.best.time_s) < 1;
      return `<a class="pr t-running" href="#/activity/${p.best.activity_id}"><span class="pr-d">${esc(p.label)}</span><b>${fmt.dur(p.best.time_s)}</b>
        <span class="pr-p">${fmt.pace(p.best.time_s / (p.distance_m / 1000))} /km · ${fmt.dshort(p.best.date)}</span>
        <span class="pr-n">${fresh ? `<i class="pr-new">Set in the last 90 days</i>` : `last 90 days ${p.recent ? fmt.dur(p.recent.time_s) : "–"}`}${g ? ` · watch ${fmt.dur(g.value)}` : ""}</span></a>`; }).join("")}</div>`
      : card("", "", `<p class="muted" style="margin:0">Run 1 km or more with GPS and your best efforts appear here.</p>`)}
    ${section("Is it working?")}
    <div class="grid g2">
      ${card("Aerobic fitness", "Garmin's VO₂max estimate vs what your runs demonstrate (same unit)",
        legend([[seriesColor(1), "Garmin VO₂max"], [seriesColor(2), "VDOT of the run's best stretch"]]) + canvas("vo2"))}
      ${card(term("ef", "Efficiency"), "Speed per heartbeat on each run. An upward trend = aerobic fitness improving.", canvas("ef"))}
      ${card(term("decoupling", "Heart-rate drift"), "Steady runs of 20+ min (intervals are skipped). Shaded = under 5%, a solid aerobic effort.", canvas("dec"))}
      ${card("Weekly distance", "km per week", canvas("wkm"))}
    </div>
    ${section("Running form", "averages per run · watch measures these from wrist motion")}
    ${formCards.length ? `<div class="grid g4">${formCards.map((f) => f[1]).join("")}</div>` : ""}
    ${formMissing.length ? `<p class="muted small form-miss">Not measured by your watch: ${esc(formMissing.join(", "))}. These need a chest strap or running pod.</p>` : ""}
    <details class="fold"><summary><span class="fold-t">All ${R.length} runs</span><span class="fold-s">Pace, grade-adjusted pace, heart rate, efficiency, drift and cadence for every run. Click one to open it.</span></summary>
    ${card("", "", table(["Date", "Distance", "Time", "Pace", "Grade-adj.", "Avg HR", "Efficiency", "HR drift", "Cadence"],
      R.slice().reverse().map((r) => ({ __row: r.id, cells: [fmt.dshort(r.date), fmt.n(r.km, 2) + " km", fmt.dur(r.moving_s), fmt.paceSpeed(r.speed), fmt.paceSpeed(r.gap),
        r.hr ?? "–", fmt.n(r.ef, 2), isNum(r.decoupling) ? fmt.n(r.decoupling, 1) + "%" : "–", fmt.n(r.cadence)] })),
      { numCols: [1, 2, 3, 4, 5, 6, 7, 8], onclick: go }))}</details>`;

  const R2 = R.filter((r) => r.km >= 2); // trend charts skip warm-up fragments and test files
  const lbl = R2.map((r) => fmt.dshort(r.date)), c1 = seriesColor(1);
  const runs = (rs) => ({ dates: rs.map((r) => r.date), ids: rs.map((r) => r.id) }), rm = runs(R2); // each point is a run: click opens it
  chart("vo2", "line", lbl, [line("Garmin VO₂max", R2.map((r) => r.vo2max), c1), dots("VDOT", R2.map((r) => r.vdot), seriesColor(2))], options({}), rm);
  chart("ef", "line", lbl, [trendLine("Efficiency", R2.map((r) => r.ef), c1)], options({ yFmt: (v) => fmt.n(v, 2) }), rm);
  const DR = R2.filter((r) => isNum(r.decoupling));
  chart("dec", "bar", DR.map((r) => fmt.dshort(r.date)), [bars("HR drift", DR.map((r) => r.decoupling), c1)],
    options({ yFmt: (v) => fmt.n(v, 0) + "%", band: { from: 0, to: 5, color: alpha(css("--good"), 0.12) } }), runs(DR));
  const wk = {};
  R.forEach((r) => { const dt = new Date(r.date + "T12:00:00"); dt.setDate(dt.getDate() - ((dt.getDay() + 6) % 7)); const k = dt.toISOString().slice(0, 10); wk[k] = (wk[k] || 0) + r.km; });
  const wkeys = Object.keys(wk).sort();
  chart("wkm", "bar", wkeys.map(fmt.dshort), [bars("Distance", wkeys.map((k) => wk[k]), c1)], options({ yFmt: (v) => fmt.n(v, 0) + " km" }), { dates: wkeys });
  if (two("cadence")) chart("cad", "line", lbl, [trendLine("Cadence", R2.map((r) => r.cadence), c1)], options({ xMax: 3, yTicks: 4 }), rm);
  if (two("gct_ms")) chart("gct", "line", lbl, [trendLine("Ground contact", R2.map((r) => r.gct_ms), c1)], options({ xMax: 3, yTicks: 4, yFmt: (v) => fmt.n(v) + " ms" }), rm);
  if (two("vo_mm")) chart("vo", "line", lbl, [trendLine("Bounce", R2.map((r) => r.vo_mm && r.vo_mm / 10), c1)], options({ xMax: 3, yTicks: 4, yFmt: (v) => fmt.n(v, 1) + " cm" }), rm);
  if (two("step_mm")) chart("step", "line", lbl, [trendLine("Step length", R2.map((r) => r.step_mm && r.step_mm / 1000), c1)], options({ xMax: 3, yTicks: 4, yFmt: (v) => fmt.n(v, 2) + " m" }), rm);
}

// ================================================================== Strength
async function renderStrength(app) {
  const [d, ov] = await Promise.all([api("/api/strength"), api("/api/overview")]);
  const E = d.exercises, S = d.sessions;
  if (!S.length) return emptyPage(app, "strength", "Strength", "Every set, every lift", "No strength sessions yet",
    "Start a Strength activity on your watch and pick the exercise for each set. Estimated 1-rep maxes, weekly volume and your progress per lift appear after the first sync.");
  const totalSets = sum(E.map((e) => e.sets));
  const unl = E.find((e) => e.name === "unlabeled");
  const named = E.filter((e) => e.name !== "unlabeled" && e.e1rm_history.length);
  const last4 = S.filter((s) => Date.now() - new Date(s.date + "T12:00:00") < 28 * 864e5);
  app.innerHTML = `
    ${phero({ eyebrow: "Strength", title: "Every set, every lift", topic: "strength",
      text: "Reps, weight and rest from your watch, with estimated 1-rep maxes and weekly volume.",
      stats: [[last4.length, "sessions", `last 4 weeks · ${fmt.n(last4.length / 4, 1)} a week`],
        [fmt.n(sum(last4.map((s) => s.volume)) / 1000, 1) + "<small>t</small>", term("volume"), "last 4 weeks"],
        [fmt.n(totalSets), "sets logged", `${S.length} sessions in total`],
        [unl && totalSets ? fmt.n((unl.sets / totalSets) * 100) + "<small>%</small>" : "0<small>%</small>", "sets without a name", "pick the exercise on the watch"]] })}
    ${insightCard(ov.insights, "strength")}
    ${section("Progress")}
    <div class="grid g2">
      ${card(term("e1rm", "Strength progression"), `Best estimated 1-rep max per session &nbsp;<select id="ex">${named.map((e) => `<option value="${esc(e.name)}">${esc(e.name.replace(/_/g, " "))}</option>`).join("")}</select>`, canvas("e1rm"))}
      ${card(term("volume", "Weekly volume"), "Tonnes lifted per week", canvas("wvol"))}
    </div>
    ${section("Exercises", "names as labelled on the watch · line = best estimated 1RM per session")}
    <div class="lifts">${E.map((e) => { const h = e.e1rm_history || [], first = h.length ? h[0][1] : null, ch = h.length > 1 ? e.best_e1rm - first : null;
      return `<div class="lift t-strength${e.name === "unlabeled" ? " unl" : ""}"><div class="lf-h"><b>${esc(e.name === "unlabeled" ? "Unlabeled sets" : exName(e.name))}</b><span>last ${fmt.dshort(e.last)}</span></div>
        <div class="lf-v">${e.best_e1rm ? `<b>${fmt.n(e.best_e1rm, 1)}<small>kg</small></b><span>best est. 1RM${isNum(ch) && Math.abs(ch) >= 0.5 ? ` · <em class="${ch > 0 ? "delta-up" : "delta-down"}">${fmt.signed(ch, 1)} kg since ${fmt.dshort(h[0][0])}</em>` : ""}</span>`
          : `<b>${fmt.n(e.reps)}</b><span>reps in total</span>`}</div>
        ${h.length > 1 ? `<div class="lf-sp">${trendSpark(h.map(([, v]) => v), seriesColor(2), { label: `${exName(e.name)} estimated 1RM over time` })}</div>` : ""}
        <div class="lf-f"><span>${e.sets} sets · ${fmt.n(e.reps)} reps</span><span>${e.volume ? `${fmt.n(e.volume / 1000, 1)} t` : "bodyweight"}${e.best_weight ? ` · top ${e.best_weight} kg` : ""}</span></div></div>`; }).join("")}</div>
    <details class="fold"><summary><span class="fold-t">All ${S.length} sessions</span><span class="fold-s">Duration, sets, reps, volume and load for every strength session. Click one to open it.</span></summary>
    ${card("", "", table(["Date", "Duration", "Sets", "Reps", "Volume", "Avg HR", "Load"], S.slice().reverse().map((s) => ({
      __row: s.id, cells: [fmt.dshort(s.date), fmt.n(s.min) + " min", s.sets ?? "–", s.reps ?? "–", s.volume ? fmt.n(s.volume) + " kg" : "–", s.hr ?? "–", fmt.n(s.load)] })),
      { numCols: [1, 2, 3, 4, 5, 6], onclick: go }))}</details>`;
  const drawEx = () => {
    charts = charts.filter((c) => { if (c.canvas.id === "e1rm") { c.destroy(); return false; } return true; });
    const e = named.find((x) => x.name === $("#ex").value);
    if (e) chart("e1rm", "line", e.e1rm_history.map(([dd]) => fmt.dshort(dd)), [trendLine("Best est. 1RM", e.e1rm_history.map(([, v]) => v), seriesColor(2))],
      options({ yFmt: (v) => fmt.n(v, 0) + " kg" }), { dates: e.e1rm_history.map(([dd]) => dd), name: `${e.name} estimated 1RM` });
  };
  if (named.length) { $("#ex").addEventListener("change", drawEx); drawEx(); }
  const wv = d.weekly_volume;
  chart("wvol", "bar", wv.map(([w]) => fmt.dshort(w)), [bars("Volume", wv.map(([, v]) => v), seriesColor(2))], options({ yFmt: (v) => fmt.n(v / 1000, 1) + " t" }),
    { dates: wv.map(([w]) => w), range: "6M" });
}

// ================================================================== Recovery
async function renderHealth(app) {
  const [d, ov, rec] = await Promise.all([api("/api/health"), api("/api/overview"), api("/api/recovery")]);
  const D = d.days, last = D[D.length - 1] || {}, I = d.intraday;
  const stageColors = { deep: css("--seq-5"), light: css("--seq-2"), rem: css("--series-7"), awake: css("--series-4") };
  const st = last.sleep_stages || {};
  const sleepParts = ["deep", "light", "rem", "awake"].map((k) => ({ value: st[k] || 0, color: stageColors[k],
    ink: k === "awake" || k === "light" ? "#0b0b0b" : "#fff", label: k === "rem" ? "REM" : k[0].toUpperCase() + k.slice(1), text: fmt.hmin((st[k] || 0) * 60) }));
  const scores = last.sleep_scores ? Object.entries(last.sleep_scores).filter(([, v]) => isNum(v)).map(([k, v]) =>
    `<div><div class="lbl"><span>${k.replace("_score", "").replace(/^\w/, (c) => c.toUpperCase())}</span><b>${v}</b></div><div class="meter"><span style="width:${v}%"></span></div></div>`).join("") : "";
  const multi = D.length > 1;
  const hrvLevel = last.hrv_status === "balanced" ? ["good", "Balanced"] : last.hrv_status ? ["warning", last.hrv_status] : null;
  const rhrDiff = isNum(last.rhr) && isNum(last.rhr_7d) ? last.rhr - last.rhr_7d : null;
  const c1 = seriesColor(1);
  const stagesKnown = sleepParts.some((x) => x.value > 0), has = (k) => !!(I[k] && I[k].length);
  const NIGHT = [ // [name, card, has data]
    ["Sleep stages", card(stagesKnown ? "Sleep stages" : "Sleep score", "", (stagesKnown ? segmented(sleepParts) : "") + (scores ? `<div class="mini-bars"${stagesKnown ? ` style="margin-top:16px"` : ""}>${scores}</div>` : "")), stagesKnown || !!scores],
    ["sleep timeline", card("Sleep timeline", "", canvas("hyp", "short")), has("sleep")],
    ["HRV during sleep", card(term("hrv", "HRV during sleep"), "5-minute readings · shaded = your normal range", canvas("ihrv", "short")), has("hrv")],
    ["heart rate", card("Heart rate", "Around last night", canvas("ihr", "short")), has("hr")],
    ["stress", card("Stress", "0–25 resting, 26–50 low, 51–75 medium, 76+ high", canvas("istress", "short")), has("stress")],
    ["breathing rate and blood oxygen", card("Breathing rate and blood oxygen", `SpO₂ avg ${isNum(last.spo2) ? last.spo2 + "%" : "–"} · breathing avg ${isNum(last.resp) ? last.resp + " /min" : "–"}`,
      (has("resp") ? canvas("iresp", "xs") : "") + (has("resp") && has("spo2") ? `<div style="height:10px"></div>` : "") + (has("spo2") ? canvas("ispo2", "xs") : "")), has("resp") || has("spo2")],
  ];
  const seen = (k) => D.filter((x) => isNum(x[k])).length >= 2; // a trend needs two points
  const trends = [["rhr", card(term("rhr"), "", canvas("trhr", "short"))], ["hrv", card(term("hrv"), "Nightly average · shaded = normal range", canvas("thrv", "short"))],
    ["sleep_score", card("Sleep score", "", canvas("tsleep", "short"))], ["stress", card("Daily stress", "", canvas("tstress", "short"))]].filter(([k]) => seen(k));
  const night = NIGHT.filter((x) => x[2]), missing = NIGHT.filter((x) => !x[2]).map((x, i) => (i ? x[0] : x[0][0].toUpperCase() + x[0].slice(1)));

  app.innerHTML = `
    ${phero({ eyebrow: "Recovery", title: "Sleep, HRV and the last 1%", topic: "recovery",
      text: `Your watch keeps only about the last day of this data; Zmena keeps it all. Sync every day or two: ${D.length} day${D.length === 1 ? "" : "s"} collected so far.`,
      stats: [[(last.hrv ?? "–") + "<small>ms</small>", term("hrv", "overnight HRV"), (hrvLevel ? chip(...hrvLevel) : "") + (last.hrv_baseline ? ` normal ${last.hrv_baseline[0]}–${last.hrv_baseline[1]}` : "")],
        [(last.rhr ?? "–") + "<small>bpm</small>", term("rhr"), isNum(rhrDiff) ? `${fmt.signed(rhrDiff)} vs 7-day average` : ""],
        [isNum(last.sleep_h) ? fmt.n(last.sleep_h, 1) + "<small>h</small>" : "–", "sleep", isNum(last.sleep_score) ? `score ${last.sleep_score} · ` + (last.sleep_h < 7 ? chip("warning", "Short") : chip("good", "Enough")) : ""],
        [last.stress ?? "–", "all-day stress", isNum(last.stress) ? chip(...(last.stress <= 25 ? ["good", "Resting"] : last.stress <= 50 ? ["info", "Low"] : last.stress <= 75 ? ["warning", "Medium"] : ["critical", "High"])) : "no reading"]] })}
    ${insightCard(ov.insights, "recovery")}
    ${section("Last night", d.intraday_date ? fmt.dshort(d.intraday_date) : "")}
    ${night.length ? `<div class="grid g2">${night.map((x) => x[1]).join("")}</div>` : ""}
    ${missing.length ? `<div class="card nodata"><span class="sbadge off">${glyph("rest")}</span><div><b>${night.length ? "Not recorded last night" : "No overnight data yet"}</b>
      <p class="muted">${esc(missing.join(", "))}. ${night.length ? "The watch records these only when it's worn overnight and synced the next day." : "Wear the watch to sleep, then sync in the morning: sleep stages, overnight HRV, heart rate and stress appear here."}</p></div></div>` : ""}
    ${section("Recovery practices", "Sauna, cold, mobility, massage, breathing")}
    <div id="rp"></div>
    ${multi && trends.length ? section("Trends") + `<div class="grid g2">${trends.map((t) => t[1]).join("")}</div>` : ""}
    ${section("What each practice does", "Graded like the Library: what it helps, what it doesn't, and what we're unsure of")}
    ${practiceEvidence(rec)}`;

  mountPractices(rec);
  const tl = (arr) => arr.map(([t]) => fmt.hm(t));
  if (has("hr")) chart("ihr", "line", tl(I.hr), [line("Heart rate", I.hr.map(([, v]) => v), c1)], options({ yFmt: (v) => fmt.n(v) + " bpm", yTicks: 4 }));
  if (has("stress")) chart("istress", "bar", tl(I.stress), [{ ...bars("Stress", I.stress.map(([, v]) => v), c1), borderRadius: 1 }], options({ max: 100, yTicks: 4 }));
  if (has("hrv")) {
    const b = last.hrv_baseline;
    chart("ihrv", "line", tl(I.hrv), [line("HRV", I.hrv.map(([, v]) => v), c1)],
      options({ yFmt: (v) => fmt.n(v) + " ms", yTicks: 4, band: b ? { from: b[0], to: b[1], color: alpha(css("--good"), 0.12) } : undefined }));
  }
  if (has("resp")) chart("iresp", "line", tl(I.resp), [line("Breathing", I.resp.map(([, v]) => v), c1)], options({ yTicks: 3, yFmt: (v) => fmt.n(v) + "/min" }));
  if (has("spo2")) chart("ispo2", "line", tl(I.spo2), [dots("SpO₂", I.spo2.map(([, v]) => v), c1)], options({ max: 100, yTicks: 3, yFmt: (v) => fmt.n(v) + "%" }));
  if (has("sleep")) {
    const lv = { awake: 3, rem: 2, light: 1, deep: 0 }, names = ["Deep", "Light", "REM", "Awake"], pts = [];
    I.sleep.forEach(([t, l], k) => { pts.push([t, lv[l] ?? null]); const nx = I.sleep[k + 1]; if (nx) pts.push([nx[0] - 1, lv[l] ?? null]); });
    chart("hyp", "line", pts.map(([t]) => fmt.hm(t)), [{ ...line("Stage", pts.map(([, v]) => v), c1), tension: 0, stepped: true }],
      options({ min: -0.2, max: 3.2, yTicks: 4, yFmt: (v) => names[Math.round(v)] ?? "" }));
  }
  if (multi) {
    const dl = D.map((x) => fmt.dshort(x.date)), b = last.hrv_baseline, dm = { dates: D.map((x) => x.date) };
    if (seen("rhr")) chart("trhr", "line", dl, [trendLine("Resting HR", D.map((x) => x.rhr), c1)], options({}), dm);
    if (seen("hrv")) chart("thrv", "line", dl, [trendLine("HRV", D.map((x) => x.hrv), c1)], options({ band: b ? { from: b[0], to: b[1], color: alpha(css("--good"), 0.12) } : undefined }), dm);
    if (seen("sleep_score")) chart("tsleep", "bar", dl, [bars("Sleep score", D.map((x) => x.sleep_score), c1)], options({ max: 100 }), dm);
    if (seen("stress")) chart("tstress", "bar", dl, [bars("Stress", D.map((x) => x.stress), c1)], options({ max: 100 }), dm);
  }
}

// ================================================================== recovery practices
// Fixed colour per practice. The stacking order was checked with the palette validator: no two neighbours
// confusable with colour-blindness, in light or dark. Breathwork keeps its sport colour; mobility shares yoga's.
const PRACTICES = [
  { key: "sauna", slot: 8, glyph: "sauna", def: 20 }, { key: "cold", slot: 1, glyph: "cold", def: 10 },
  { key: "breathwork", slot: 3, glyph: "breathing", def: 10 }, { key: "mobility", slot: 4, glyph: "yoga", def: 15 },
  { key: "soft_tissue", slot: 5, glyph: "roller", def: 10 }];
const practiceBadge = (k) => { const p = PRACTICES.find((x) => x.key === k) || PRACTICES[0];
  return `<span class="sbadge" style="--sc:var(--series-${p.slot})">${glyph(p.glyph)}</span>`; };
const isoDay = (dt) => new Date(dt.getTime() - dt.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
let rpChart = null;

function practiceName(R, k) { return (R.practices.items.find((p) => p.kind === k) || {}).name || k; }

function practicesBody(R) {
  const S = R.summary, now = new Date(), today = isoDay(now), min = isoDay(new Date(now.getTime() - 364 * 864e5));
  const any = Object.values(S.minutes).some((v) => v.some((x) => x > 0));
  const quick = `<div class="rq">
    <div class="rq-kinds" role="group" aria-label="Practice">${PRACTICES.map((p, i) => `<button type="button" class="rq-k" data-k="${p.key}" aria-pressed="${!i}">${practiceBadge(p.key)}<span>${esc(practiceName(R, p.key))}</span></button>`).join("")}</div>
    <div class="rq-row"><span class="rq-l" id="rq-ml">Minutes</span><div class="rq-seg" role="group" aria-labelledby="rq-ml">${[5, 10, 15, 20, 30].map((m) => `<button type="button" data-m="${m}" aria-pressed="false">${m}</button>`).join("")}</div>
      <input id="rq-min" type="number" min="1" max="240" step="1" inputmode="numeric" aria-labelledby="rq-ml"></div>
    <div class="rq-row"><label class="rq-l" for="rq-date">When</label><input id="rq-date" type="date" min="${min}" max="${today}" value="${today}"></div>
    <div class="rq-row rq-go"><button class="btn" id="rq-go" type="button">Log it</button><span class="rq-msg small" role="status"></span></div></div>`;
  const tot7 = sum(Object.values(S.last7)), wk = PRACTICES.filter((p) => S.last7[p.key] > 0);
  const watch = S.watch_kinds.length ? `Yoga and breathwork from your watch count automatically.` : `Yoga and breathwork recorded on your watch count automatically.`;
  const tips = R.advice.map((a) => `<div class="rp-tip">${practiceBadge(a.kind)}<p>${esc(a.text)}</p>${gradeBadge(a.grade, R.practices.grades)}</div>`).join("");
  const log = R.log.length ? `<details class="fold"><summary><span class="fold-t">Your log</span><span class="fold-s">${R.log.length} entr${R.log.length === 1 ? "y" : "ies"} in 8 weeks · ${esc(watch)}</span></summary>
    <div class="card"><ul class="rp-log">${R.log.map((e) => `<li>${practiceBadge(e.kind)}<b>${esc(practiceName(R, e.kind))}</b><span>${fmt.n(e.minutes)} min</span><span class="muted">${esc(fmt.dshort(e.date))}</span>
      <button type="button" class="cbtn" data-del="${esc(e.id)}" aria-label="Delete ${esc(practiceName(R, e.kind))}, ${esc(fmt.dshort(e.date))}" title="Delete">×</button></li>`).join("")}</ul></div></details>` : "";
  return `<div class="rp-order">${glyph("rest")}<p><b>Sleep and food come first.</b> ${esc(R.practices.order.replace(/^Sleep and food[^.]*\.\s*/, ""))}</p></div>
    <div class="grid ${any ? "g2" : ""}">
      ${card("Log a session", "What the watch can't see: a sauna, a cold plunge, a stretch.", quick)}
      ${any ? card("Last 8 weeks", tot7 ? `${fmt.n(tot7)} min in the last 7 days${wk.length ? ": " + wk.map((p) => esc(practiceName(R, p.key)).toLowerCase()).join(", ") : ""}` : "Minutes per week, your log and the watch together", canvas("rpw")) : ""}
    </div>
    ${tips ? `<div class="rp-tips">${tips}</div>` : ""}${log}`;
}

function practiceEvidence(R) {
  const S = R.summary;
  return `<div class="prcs">${PRACTICES.map(({ key, slot }) => { const p = R.practices.items.find((x) => x.kind === key); if (!p) return "";
    const mine = S.last28[key];
    return `<article class="prc" style="--sc:var(--series-${slot})"><header>${practiceBadge(key)}<h3>${esc(p.name)}</h3>${gradeBadge(p.grade, R.practices.grades)}</header>
      <p class="prc-claim">${esc(p.claim)}</p>
      <dl><div><dt>Dose</dt><dd>${esc(p.dose)}</dd></div><div><dt>When</dt><dd>${esc(p.timing)}</dd></div></dl>
      ${p.caveat ? `<p class="prc-cav"><b>What's uncertain.</b> ${esc(p.caveat)}</p>` : ""}
      <footer><span class="prc-you">${mine ? `You: <b>${fmt.n(mine)} min</b> in 28 days` : "Not in your last 28 days"}</span>
        <details class="prc-src"><summary>${p.sources.length} stud${p.sources.length === 1 ? "y" : "ies"}</summary><ul>${p.sources.map((s) =>
          `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.cite)}</a><span>${esc(s.finding)}</span></li>`).join("")}</ul></details></footer></article>`; }).join("")}</div>`;
}

function mountPractices(R, msgText = "") {
  const box = $("#rp");
  if (!box) return;
  if (rpChart && charts.includes(rpChart)) { charts = charts.filter((c) => c !== rpChart); rpChart.destroy(); }
  rpChart = null;
  box.innerHTML = practicesBody(R);
  const S = R.summary, used = PRACTICES.filter((p) => S.minutes[p.key].some((x) => x > 0));
  if (used.length) rpChart = chart("rpw", "bar", S.weeks.map(fmt.dshort), used.map((p) => bars(practiceName(R, p.key), S.minutes[p.key], seriesColor(p.slot), true)),
    options({ stacked: true, legend: used.length > 1, yFmt: (v) => fmt.n(v) + " min", tipTitle: (it) => `Week of ${it[0].label}` }));
  const q = box.querySelector(".rq"), minIn = $("#rq-min"), msg = box.querySelector(".rq-msg"), go = $("#rq-go");
  let kind = PRACTICES[0].key;
  const pressMin = () => q.querySelectorAll("[data-m]").forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.m) === Number(minIn.value))));
  const setMin = (m) => { minIn.value = m; pressMin(); };
  setMin(PRACTICES[0].def);
  if (msgText) { msg.textContent = msgText; msg.classList.add("ok"); }
  q.querySelectorAll(".rq-k").forEach((b) => b.addEventListener("click", () => {
    kind = b.dataset.k;
    q.querySelectorAll(".rq-k").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    setMin(PRACTICES.find((p) => p.key === kind).def);
  }));
  q.querySelectorAll("[data-m]").forEach((b) => b.addEventListener("click", () => setMin(b.dataset.m)));
  minIn.addEventListener("input", pressMin);
  go.addEventListener("click", async () => {
    const day = $("#rq-date").value, mins = Number(minIn.value);
    msg.classList.remove("ok", "bad");
    if (!(mins >= 1 && mins <= 240)) { msg.textContent = "Minutes: 1 to 240."; msg.classList.add("bad"); minIn.focus(); return; }
    go.disabled = true;
    const res = await post("/api/recovery/log", { kind, minutes: mins, date: day || undefined }).catch(() => null);
    if (!res || !res.ok) {
      go.disabled = false;
      const e = res ? await res.json().catch(() => ({})) : {};
      msg.textContent = `Not saved: ${e.detail || "Zmena isn't running"}.`; msg.classList.add("bad"); return;
    }
    const fresh = await api("/api/recovery");
    const when = day === isoDay(new Date()) ? "today" : fmt.dshort(day);
    mountPractices(fresh, `Logged: ${practiceName(fresh, kind).toLowerCase()}, ${fmt.n(mins)} min, ${when}.`);
    const k = $(`#rp .rq-k[data-k="${kind}"]`); if (k) k.click();
    $("#rq-go").focus({ preventScroll: true });
  });
  box.querySelectorAll("[data-del]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    const res = await post(`/api/recovery/log/${encodeURIComponent(b.dataset.del)}`, null, "DELETE").catch(() => null);
    if (!res || !res.ok) { b.disabled = false; return; }
    mountPractices(await api("/api/recovery"), "Deleted.");
    const f = $("#rp details.fold"); if (f) f.open = true;
  }));
}

// ================================================================== Nutrition
async function renderNutrition(app) {
  const [d, ov] = await Promise.all([api("/api/nutrition"), api("/api/overview")]);
  const D = d.days, a7 = d.avg7, p = d.profile;
  const weight = d.latest_trend || p.weight_kg;
  const drop = `<div class="dropzone" id="drop"><b>Drop a MacroFactor export here</b>or click to choose a file (.xlsx or .csv)
      <input type="file" id="file" accept=".xlsx,.xlsm,.csv" hidden></div><div id="drop-msg" class="muted" style="margin-top:10px"></div>`;
  const how = `<ol class="steps"><li>In MacroFactor, open <b>More → Data Management → Data Export</b> (wording may vary by version).</li>
      <li>Export to a spreadsheet and send it to this computer.</li><li>Drop it above. Re-import any time — days are updated, never duplicated.</li></ol>`;

  if (!D.length) {
    app.innerHTML = `${phero({ eyebrow: "Nutrition", title: "Fuel for the work", topic: "nutrition", text: "Food, body weight and energy balance next to your training, from your MacroFactor export." })}
      <div class="grid g2">${card("Connect MacroFactor", "MacroFactor has no public API, so Zmena reads its data export.", drop + how)}
      ${card("What you'll get", "", `<ul class="steps"><li><b>Energy balance</b> — intake vs MacroFactor's expenditure, next to your training load</li>
        <li><b>Protein per kg</b> against the 1.6 g/kg muscle-building target</li><li><b>Weight trend</b> and weekly rate, with a warning when loss is fast enough to cost muscle</li>
        <li><b>Fuel vs training</b> — are your hardest weeks under-fuelled?</li></ul>`)}</div>`;
    wireDrop();
    return;
  }
  const bal = isNum(a7.kcal) && isNum(a7.expenditure) ? a7.kcal - a7.expenditure : null;
  const gkg = isNum(a7.protein) && weight ? a7.protein / weight : null;
  const macroK = isNum(a7.protein) ? [a7.protein * 4, (a7.carbs || 0) * 4, (a7.fat || 0) * 9] : null;
  const lbl = D.map((x) => fmt.dshort(x.date));
  app.innerHTML = `
    ${phero({ eyebrow: "Nutrition", title: "Fuel for the work", topic: "nutrition",
      text: `${D.length} days from MacroFactor, the last on ${fmt.dshort(D[D.length - 1].date)}. Averages are over the last 7 days.`,
      stats: [[fmt.n(a7.kcal) + "<small>kcal</small>", "eaten a day", isNum(a7.expenditure) ? `burning ~${fmt.n(a7.expenditure)} kcal` : ""],
        [isNum(bal) ? fmt.signed(bal) + "<small>kcal</small>" : "–", term("balance"), isNum(bal) ? chip(...(bal < -750 ? ["warning", "Large deficit"] : bal < -150 ? ["info", "Deficit"] : bal > 400 ? ["warning", "Large surplus"] : bal > 150 ? ["info", "Surplus"] : ["good", "Maintenance"])) : ""],
        [isNum(gkg) ? fmt.n(gkg, 1) + "<small>g/kg</small>" : "–", term("protein"), isNum(gkg) ? `${fmt.n(a7.protein)} g/day · ` + chip(...(gkg >= 1.6 ? ["good", "On target"] : ["warning", "Below 1.6"])) : ""],
        [weight ? fmt.n(weight, 1) + "<small>kg</small>" : "–", "trend weight", isNum(d.weekly_rate_kg) ? `${fmt.signed(d.weekly_rate_kg, 2)} kg/week` : ""]] })}
    ${insightCard(ov.insights, "nutrition")}
    <div class="grid g2">
      ${card("Calories in vs out", "Daily intake and MacroFactor's expenditure estimate", legend([[seriesColor(1), "Eaten"], [seriesColor(2), "Expenditure"]]) + canvas("kcal"))}
      ${card("Body weight", "Daily scale weight (dots) and smoothed trend (line)", legend([[seriesColor(1), "Trend"], [seriesColor(3), "Scale"]]) + canvas("wt"))}
      ${card(term("protein", "Protein"), weight ? `Grams per day · shaded = 1.6–2.2 g/kg for your weight (${fmt.n(1.6 * weight)}–${fmt.n(2.2 * weight)} g)` : "Grams per day", canvas("prot"))}
      ${card(term("load", "Training load"), "Same days, for comparison with what you ate", canvas("tload"))}
    </div>
    ${macroK ? card("Where your calories come from", "7-day average", segmented([
      { value: macroK[0], color: seriesColor(1), label: "Protein", text: `${fmt.n(a7.protein)} g` },
      { value: macroK[1], color: seriesColor(4), ink: "#0b0b0b", label: "Carbs", text: `${fmt.n(a7.carbs)} g` },
      { value: macroK[2], color: seriesColor(2), label: "Fat", text: `${fmt.n(a7.fat)} g` }])) : ""}
    ${section("Update data")}${card("", "", drop)}`;
  const nm = { dates: D.map((x) => x.date) };
  chart("kcal", "line", lbl, [line("Eaten", D.map((x) => x.kcal), seriesColor(1)), line("Expenditure", D.map((x) => x.expenditure), seriesColor(2))], options({ yFmt: (v) => fmt.n(v) }), nm);
  chart("wt", "line", lbl, [line("Trend", D.map((x) => x.trend), seriesColor(1)), dots("Scale", D.map((x) => x.weight), seriesColor(3))], options({ yFmt: (v) => fmt.n(v, 1) + " kg" }), nm);
  chart("prot", "bar", lbl, [bars("Protein", D.map((x) => x.protein), seriesColor(1))],
    options({ yFmt: (v) => fmt.n(v) + " g", band: weight ? { from: 1.6 * weight, to: 2.2 * weight, color: alpha(css("--good"), 0.12) } : undefined }), nm);
  const LD = d.load || {}, lmap = Object.fromEntries((LD.dates || []).map((dd, k) => [dd, LD.load[k]]));
  chart("tload", "bar", lbl, [bars("Load", D.map((x) => lmap[x.date] ?? 0), seriesColor(1))], options({}), nm);
  wireDrop();
}
function wireDrop() {
  const dz = $("#drop"), input = $("#file"), msg = $("#drop-msg");
  if (!dz) return;
  const upload = async (f) => {
    msg.textContent = `Importing ${f.name}…`;
    const fd = new FormData(); fd.append("file", f);
    const r = await fetch("/api/import/nutrition", { method: "POST", body: fd });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { msg.textContent = j.detail || "Import failed"; return; }
    if (!j.sheets.length) { msg.textContent = "No recognisable columns found. Share the file's header row and we'll map it."; return; }
    msg.textContent = `Imported ${j.days} days.`;
    setTimeout(route, 600);
  };
  dz.addEventListener("click", () => input.click());
  input.addEventListener("change", () => input.files[0] && upload(input.files[0]));
  dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("over"); });
  dz.addEventListener("dragleave", () => dz.classList.remove("over"));
  dz.addEventListener("drop", (e) => { e.preventDefault(); dz.classList.remove("over"); if (e.dataTransfer.files[0]) upload(e.dataTransfer.files[0]); });
}

// ================================================================== Guide
async function renderTraining(app) {
  const [s, o] = await Promise.all([api("/api/science"), api("/api/overview")]);
  const p = s.profile, z = s.friel_zones.map(Math.round), k = s.karvonen_zones;
  const W = o.weekly.slice(-4);
  const low = sum(W.map((w) => w.low_s)), all = sum(W.map((w) => w.low_s + w.mid_s + w.high_s));
  const zc = zoneColors();
  const ZONES = [
    ["Recovery", `under ${z[0]}`, "Very easy, full conversation", "Warm-ups, recovery days"],
    ["Aerobic", `${z[0]}–${z[1] - 1}`, "Easy, can talk in sentences", "Most of your running: builds the base"],
    ["Tempo", `${z[1]}–${z[2] - 1}`, "Steady, short phrases", "Marathon-pace work; use sparingly"],
    ["Threshold", `${z[2]}–${z[3] - 1}`, "Comfortably hard", "Threshold intervals"],
    ["Max", `${z[3]}+`, "Hard, a few words", "VO₂max intervals, races"],
  ];
  app.innerHTML = `<div style="max-width:1100px">
    ${phero({ eyebrow: "Guide", title: "Your zones and your numbers", topic: "running",
      text: "The heart-rate zones your plan uses, how your time splits across them, and how every number in Zmena is calculated.",
      stats: [[p.lthr + "<small>bpm</small>", "threshold HR"], [p.hr_max + "<small>bpm</small>", "max HR"], [p.hr_rest + "<small>bpm</small>", "resting HR"]] })}
    ${section("Your heart-rate zones", "Friel, from your threshold heart rate")}
    <div class="zones">${ZONES.map((c, i) => `<div class="zone" style="--zc:${zc[i]}"><div class="zn">Zone ${i + 1}</div><b>${c[0]}</b>
      <div class="zbpm">${c[1]}<small> bpm</small></div><p>${c[2]}</p><p class="muted">${c[3]}</p></div>`).join("")}</div>
    <p class="muted small" style="margin-top:10px">Heart-rate-reserve (Karvonen) alternative: 60–70% = ${k[1]}–${k[2]}, 70–80% = ${k[2]}–${k[3]}, 80–90% = ${k[3]}–${k[4]} bpm.</p>
    ${section("How you've been training", "last 4 weeks, all activities with heart rate")}
    ${card("", "Research on endurance athletes (Seiler) finds ~80% of time easy and ~20% hard works best.", segmented([
      { value: low, color: zc[0], ink: "#0b0b0b", label: "Easy (zones 1–2)", text: fmt.hmin(low) },
      { value: sum(W.map((w) => w.mid_s)), color: zc[2], label: "Moderate (zone 3)", text: fmt.hmin(sum(W.map((w) => w.mid_s))) },
      { value: sum(W.map((w) => w.high_s)), color: zc[4], label: "Hard (zones 4–5)", text: fmt.hmin(sum(W.map((w) => w.high_s))) }]) +
      (all ? `<p class="muted" style="margin:10px 0 0">Note: strength and breathwork count here too, and their heart rate is mostly low.</p>` : ""))}
    ${section("How Zmena measures you", `${Object.keys(G).length} terms`)}
    <label class="lsearch gsearch"><svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="4.5"/><path d="m10.5 10.5 3.5 3.5"/></svg>
      <input id="g-q" type="search" placeholder="Find a term: form, VDOT, HRV…" aria-label="Search the glossary"></label>
    <div id="gloss">${GLOSS_GROUPS.map(([gname, topic, keys]) => `<section class="ggroup" data-group>
      <h3 class="area-h"><span class="gdot t-${topic}"></span>${gname}</h3>
      <div class="gterms">${keys.filter((key) => G[key]).map((key) => `<details class="gterm" data-text="${esc((G[key][0] + " " + G[key][1] + " " + G[key][2]).toLowerCase())}">
        <summary><b>${esc(G[key][0])}</b><span>${esc(G[key][1])}</span></summary><p class="how">${esc(G[key][2])}</p></details>`).join("")}</div></section>`).join("")}</div>
    <p class="empty" id="g-none" hidden>No term matches.</p>
  </div>`;
  $("#g-q").addEventListener("input", (e) => {
    const q = e.target.value.trim().toLowerCase();
    app.querySelectorAll(".gterm").forEach((t) => { t.hidden = !!q && !t.dataset.text.includes(q); });
    app.querySelectorAll("[data-group]").forEach((s) => { s.hidden = ![...s.querySelectorAll(".gterm")].some((t) => !t.hidden); });
    $("#g-none").hidden = !!app.querySelector(".gterm:not([hidden])");
  });
}
// The glossary in the order you meet it; every G key is listed once (checked in the browser test)
const GLOSS_GROUPS = [
  ["Readiness and load", "hybrid", ["readiness", "fitness", "fatigue", "form", "acwr", "load", "te", "trimp", "recovery"]],
  ["Running", "running", ["vo2max", "vdot", "cs", "ef", "decoupling", "gap", "ngp", "if", "pc", "cadence", "gct", "vo", "vr", "route_eff"]],
  ["Strength", "strength", ["e1rm", "volume"]],
  ["Recovery", "recovery", ["hrv", "rhr"]],
  ["Nutrition", "nutrition", ["balance", "protein"]],
];

// ================================================================== Profile (athlete shape)
/* Radar drawn as plain SVG so the page and the downloadable card share one renderer.
   Colours are passed in resolved (not CSS vars) so the SVG also works as a standalone image. */
function radarSVG(d, c, { size = 460, labels = true, hover = true, compare = true, attrs = 'width="100%"' } = {}) {
  const n = d.axes.length, cx = size / 2, cy = size / 2 + 4, R = size * 0.335;
  const ang = (i) => -Math.PI / 2 + (i * 2 * Math.PI) / n;
  const pt = (i, v) => [cx + Math.cos(ang(i)) * R * (v / 100), cy + Math.sin(ang(i)) * R * (v / 100)];
  const poly = (vals) => vals.map((v, i) => pt(i, v ?? 0).map((x) => x.toFixed(1)).join(",")).join(" ");
  let s = `<svg viewBox="0 0 ${size} ${size}" ${attrs} role="img" aria-label="Athlete shape radar chart" font-family="system-ui,-apple-system,'Segoe UI',sans-serif">`;
  for (const ring of [20, 40, 60, 80, 100]) s += `<polygon points="${poly(d.axes.map(() => ring))}" fill="none" stroke="${c.grid}" stroke-width="${ring === 100 ? 1.5 : 1}"/>`;
  d.axes.forEach((_, i) => { const [x, y] = pt(i, 100); s += `<line x1="${cx}" y1="${cy}" x2="${x}" y2="${y}" stroke="${c.grid}"/>`; });
  const now = d.axes.map((k) => d.now[k].score), then = d.axes.map((k) => d.then[k].score);
  if (compare && then.some(isNum)) { // only edges between two known scores: a missing past score is not a zero
    let path = "";
    then.forEach((v, i) => {
      const j = (i + 1) % n;
      if (isNum(v) && isNum(then[j])) { const [x0, y0] = pt(i, v), [x1, y1] = pt(j, then[j]); path += `M${x0.toFixed(1)},${y0.toFixed(1)}L${x1.toFixed(1)},${y1.toFixed(1)}`; }
    });
    s += `<path d="${path}" fill="none" stroke="${c.then}" stroke-width="1.75" stroke-dasharray="5 4" stroke-linecap="round"/>`;
  }
  if (d.goal_shape && Object.keys(d.goal_shape).length) // the target shape: thin solid outline, no fill
    s += `<polygon points="${poly(d.axes.map((k) => d.goal_shape[k] ?? 0))}" fill="none" stroke="${c.goal}" stroke-width="1.75" stroke-linejoin="round"/>`;
  s += `<polygon points="${poly(now)}" fill="${alpha(c.accent, 0.2)}" stroke="${c.accent}" stroke-width="2.25" stroke-linejoin="round"/>`;
  for (const ring of [20, 40, 60, 80]) { // ring values sit on a surface-coloured halo so lines never cut them
    const [x, y] = pt(0, ring);
    s += `<text x="${x + 6}" y="${y + 4}" font-size="10.5" fill="${c.text3}" stroke="${c.surface}" stroke-width="3" paint-order="stroke">${ring}</text>`;
  }
  d.axes.forEach((k, i) => {
    const a = d.now[k], [x, y] = pt(i, a.score ?? 0), low = a.confidence === "low" || a.score == null;
    s += `<circle cx="${x}" cy="${y}" r="5" fill="${low ? c.surface : c.accent}" stroke="${low ? c.accent : c.surface}" stroke-width="2"/>`;
    if (hover) {
      const ch = d.changes[k];
      const tip = `${d.labels[k]}: ${a.score ?? "no data"}${a.tier ? " (" + a.tier + ")" : ""}` +
        (isNum(d.then[k].score) ? ` · ${d.weeks_back} weeks ago ${d.then[k].score}` : "") + (isNum(ch) && ch ? ` (${fmt.signed(ch)})` : "") + ` · ${a.detail}`;
      s += `<circle cx="${x}" cy="${y}" r="16" fill="transparent" data-tip="${esc(tip)}" style="cursor:default"/>`;
    }
    if (!labels) return;
    const [lx, ly] = pt(i, 122), cos = Math.cos(ang(i));
    const anchor = Math.abs(cos) < 0.2 ? "middle" : cos > 0 ? "start" : "end";
    const top = ly < cy - R * 0.5 ? -16 : ly > cy + R * 0.5 ? 6 : -6;
    const flag = a.score == null ? "no data" : low ? "low data" : "";
    s += `<g ${hover ? `data-tip="${esc(a.reference)}"` : ""}><text x="${lx}" y="${ly + top}" text-anchor="${anchor}" font-size="13" fill="${c.text2}" font-weight="600">${esc(d.labels[k])}</text>` +
      `<text x="${lx}" y="${ly + top + 24}" text-anchor="${anchor}" font-size="22" font-weight="750" fill="${a.score == null ? c.text3 : c.text}">${a.score ?? "–"}` +
      (flag ? `<tspan font-size="11.5" font-weight="500" fill="${c.text3}" dx="6">${flag}</tspan>` : "") + `</text></g>`;
  });
  return s + "</svg>";
}
const radarColors = () => ({ grid: css("--grid"), text: css("--text-primary"), text2: css("--text-secondary"), text3: css("--text-tertiary"),
  accent: css("--accent"), then: css("--text-tertiary"), surface: css("--surface-1"), goal: css("--series-7") });

function sparkSVG(vals, color, w = 132, h = 34) { // single series, gaps stay gaps
  const pts = vals.map((v, i) => [i * (w - 4) / Math.max(1, vals.length - 1) + 2, isNum(v) ? h - 3 - (v / 100) * (h - 6) : null]);
  let dpath = "", pen = false;
  for (const [x, y] of pts) { if (y == null) { pen = false; continue; } dpath += `${pen ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`; pen = true; }
  const last = [...pts].reverse().find((p) => p[1] != null);
  return `<svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true"><line x1="0" x2="${w}" y1="${h - 3 - 0.5 * (h - 6)}" y2="${h - 3 - 0.5 * (h - 6)}" stroke="var(--grid)" stroke-dasharray="2 3"/>` +
    `<path d="${dpath}" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>` +
    (last ? `<circle cx="${last[0]}" cy="${last[1]}" r="3.5" fill="${color}" stroke="var(--surface-1)" stroke-width="1.5"/>` : "") + "</svg>";
}

const CONF = { high: "Plenty of data", medium: "Some data", low: "Very little data", none: "No data yet" };

async function renderProfile(app) {
  const d = await api("/api/athlete");
  const ctx = d.context, c = radarColors();
  const known = d.axes.filter((k) => isNum(d.changes[k]));
  const mover = known.length ? known.reduce((a, b) => (Math.abs(d.changes[b]) > Math.abs(d.changes[a]) ? b : a)) : null;
  const moverText = mover && Math.abs(d.changes[mover]) >= 3
    ? `<b>${d.labels[mover]}</b> ${d.changes[mover] > 0 ? "rose" : "fell"} ${Math.abs(d.changes[mover])} points (${d.then[mover].score} → ${d.now[mover].score}). <span class="muted">${esc(d.now[mover].detail)}</span>`
    : "Your shape has held steady.";

  const rows = d.axes.map((k) => {
    const a = d.now[k], ch = d.changes[k], h = d.history[k];
    const first = h.find(isNum), last = [...h].reverse().find(isNum);
    return `<div class="axis-row">
      <div class="nm"><b>${d.labels[k]}</b><span class="tier">${a.tier || "—"}</span></div>
      <div class="sc">${a.score ?? "–"}</div>
      <div class="bar"><div class="meter"><span style="width:${a.score ?? 0}%"></span></div>
        <div class="d">${esc(a.detail)}</div>
        <div class="ref"><span class="conf c-${a.confidence}" data-tip="${esc(a.reference)}">${CONF[a.confidence]}</span></div></div>
      <div class="ch">${isNum(ch) ? (ch === 0 ? `<span class="muted">±0</span>` : `<span class="${ch > 0 ? "delta-up" : "delta-down"}">${ch > 0 ? "▲" : "▼"} ${Math.abs(ch)}</span>`) : `<span class="muted">–</span>`}
        <div class="muted small">vs ${d.weeks_back} wk</div></div>
      <div class="sp" data-tip="${esc(`${d.labels[k]}, last 6 months: ${first ?? "–"} → ${last ?? "–"}`)}">${sparkSVG(h, c.accent)}</div>
    </div>`;
  }).join("");

  app.innerHTML = `
    ${head("Your athlete shape", "Six scores from 0 to 100 that show what kind of athlete you are, and how that is changing")}
    <div class="grid g-2-1">
      ${card("", "", `<div class="radar-wrap">${radarSVG(d, c)}</div>` +
        legend([[c.accent, "Now"], [c.then, `${d.weeks_back} weeks ago (${fmt.dshort(d.then_date)}), dashed`],
          ...(d.goal_shape ? [[c.goal, "Goal shape"]] : [])]) +
        (d.goal_shape ? "" : `<p class="muted" style="margin:4px 0 0;font-size:13.5px">Set a goal shape on the <a href="#/goals">Goals</a> page to see where you want to be.</p>`))}
      <div class="card arche">
        <div class="label">Your type</div>
        <div class="name">${esc(d.archetype.name)}</div>
        <p>${esc(d.archetype.line)}</p>
        <div class="overall"><span class="big">${d.overall ?? "–"}</span><span class="muted" data-tip="${esc(
          d.mode === "hybrid" ? "All six scores count equally: a hybrid athlete has no weak link." :
          "Weighted for your focus: " + d.axes.filter((k) => d.weights[k] > 0).map((k) => `${d.labels[k]} ${Math.round(d.weights[k] * 100)}%`).join(", "))}">${esc(d.overall_name)}${
          isNum(d.overall_then) && d.overall_then !== d.overall ? ` · ${fmt.signed(d.overall - d.overall_then)} in ${d.weeks_back} weeks` : ""}</span></div>
        ${d.focus ? `<div class="focus"><div class="label">Focus next: ${esc(d.focus.label)}</div><p>${esc(d.focus.text)}</p></div>` : ""}
        <div class="label" style="margin-top:18px">Biggest change in ${d.weeks_back} weeks</div>
        <p>${moverText}</p>
        ${d.axes.some((k) => isNum(d.now[k].score)) ? `<button class="btn" id="share-btn" type="button">Download share card</button> <a class="btn ghost" href="#/progress/12">▶ 12-week progress check</a>` : ""}
      </div>
    </div>
    ${section("The six scores", "hover a score's data label to see what it's compared against")}
    ${card("", "", `<div class="axis-rows">${rows}</div>`)}
    ${section("Compared with")}
    ${card("", "", `<p style="margin:0 0 12px">Engine and Speed compare you with <b>${ctx.male ? "men" : "women"} ${esc(ctx.age_band)}</b>
      ${ctx.birth_year ? `(birth year ${ctx.birth_year}, from ${ctx.birth_year_source === "you" ? "your setting" : "your watch profile"})` : ""}.
      Strength uses your watch weight (${fmt.n(ctx.weight_kg, 1)} kg).</p>
      <form id="by-form" class="inline-form"><label>Birth year <input id="by" type="number" min="1920" max="${new Date().getFullYear() - 10}" value="${ctx.birth_year ?? ""}"></label>
      <button class="btn" type="submit">Save</button><span id="by-msg" class="muted"></span></form>`)}`;

  $("#by-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const v = $("#by").value;
    const r = await fetch("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ birth_year: v ? Number(v) : null }) });
    $("#by-msg").textContent = r.ok ? "Saved." : "Could not save.";
    if (r.ok) setTimeout(route, 400);
  });
  if ($("#share-btn")) shareButton($("#share-btn"), () => downloadShareCard(d));
}

// ================================================================== Goals & skills
const FOCUS = {
  hybrid: ["Hybrid", "Strong, fast and fit at once. All six scores count equally; your weakest link gets the attention."],
  running: ["Running", "Engine and speed come first. Strength still shows, but it barely moves your score."],
  strength: ["Strength", "Lifts and consistency come first. Running speed doesn't count against you."],
};
const unitFmt = (v, u) => {
  if (!isNum(v)) return "–";
  return ({ time: () => fmt.dur(v), kg: () => `${fmt.n(v, v % 1 ? 1 : 0)} kg`, x: () => `${fmt.n(v, 2)}× BW`, km: () => `${fmt.n(v, 1)} km`,
    vo2: () => fmt.n(v, 0), days: () => `${fmt.n(v, 1)} days/wk`, h: () => `${fmt.n(v, 1)} h/wk`, reps: () => `${fmt.n(v)} rep${v === 1 ? "" : "s"}`,
    weeks: () => `${fmt.n(v)} weeks`, count: () => fmt.n(v), level: () => fmt.n(v) })[u]();
};
const parseTarget = (s, unit) => { // "24:30" or "1:45:00" for times, plain numbers otherwise
  s = String(s).trim();
  if (unit !== "time") return Number(s.replace(",", "."));
  const p = s.split(":").map(Number);
  return p.some(isNaN) ? NaN : p.reduce((a, x) => a * 60 + x, 0);
};
const PACE = { on_track: ["good", "On track"], behind: ["warning", "Behind pace"], overdue: ["critical", "Past deadline"] };
const AREA_NAMES = { hybrid: "Hybrid", running: "Running", strength: "Strength", engine: "Engine", consistency: "Consistency", recovery: "Recovery", volume: "Volume", body: "Body" };
const post = (url, body, method = "POST") => fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });

function forecastText(x) { // "at this rate" line for a goal
  const f = x.forecast;
  if (!f) return "";
  if (!f.eta) return `<span class="muted">${esc(f.text)}</span>`;
  const when = new Date(f.eta + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  const tail = f.status === "ahead" ? `, <span class="delta-up">before your deadline</span>` : f.status === "late" ? `, <span class="delta-down">after your deadline</span>` : "";
  return `At this rate: <b>${when}</b>${tail}`;
}

async function renderGoals(app) {
  const [g, a] = await Promise.all([api("/api/goals"), api("/api/athlete")]);
  const c = radarColors();
  const shape = { ...(g.goal_shape || {}) };
  a.axes.forEach((k) => { if (!isNum(shape[k])) shape[k] = Math.max(70, a.now[k].score ?? 0); });
  const PRESETS = {
    "Complete (80 everywhere)": { engine: 80, speed: 80, strength: 80, volume: 80, consistency: 80, recovery: 80 },
    Runner: { engine: 85, speed: 85, strength: 45, volume: 75, consistency: 80, recovery: 75 },
    Lifter: { engine: 55, speed: 40, strength: 85, volume: 70, consistency: 85, recovery: 75 },
  };

  const goalRow = (x) => {
    const pace = x.done ? ["good", "Done"] : x.pace ? PACE[x.pace.status] : null;
    return `<div class="goal-row">
      <div><b>${esc(x.label)}</b><div class="muted small">${esc(AREA_NAMES[x.area] || x.area)} · since ${fmt.dshort(x.created)}${x.deadline ? ` · by ${fmt.dshort(x.deadline)}` : ""}</div></div>
      <div class="gv"><span data-tip="${esc(x.source)}">${unitFmt(x.current, x.unit)}</span> <span class="muted">→</span> <b>${unitFmt(x.target, x.unit)}</b>
        <div class="muted small">started at ${unitFmt(x.start, x.unit)}</div></div>
      <div><div class="meter"><span style="width:${(x.progress ?? 0) * 100}%"></span></div>
        <div class="muted small">${isNum(x.progress) ? Math.round(x.progress * 100) + "% of the way" : "no data yet"}${
          x.pace && !x.done ? ` · ${x.pace.days_left >= 0 ? x.pace.days_left + " days left" : "deadline passed"}` : ""}</div>
        ${forecastText(x) ? `<div class="fc">${forecastText(x)}</div>` : ""}</div>
      <div class="gs">${pace ? chip(pace[0], pace[1]) : ""}<button class="link-btn" data-del="${x.id}" type="button" aria-label="Remove goal">Remove</button></div>
    </div>`;
  };
  const AREA_TOPIC = { running: "running", engine: "running", strength: "strength", recovery: "recovery", body: "nutrition", hybrid: "hybrid", volume: "hybrid", consistency: "hybrid" };
  const skillCard = (s) => `<div class="skill t-${AREA_TOPIC[s.area] || "hybrid"} ${s.level ? "" : "locked"}" data-tip="${esc(s.desc + (s.levels_text ? " Levels: " + s.levels_text.join(" · ") : s.thresholds ? " Levels: " + s.thresholds.map((t) => unitFmt(t, s.unit)).join(" · ") : ""))}">
      <div class="sk-area">${esc(AREA_NAMES[s.area] || s.area)}</div>
      <div class="top"><b>${esc(s.name)}</b><span class="pips">${[1, 2, 3, 4].map((i) => `<i class="${i <= s.level ? "on" : ""}"></i>`).join("")}</span></div>
      <div class="lv">${esc(g.level_names[s.level])}${s.value != null ? ` · ${unitFmt(s.value, s.unit)}` : ""}</div>
      ${s.id === "hybrid" ? `<div class="muted small">${esc(s.next_text)}</div>` :
        s.next != null ? `<div class="meter"><span style="width:${s.progress * 100}%"></span></div><div class="muted small">Next: ${unitFmt(s.next, s.unit)}</div>`
        : `<div class="muted small">Maxed out</div>`}
    </div>`;
  const areas = [...new Set(g.skills.map((s) => s.area))];
  const options = Object.entries(g.metrics).map(([k, m]) => `<option value="${k}">${esc(m.label)}</option>`).join("");

  app.innerHTML = `
    ${phero({ eyebrow: "Goals & skills", title: "Level up, honestly", topic: "hybrid",
      text: "Pick your focus, set targets with real forecasts, and unlock skills across everything a complete athlete needs.",
      stats: [[esc(FOCUS[g.focus] ? FOCUS[g.focus][0] : "Hybrid"), "focus"],
        [g.goals.length ? `${g.goals.filter((x) => x.done).length}<small>/${g.goals.length}</small>` : "0", "goals reached"],
        [`${g.skills.filter((s) => s.level > 0).length}<small>/${g.skills.length}</small>`, "skills unlocked"],
        [sum(g.skills.map((s) => s.level)), "levels earned", `of ${g.skills.length * 4}`]] })}
    ${section("Your focus", "changes your score, your recommendations and the order of the app")}
    <div class="grid g3 focus-pick">${Object.entries(FOCUS).map(([k, [n, t]]) => `<button type="button" class="card fp ${g.focus === k ? "on" : ""}" data-focus="${k}">
      <b>${n}</b><span>${esc(t)}</span></button>`).join("")}</div>

    ${section("Goals", g.goals.length ? `${g.goals.filter((x) => x.done).length} of ${g.goals.length} reached` : "")}
    ${card("", "", (g.goals.length ? `<div class="goal-rows">${g.goals.map(goalRow).join("")}</div>` : `<p class="muted" style="margin-top:0">No goals yet. Start with a suggestion or add your own.</p>`) +
      (g.suggestions.length ? `<div class="sugg"><span class="muted small">Suggested from your skills:</span>${g.suggestions.map((s, i) =>
        `<button type="button" class="sg" data-sug="${i}">+ ${esc(s.label.replace(" (est. 1RM)", ""))} ${s.unit === "time" ? "under" : "to"} ${unitFmt(s.target, s.unit)}<span>${esc(s.why)}</span></button>`).join("")}</div>` : "") +
      `<form id="goal-form" class="inline-form goal-form"><select id="gm">${options}</select>
        <input id="gt" placeholder="target" required><input id="gd" type="date" title="Deadline (optional)">
        <button class="btn" type="submit">Add goal</button><span id="g-msg" class="muted small"></span></form>`)}

    ${section("Goal shape", "where you want your hexagon to be")}
    <div class="grid g-2-1">
      ${card("", "", `<div class="radar-wrap" id="goal-radar"></div>` + legend([[c.accent, "Now"], [c.goal, "Goal shape"]]))}
      ${card("", "", `<div class="presets">${Object.keys(PRESETS).map((p) => `<button type="button" class="sg" data-preset="${esc(p)}">${esc(p)}</button>`).join("")}</div>
        <div class="sliders">${a.axes.map((k) => `<label><span>${a.labels[k]}<b id="sv-${k}">${shape[k]}</b></span>
          <input type="range" min="0" max="100" step="5" value="${shape[k]}" data-axis="${k}"><span class="muted small">now ${a.now[k].score ?? "–"}</span></label>`).join("")}</div>
        <button class="btn" id="shape-save" type="button">Save goal shape</button> <span id="s-msg" class="muted small"></span>`)}
    </div>

    ${section("Skills", "unlocked automatically from your watch data; hover a skill for its levels")}
    <div class="skills">${areas.map((ar) => g.skills.filter((s) => s.area === ar).map(skillCard).join("")).join("")}</div>`;

  const drawGoal = () => { $("#goal-radar").innerHTML = radarSVG({ ...a, goal_shape: shape }, c, { compare: false }); };
  drawGoal();
  app.querySelectorAll("input[type=range]").forEach((el) => el.addEventListener("input", () => {
    shape[el.dataset.axis] = Number(el.value); $(`#sv-${el.dataset.axis}`).textContent = el.value; drawGoal();
  }));
  app.querySelectorAll("[data-preset]").forEach((b) => b.addEventListener("click", () => {
    Object.assign(shape, PRESETS[b.dataset.preset]);
    app.querySelectorAll("input[type=range]").forEach((el) => { el.value = shape[el.dataset.axis]; $(`#sv-${el.dataset.axis}`).textContent = el.value; });
    drawGoal();
  }));
  $("#shape-save").addEventListener("click", async () => {
    const r = await post("/api/settings", { goal_shape: shape });
    $("#s-msg").textContent = r.ok ? "Saved. It now shows on your Profile." : "Could not save.";
  });
  app.querySelectorAll("[data-focus]").forEach((b) => b.addEventListener("click", async () => {
    await post("/api/settings", { focus: b.dataset.focus }); await applyFocus(); route();
  }));
  app.querySelectorAll("[data-sug]").forEach((b) => b.addEventListener("click", async () => {
    const s = g.suggestions[b.dataset.sug];
    await post("/api/goals", { metric: s.metric, target: s.target }); route();
  }));
  app.querySelectorAll("[data-del]").forEach((b) => b.addEventListener("click", async () => {
    await post(`/api/goals/${b.dataset.del}`, null, "DELETE"); route();
  }));
  const setPlaceholder = () => { $("#gt").placeholder = g.metrics[$("#gm").value].unit === "time" ? "e.g. 24:30" : "target"; };
  $("#gm").addEventListener("change", setPlaceholder); setPlaceholder();
  $("#goal-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const m = $("#gm").value, target = parseTarget($("#gt").value, g.metrics[m].unit);
    if (!isNum(target) || target <= 0) { $("#g-msg").textContent = g.metrics[m].unit === "time" ? "Use mm:ss or h:mm:ss." : "Enter a number."; return; }
    const r = await post("/api/goals", { metric: m, target, deadline: $("#gd").value || null });
    if (r.ok) route(); else $("#g-msg").textContent = (await r.json()).detail || "Could not add goal.";
  });
}

// ================================================================== Plan (coach mode)
const intensity = (s) => (s.deload ? "Deload" : s.kind === "unavailable" ? "Off" : s.kind === "rest" ? "Rest" : s.kind === "done" ? "Done" : s.hard ? "Hard" : "Easy");

// plan-vs-reality statuses: icon + label always travel with the colour
const ADH = {
  done: ["✓", "Done", "good"], partial: ["½", "Partly done", "warning"], moved: ["↔", "Moved", "good"],
  swapped: ["⇄", "Swapped", "info"], missed: ["✕", "Missed", "critical"], rest: ["·", "Rest", "muted"],
  extra: ["+", "Extra", "info"], unavailable: ["–", "Unavailable", "muted"], today: ["○", "To do", "accent"], no_plan: ["", "No plan", "muted"],
};
const todayIso = () => new Date().toLocaleDateString("en-CA");

function sessionCard(s, { compact = false, status = null, actions = false, override = null } = {}) {
  const isToday = s.date === todayIso();
  const day = isToday ? "Today" : `${s.weekday}`;
  const off = s.kind === "rest" || s.kind === "done" || s.kind === "unavailable";
  const st = status && ["done", "partial", "moved", "swapped"].includes(status.status) ? ADH[status.status] : null;
  const btns = !actions ? "" : override === "unavailable"
    ? `<button class="link-btn" data-day="${s.date}" data-act="clear">I can train after all</button>`
    : (isToday && !off && !st ? `<button class="link-btn" data-day="${s.date}" data-act="done">Done without watch</button>` : "") +
      (override === "done" ? `<button class="link-btn" data-day="${s.date}" data-act="clear">Undo “done”</button>` :
        !st && !(isToday && off) ? `<button class="link-btn" data-day="${s.date}" data-act="unavailable">Can't train this day</button>` : "");
  const sport = KIND_SPORT[s.kind];
  const { main, notes } = splitSteps(s.steps, off);
  return `<article class="sess ${off ? "off" : s.hard ? "hard" : "easy"} ${isToday ? "today" : ""}" style="${sport ? `--sc:var(--series-${sportGroup(sport).slot})` : ""}">
    <header class="ss-h">${sportBadge(s.kind)}<div class="sd">${day} <span>${fmt.dshort(s.date)}</span></div>
      ${s.minutes ? `<div class="ss-min"><b>${s.minutes}</b>min</div>` : ""}</header>
    <div class="ss-b">
      <h3 class="st">${esc(s.title)}</h3>
      <div class="ss-tags">${st ? `<span class="adh a-${st[2]}">${st[0]} ${st[1]}</span><span class="it">${esc(status.note)}</span>`
        : `<span class="itag ${off ? "" : s.hard ? "hard" : "easy"}">${intensity(s)}</span>`}</div>
      ${(compact && off) || !main.length ? "" : `<ul class="ss-list">${main.join("")}</ul>`}
      ${notes.length && !compact ? `<details class="ss-more"${isToday ? " open" : ""}><summary>${off ? "Ideas for today" : "Warm-up and rest"}</summary><ul>${notes.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>` : ""}
      ${compact ? "" : `<p class="why">${esc(s.why)} ${off ? "" : learnLink(s.kind)}</p>`}
      ${btns ? `<div class="acts">${btns}</div>` : ""}
    </div>
  </article>`;
}
// A session's steps, sorted for reading: the work itself up front (lift · sets × reps · kg, paces in bold),
// warm-up / rest / optional lines one click away.
const NOTE_STEP = /^(warm up|rest |optional|take |finish )/i;
function splitSteps(steps, off) {
  const main = [], notes = [];
  steps.forEach((x) => {
    if (off || NOTE_STEP.test(x)) { notes.push(x); return; }
    const m = x.match(/^(.+?) (\d+ × [\d–]+(?: min| s)?(?: per leg| per side)?)(?: @ ([\d.,]+ kg))?(?:, (.+))?$/);
    if (m && !/\d:\d\d\/km/.test(x)) main.push(`<li class="lift"><span>${esc(m[1])}${m[4] ? `<em>${esc(m[4])}</em>` : ""}</span><b>${esc(m[2])}</b><b class="kg">${m[3] ? esc(m[3]) : ""}</b></li>`);
    else main.push(`<li>${esc(x).replace(/(\d+:\d\d\/km(?:–\d+:\d\d\/km)?)/g, "<b>$1</b>")}</li>`);
  });
  return { main, notes };
}

function adherenceCalendar(a) {
  const days = a.days, first = new Date(days[0].date + "T12:00:00");
  const pad = (first.getDay() + 6) % 7; // Monday-first grid
  const cells = Array(pad).fill(`<div class="cal-c empty"></div>`).concat(days.map((d) => {
    const s = ADH[d.status] || ADH.no_plan;
    const tip = `${fmt.dshort(d.date)}: ${d.planned ? d.planned.title : "no plan"}. ${s[1]}${d.note ? " (" + d.note + ")" : ""}`;
    return `<div class="cal-c s-${d.status}" data-tip="${esc(tip)}"><span class="dn">${new Date(d.date + "T12:00:00").getDate()}</span>
      <span class="ic a-${s[2]}">${s[0]}</span><span class="lb">${d.planned && !["rest", "unavailable"].includes(d.planned.kind) && d.planned.kind !== "done" ? esc(d.planned.title.replace("Strength: ", "")) : ""}</span></div>`;
  }));
  const head = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((x) => `<div class="cal-h">${x}</div>`).join("");
  const weeks = a.weeks.filter((w) => w.planned).map((w) => `<div class="kv"><span>Week of ${fmt.dshort(w.week)}</span>
    <span>${fmt.n(w.done, w.done % 1 ? 1 : 0)} of ${w.planned} sessions · <b>${w.pct}%</b></span></div>`).join("");
  const keys = ["done", "partial", "moved", "swapped", "missed", "extra", "rest"].map((k) => `<span><i class="a-${ADH[k][2]}">${ADH[k][0]}</i>${ADH[k][1]}</span>`).join("");
  return `<div class="cal">${head}${cells.join("")}</div><div class="legend cal-key">${keys}</div>` +
    (weeks ? `<div style="margin-top:8px">${weeks}</div>` : `<p class="muted" style="margin:8px 0 0">Zmena started remembering your plan on ${fmt.dshort(a.first_plan || todayIso())}. Matching starts filling in from here: every synced session is checked against what was planned.</p>`);
}

function reportBlock(r) {
  const vs = (a, b, unit = "") => b ? `<span class="${a >= b ? "delta-up" : "delta-down"}">${a >= b ? "▲" : "▼"} ${fmt.n(Math.abs(a - b), unit === "h" ? 1 : 0)}${unit ? " " + unit : ""}</span> vs your 4-week average` : "";
  return `<p class="advice" style="margin:0 0 16px">${esc(r.verdict)}</p>
    <div class="grid g4" style="margin-bottom:16px">
      ${tile("Training days", r.days, `${r.sessions} sessions${r.breathwork ? ` + ${r.breathwork} breathwork` : ""}`)}
      ${tile("Training time", fmt.n(r.hours, 1) + "<small> h</small>", vs(r.hours, r.hours_avg, "h"))}
      ${tile(term("load", "Training load"), fmt.n(r.load), vs(r.load, r.load_avg))}
      ${tile("New records", r.prs.length + r.unlocked.length, r.unlocked.length ? `${r.unlocked.length} skill level${r.unlocked.length > 1 ? "s" : ""} unlocked` : "")}
    </div>
    <div class="grid g3">
      <div><h3 class="area-h" style="margin-top:0">Shape changes</h3>${r.shape_changes.length ? r.shape_changes.map((c) =>
        `<div class="kv"><span>${esc(c.label)}</span><span>${c.from} → <b>${c.to}</b> <span class="${c.change > 0 ? "delta-up" : "delta-down"}">${fmt.signed(c.change)}</span></span></div>`).join("") : `<p class="muted">No changes.</p>`}</div>
      <div><h3 class="area-h" style="margin-top:0">Skills unlocked</h3>${r.unlocked.length ? r.unlocked.map((u) =>
        `<div class="kv"><span>${esc(u.name)}</span><b>Level ${u.level}</b></div>`).join("") : `<p class="muted">None this week.</p>`}</div>
      <div><h3 class="area-h" style="margin-top:0">Personal records</h3>${r.prs.length ? r.prs.map((p) =>
        `<div class="kv"><span>${esc(p.what)}</span><b>${p.time_s ? fmt.dur(p.time_s) : fmt.n(p.kg, 1) + " kg"}</b></div>`).join("") : `<p class="muted">None this week.</p>`}</div>
    </div>`;
}

async function renderPlan(app) {
  const [p, r] = await Promise.all([api("/api/plan"), api("/api/report")]);
  const adh = await api("/api/adherence"); // after /api/plan, so today's plan is already remembered
  const pc = p.paces;
  const byDate = Object.fromEntries(adh.days.map((d) => [d.date, d]));
  const away = new Set(p.unavailable_weekdays);
  const avail = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((n, i) =>
    `<button type="button" class="wd ${away.has(i) ? "" : "on"}" data-wd="${i}" aria-pressed="${!away.has(i)}">${n}</button>`).join("");
  app.innerHTML = `
    ${phero({ eyebrow: "Your week · this week's theme", title: esc(p.theme),
      text: esc(p.reason) + (p.deload ? `<span class="block-line"><b>Deload</b> until ${fmt.dshort(p.deload.end)} · <button type="button" class="link-btn" id="skip-deload">I feel fresh, skip it</button></span>`
        : p.starter ? "" : `<span class="block-line" data-tip="Zmena plans a lighter week after 4–6 hard weeks (sooner if readiness, recovery or how your lifts feel say you're tired). Light weeks you take on your own count too.">Build week <b>${p.build_weeks + 1}</b> · lighter week after week 5</span>`),
      stats: [[p.training_days, "training days", p.recent_days ? "you averaged " + fmt.n(p.recent_days, 1) : "new routine"],
        [fmt.n(p.planned_min / 60, 1) + "<small>h</small>", "planned", p.recent_min ? "you averaged " + fmt.n(p.recent_min / 60, 1) + " h" : "a gentle start"],
        [p.readiness ?? "–", term("readiness"), "today"]],
      side: `<a class="btn" href="/api/plan.ics" download>Add to calendar</a><span class="ph-note">Rolling 7 days from your focus, goals and recovery. It updates every time you sync.</span>` })}
    ${p.notes.length ? `<div class="card notes">${p.notes.map((n) => `<p>${esc(n)}</p>`).join("")}</div>` : ""}
    ${p.hold ? `<div class="card notes"><p>Holding the load steady this week: recovery or the load spike says you shouldn't add more yet.</p></div>` : ""}
    <div class="avail"><span class="muted">Days you can usually train:</span>${avail}<span id="wd-msg" class="muted small"></span></div>
    <div class="week">${p.days.map((s) => sessionCard(s, { status: byDate[s.date], actions: true, override: p.overrides[s.date] })).join("")}</div>

    ${section("Plan vs reality", adh.pct != null ? `${adh.pct}% of planned sessions done, last 4 weeks` : "last 4 weeks")}
    ${card("", "", adherenceCalendar(adh))}

    ${section("Last week", `${fmt.dshort(r.week_start)} – ${fmt.dshort(r.week_end)}`)}
    ${card("", "", reportBlock(r) + (r.sessions ? `<div class="share-row"><button class="btn" id="week-share">Download week card</button><span class="muted small">A 1200×630 image for a story or a group chat. Nothing is uploaded.</span></div>` : ""))}

    <details class="fold"><summary><span class="fold-t">How this plan is built</span><span class="fold-s">Your paces, the 1-rep maxes behind your weights, and the ${p.principles.length} rules the coach follows</span></summary>
    <div class="grid g2">
      ${card("Your numbers", "", `<div class="verdicts">
        ${pc ? verdictRow("Easy pace", `${fmt.pace(pc.easy[0])}–${fmt.pace(pc.easy[1])} /km`) + verdictRow("Threshold pace", fmt.pace(pc.threshold) + " /km") + verdictRow("Interval pace", fmt.pace(pc.interval) + " /km") : ""}
      </div>
      <form id="rm-form" class="rm-form"><div class="label small muted">1-rep max used for your weights. Know yours? Enter it and every session updates.</div>
        ${Object.entries({ squat: "Squat", bench_press: "Bench press", deadlift: "Deadlift" }).map(([k, n]) => `<label><span>${n}</span>
          <input type="number" min="10" max="500" step="0.5" name="${k}" value="${p.e1rm_source[k] === "you" ? p.e1rm[k] : ""}" placeholder="${p.e1rm[k] ? fmt.n(p.e1rm[k], 1) + " (estimated)" : "not enough data"}"> kg</label>`).join("")}
        <button class="btn" type="submit">Save</button> <span id="rm-msg" class="muted small"></span></form>`)}
      ${card("Rules", "", `<ul class="rules">${p.principles.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
        <a class="learn-link" href="#/learn/zmena">How strong is the evidence for each rule? →</a>`)}
    </div></details>`;

  if ($("#week-share")) shareButton($("#week-share"), () => downloadWeekCard(r));
  const skip = $("#skip-deload");
  if (skip) skip.addEventListener("click", async () => { skip.disabled = true; if ((await post("/api/plan/deload/skip", {})).ok) route(); });
  app.querySelectorAll("[data-act]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    const res = await post("/api/plan/day", { date: b.dataset.day, action: b.dataset.act });
    if (res.ok) route(); else { b.disabled = false; alert("Could not update this day."); }
  }));
  $("#rm-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const v = Object.fromEntries([...new FormData(e.target)].map(([k, x]) => [k, x ? Number(x) : null]));
    const res = await post("/api/settings", { lift_1rm: v });
    if (res.ok) route(); else $("#rm-msg").textContent = (await res.json()).detail || "Could not save.";
  });
  app.querySelectorAll("[data-wd]").forEach((b) => b.addEventListener("click", async () => {
    const i = Number(b.dataset.wd);
    away.has(i) ? away.delete(i) : away.add(i);
    const res = await post("/api/settings", { unavailable_weekdays: [...away] });
    if (res.ok) route(); else { away.has(i) ? away.delete(i) : away.add(i); $("#wd-msg").textContent = (await res.json()).detail; }
  }));
}

// focus mode reorders the nav: your main sport first
async function applyFocus() {
  let focus = "hybrid";
  try { focus = (await api("/api/settings")).focus || "hybrid"; } catch (e) { /* keep default */ }
  const nav = $("nav"), run = $('nav a[data-route="running"]'), str = $('nav a[data-route="strength"]');
  if (focus === "strength") nav.insertBefore(str, run); else nav.insertBefore(run, str);
}
applyFocus();

// ================================================================== Learn library
// Every pick is graded by the evidence behind it. Grades are ordinal, so they use the sequential ramp
// plus a 5-pip meter and a word: never colour alone.
const WATCHED_KEY = "zmena.learn.watched";
const watched = () => { try { return new Set(JSON.parse(localStorage.getItem(WATCHED_KEY) || "[]")); } catch (e) { return new Set(); } };
const saveWatched = (s) => { try { localStorage.setItem(WATCHED_KEY, JSON.stringify([...s])); } catch (e) { /* private mode */ } };
const GRADE_SEQ = { strong: 5, moderate: 4, mixed: 3, limited: 2, practice: 1 };
function gradeBadge(g, grades) {
  const n = GRADE_SEQ[g], gr = grades[g];
  return `<span class="grade g-${g}" title="${esc(gr.text)}"><span class="pips" aria-hidden="true">${[1, 2, 3, 4, 5].map((i) =>
    `<i class="${i <= n ? "on" : ""}"></i>`).join("")}</span>${esc(gr.label)}<span class="sr"> evidence</span></span>`;
}

// Topic covers: line art on the colour of the sport it's about (running blue, strength orange, breathwork teal), so the
// library speaks the same colour language as the charts. Hybrid blends running and strength.
const TOPIC_ART = {
  strength: `<svg viewBox="0 0 160 90" aria-hidden="true"><path d="M22 45h116"/><rect x="34" y="22" width="11" height="46" rx="3"/><rect x="48" y="29" width="8" height="32" rx="2.5"/><rect x="115" y="22" width="11" height="46" rx="3"/><rect x="104" y="29" width="8" height="32" rx="2.5"/></svg>`,
  running: `<svg viewBox="0 0 160 90" aria-hidden="true"><path d="M-4 74c42 0 54-46 92-46s52 24 76 24"/><path d="M-4 88c42 0 54-46 92-46s52 24 76 24" opacity=".45"/><path d="M-4 60c42 0 54-46 92-46s52 24 76 24" opacity=".45"/><circle cx="88" cy="28" r="5" class="fill"/></svg>`,
  hybrid: `<svg viewBox="0 0 160 90" aria-hidden="true"><circle cx="56" cy="45" r="24"/><circle cx="56" cy="45" r="7"/><path d="M92 31h46M100 45h40M92 59h46"/></svg>`,
  recovery: `<svg viewBox="0 0 160 90" aria-hidden="true"><path d="M100 16a28 28 0 1 0 26 42 24 24 0 1 1-26-42z"/><path d="M44 22v10M39 27h10M62 44v6M59 47h6" opacity=".7"/><path d="M18 76q10-7 20 0t20 0 20 0" opacity=".55"/></svg>`,
  breathing: `<svg viewBox="0 0 160 90" aria-hidden="true"><circle cx="80" cy="45" r="11"/><circle cx="80" cy="45" r="23" opacity=".6"/><circle cx="80" cy="45" r="35" opacity=".35"/><circle cx="80" cy="45" r="47" opacity=".18"/></svg>`,
  nutrition: `<svg viewBox="0 0 160 90" aria-hidden="true"><path d="M50 70c0-30 24-48 60-48 0 34-22 50-54 50"/><path d="M48 74 96 32"/><path d="M70 56l-4-12M82 46l-3-11" opacity=".6"/></svg>`,
};
const MEDIA_ICON = {
  video: `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 3.5v9l7.5-4.5z" fill="currentColor"/></svg>`,
  paper: `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2h5.5L12 4.5V14H4z M9.5 2v2.5H12M6 8h4M6 10.5h4" fill="none" stroke="currentColor" stroke-width="1.3"/></svg>`,
};
const LEVEL_NAME = { beginner: "Beginner", intermediate: "Intermediate", deep: "Deep dive" };
let learnPrev = true; // video previews: on unless switched off in the library
let learnSheetClose = null, learnSheetClick = null;
// The sheet lives directly under <body>: inside the animated page, position:fixed would be trapped.
function learnSheetBox() {
  let b = document.getElementById("lsheet-root");
  if (!b) { b = document.createElement("div"); b.id = "lsheet-root"; document.body.appendChild(b); b.addEventListener("click", (e) => learnSheetClick?.(e)); }
  return b;
}

function lcover(it) {
  const img = it.kind === "video" && learnPrev
    ? `<img src="/api/learn/thumb/${esc(it.youtube)}" alt="" loading="lazy" decoding="async" onerror="this.remove()">` : "";
  return `<div class="lcover t-${esc(it.topic)}"><div class="lc-art">${TOPIC_ART[it.topic] || ""}</div>
    ${it.kind === "paper" ? `<div class="lc-paper"><span>Research paper</span><b>${esc(it.creator)}</b></div>` : ""}${img}
    <span class="lc-kind">${MEDIA_ICON[it.kind]}${it.kind === "video" ? "Video" : "Paper"}</span></div>`;
}
function learnCard(it, grades, seen) {
  return `<article class="lcard${seen ? " seen" : ""}" id="li-${esc(it.id)}">${lcover(it)}
    ${seen ? `<span class="lc-seen" title="${it.kind === "video" ? "Watched" : "Read"}" aria-hidden="true">✓</span>` : ""}
    <div class="lc-body"><h3><button type="button" class="lc-open" data-open="${esc(it.id)}">${esc(it.title)}${seen ? `<span class="sr"> (done)</span>` : ""}</button></h3>
      <div class="lc-by">${esc(it.creator)}</div>
      <div class="lc-meta">${gradeBadge(it.grade, grades)}<span class="lc-level">${esc(LEVEL_NAME[it.level] || it.level)}</span></div></div></article>`;
}
function learnSheet(it, L, seen) {
  const g = L.grades[it.grade], verb = it.kind === "video" ? "Watched" : "Read";
  const src = it.sources.map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.cite)}</a>
    <span class="ls-type">${esc(s.type)}</span><p>${esc(s.finding)}</p></li>`).join("");
  return `<div class="lsheet-back" data-close></div>
    <aside class="lsheet" role="dialog" aria-modal="true" aria-labelledby="ls-title">
      <button class="ls-x" type="button" data-close aria-label="Close">✕</button>
      ${lcover(it)}
      <div class="ls-body">
        <div class="ls-eyebrow">${esc(L.topics[it.topic].label)} · ${esc(LEVEL_NAME[it.level] || it.level)}</div>
        <h2 id="ls-title">${esc(it.title)}</h2>
        <div class="lc-by">${esc(it.creator)}${it.channel && it.channel !== it.creator ? ` · on ${esc(it.channel)}` : ""}</div>
        <p class="ls-take">${esc(it.takeaway)}</p>
        <div class="ls-actions"><a class="btn" href="${esc(it.url)}" target="_blank" rel="noopener noreferrer">${it.kind === "video" ? "Watch on YouTube" : "Read the paper"} ↗</a>
          <button type="button" class="btn ghost" data-watch="${esc(it.id)}" aria-pressed="${seen}">${seen ? `✓ ${verb}` : `Mark as ${verb.toLowerCase()}`}</button></div>
        <section class="ls-ev" aria-label="Evidence">
          <div class="ls-grade">${gradeBadge(it.grade, L.grades)}<span>${esc(g.text)}</span></div>
          ${it.caveat ? `<div class="ls-caveat"><b>${it.grade === "practice" || it.grade === "limited" ? "What we couldn't verify" : "Keep in mind"}</b>${esc(it.caveat)}</div>` : ""}
          <h3>What the research says</h3>
          ${src ? `<ul class="ls-src">${src}</ul>` : `<p class="muted">No study tests this directly.</p>`}
        </section>
      </div>
    </aside>`;
}

async function renderLearn(app, arg) {
  const [L, S] = await Promise.all([api("/api/library"), api("/api/settings").catch(() => ({}))]);
  learnPrev = S.learn_previews !== false;
  const topics = Object.entries(L.topics), byId = Object.fromEntries(L.items.map((i) => [i.id, i]));
  const st = { topic: L.topics[arg] ? arg : arg === "zmena" ? "zmena" : "all", q: "", min: 0, hide: false };
  const text = (i) => `${i.title} ${i.creator} ${i.channel || ""} ${i.takeaway} ${L.topics[i.topic].label}`.toLowerCase();
  const studies = new Set(L.items.flatMap((i) => i.sources.map((s) => s.id))).size;
  app.innerHTML = `<div class="learn" id="learn-root">
    <section class="learn-hero">
      <div class="lh-main"><div class="eyebrow">Library</div>
        <h1 class="lh-title">Learn what actually works</h1>
        <p>Free videos and papers on lifting, running, recovery, breathing and food. Every pick is graded by the research behind it, and says so when something couldn't be checked.</p>
        <div class="lh-stats"><span><b>${L.items.length}</b>free picks</span><span><b>${studies}</b>studies cited</span>
          <span><b>${esc(fmt.dshort(L.checked))}</b>links checked</span><span id="lh-progress"></span></div></div>
      <div class="lh-scale"><div class="ink-label">Evidence scale</div>
        <ol class="escale">${Object.entries(L.grades).map(([k, g]) => `<li><span class="es-bar" style="--n:${GRADE_SEQ[k]}"></span><b>${esc(g.label)}</b></li>`).join("")}</ol>
        <details class="lh-how"><summary>How we pick and grade</summary><p>${esc(L.how_we_check)}</p>
          <dl>${Object.values(L.grades).map((g) => `<dt>${esc(g.label)}</dt><dd>${esc(g.text)}</dd>`).join("")}</dl></details></div>
    </section>
    <div class="ltiles" role="group" aria-label="Topics">${topics.map(([k, t]) => `<button type="button" class="ltile t-${k}" data-topic="${k}" aria-pressed="false">
      <span class="lc-art">${TOPIC_ART[k] || ""}</span><span class="lt-label">${esc(t.label)}</span><span class="lt-n" data-n="${k}"></span>
      <span class="lt-bar" aria-hidden="true"><i data-bar="${k}"></i></span></button>`).join("")}</div>
    <div class="lbar">
      <label class="lsearch"><svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="4.5"/><path d="m10.5 10.5 3.5 3.5"/></svg>
        <input id="lf-q" type="search" placeholder="Search: squat, sleep, protein…" aria-label="Search the library"></label>
      <select id="lf-grade" aria-label="Minimum evidence"><option value="0">Any evidence</option><option value="4">Moderate or better</option><option value="5">Strong only</option></select>
      <label class="lcheck"><input type="checkbox" id="lf-hide"> Hide done</label>
      <label class="lcheck" title="Zmena fetches each preview image once and keeps it on this computer"><input type="checkbox" id="lf-prev" ${learnPrev ? "checked" : ""}> Video previews</label>
    </div>
    <div id="lview"></div>
    <p class="empty" id="lf-none" hidden>Nothing matches. Try a broader search or another topic.</p>
    <section id="lzmena" hidden>
      <div class="lv-banner t-zmena"><div><h2>How Zmena decides</h2><p>The coach is held to the same standard: this is how well each rule it follows is supported, including the weak ones.</p></div></div>
      <div class="rules-ev">${L.zmena_rules.map((r) => `<div class="rev"><div class="rev-h"><b>${esc(r.rule)}</b>${gradeBadge(r.grade, L.grades)}</div>
        ${r.note ? `<p class="muted">${esc(r.note)}</p>` : ""}
        ${r.sources.length ? `<div class="small">${r.sources.map((s) => `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.cite)}</a>`).join(" · ")}</div>` : ""}</div>`).join("")}</div>
    </section>
    <button type="button" class="lz-cta" data-topic="zmena" id="lz-cta"><span class="ink-label">Our own rules</span>
      <b>How Zmena decides</b><span>The ${L.zmena_rules.length} rules behind your plan, graded the same way, weak ones included →</span></button>
    <p class="muted small learn-foot" id="lfoot"></p></div>`;
  const root = $("#learn-root");

  const shelf = (key, title, sub, items, topic) => !items.length ? "" : `<section class="shelf" aria-label="${esc(title)}">
    <div class="shelf-h"><div><h2>${esc(title)} <span class="sh-n">${items.length}</span></h2><p>${esc(sub)}</p></div>
      ${topic ? `<button type="button" class="sh-all" data-topic="${topic}">See all</button>` : ""}
      <button type="button" class="sh-nav" data-dir="-1" aria-label="Scroll ${esc(title)} left">‹</button><button type="button" class="sh-nav" data-dir="1" aria-label="Scroll ${esc(title)} right">›</button></div>
    <div class="shelf-row">${items.map((it) => learnCard(it, L.grades, watched().has(it.id))).join("")}</div></section>`;
  const draw = () => {
    const now = watched(), view = $("#lview");
    const home = st.topic === "all" && !st.q && !st.min && !st.hide;
    let shown = 0;
    if (st.topic === "zmena") view.innerHTML = "";
    else if (home) {
      // the best-backed beginner pick from each topic first, then the next best: a tour, not a repeat of one shelf
      const pool = topics.map(([k]) => L.items.filter((i) => i.topic === k && i.level === "beginner" && GRADE_SEQ[i.grade] >= 4)
        .sort((a, b) => GRADE_SEQ[b.grade] - GRADE_SEQ[a.grade]));
      const start = [];
      for (let r = 0; start.length < 8 && pool.some((q) => q.length > r); r++) pool.forEach((q) => { if (q[r] && start.length < 8) start.push(q[r]); });
      view.innerHTML = shelf("start", "Start here", "Beginner picks with the strongest evidence", start)
        + topics.map(([k, t]) => shelf(k, t.label, t.blurb, L.items.filter((i) => i.topic === k), k)).join("");
      shown = L.items.length;
    } else {
      const items = L.items.filter((i) => (st.topic === "all" || i.topic === st.topic) && GRADE_SEQ[i.grade] >= st.min
        && (!st.q || text(i).includes(st.q)) && !(st.hide && now.has(i.id)));
      const t = L.topics[st.topic];
      view.innerHTML = (t ? `<div class="lv-banner t-${st.topic}"><span class="lc-art">${TOPIC_ART[st.topic] || ""}</span><div><h2>${esc(t.label)}</h2><p>${esc(t.blurb)}</p></div>
          <button type="button" class="lv-back" data-topic="all">All topics</button></div>`
        : `<div class="lv-title"><h2>${items.length} ${items.length === 1 ? "pick" : "picks"}</h2></div>`)
        + `<div class="lgrid">${items.map((it) => learnCard(it, L.grades, now.has(it.id))).join("")}</div>`;
      shown = items.length;
    }
    $("#lzmena").hidden = st.topic !== "zmena";
    $("#lz-cta").hidden = st.topic === "zmena";
    $("#lf-none").hidden = shown > 0 || st.topic === "zmena";
    app.querySelectorAll(".ltile").forEach((b) => {
      const k = b.dataset.topic, all = L.items.filter((i) => i.topic === k), done = all.filter((i) => now.has(i.id)).length;
      b.setAttribute("aria-pressed", String(k === st.topic));
      b.querySelector(".lt-n").textContent = `${all.length} picks${done ? ` · ${done} done` : ""}`;
      b.querySelector("[data-bar]").style.width = `${(done / all.length) * 100}%`;
    });
    $("#lh-progress").innerHTML = `<b>${L.items.filter((i) => now.has(i.id)).length}/${L.items.length}</b>done`;
    $("#lfoot").textContent = (learnPrev
      ? "Preview images are fetched once by Zmena on this computer and kept in your data folder; your browser never contacts YouTube for them. "
      : "Previews are off: nothing loads from YouTube until you open a link. ")
      + "Links open YouTube or the publisher in a new tab. Not medical advice.";
    view.querySelectorAll(".shelf-row").forEach(updateNav);
  };
  const updateNav = (row) => { // arrows only when there's somewhere to scroll
    const navs = row.previousElementSibling.querySelectorAll(".sh-nav");
    navs[0].disabled = row.scrollLeft < 4; navs[1].disabled = row.scrollLeft + row.clientWidth >= row.scrollWidth - 4;
    navs.forEach((n) => { n.hidden = row.scrollWidth <= row.clientWidth + 4; });
  };
  const hashFor = () => "#/learn" + (st.topic === "all" ? "" : "/" + st.topic);
  const setTopic = (k) => {
    st.topic = k === st.topic && k !== "all" ? "all" : k; // the pressed tile toggles back to everything
    history.replaceState(null, "", hashFor()); draw();
    if (st.topic !== "all") $(".lbar").scrollIntoView({ block: "start", behavior: reducedMotion() ? "auto" : "smooth" });
  };
  const openSheet = (id) => {
    const it = byId[id]; if (!it) return;
    const back = document.activeElement, box = learnSheetBox();
    box.innerHTML = learnSheet(it, L, watched().has(id));
    document.body.classList.add("ls-open"); history.replaceState(null, "", "#/learn/" + id);
    box.querySelector(".ls-x").focus();
    learnSheetClose = () => {
      box.innerHTML = ""; document.body.classList.remove("ls-open"); learnSheetClose = null;
      history.replaceState(null, "", hashFor());
      const card = $("#li-" + id + " .lc-open"); (card || back)?.focus?.({ preventScroll: true });
    };
  };
  const onClick = (e) => {
    const t = e.target.closest("[data-open], [data-topic], .sh-nav, [data-close], [data-watch]");
    if (!t) return;
    if (t.dataset.open) openSheet(t.dataset.open);
    else if (t.dataset.topic) { learnSheetClose?.(); setTopic(t.dataset.topic); }
    else if (t.classList.contains("sh-nav")) { const row = t.closest(".shelf").querySelector(".shelf-row"); row.scrollBy({ left: Number(t.dataset.dir) * row.clientWidth * 0.85, behavior: reducedMotion() ? "auto" : "smooth" }); }
    else if (t.hasAttribute("data-close")) learnSheetClose?.();
    else if (t.dataset.watch) {
      const s = watched(), id = t.dataset.watch, on = !s.has(id), verb = byId[id].kind === "video" ? "Watched" : "Read";
      on ? s.add(id) : s.delete(id); saveWatched(s);
      t.setAttribute("aria-pressed", String(on)); t.textContent = on ? `✓ ${verb}` : `Mark as ${verb.toLowerCase()}`;
      draw();
    }
  };
  root.addEventListener("click", onClick); learnSheetClick = onClick;
  root.addEventListener("scroll", (e) => { if (e.target.classList?.contains("shelf-row")) updateNav(e.target); }, true);
  $("#lf-q").addEventListener("input", (e) => { st.q = e.target.value.trim().toLowerCase(); draw(); });
  $("#lf-grade").addEventListener("change", (e) => { st.min = Number(e.target.value); draw(); });
  $("#lf-hide").addEventListener("change", (e) => { st.hide = e.target.checked; draw(); });
  $("#lf-prev").addEventListener("change", async (e) => {
    const on = e.target.checked, r = await post("/api/settings", { learn_previews: on });
    if (!r.ok) { e.target.checked = !on; return; }
    learnPrev = on; draw();
  });
  draw();
  if (byId[arg]) openSheet(arg);
}
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && learnSheetClose) learnSheetClose(); });
window.addEventListener("hashchange", () => { if (learnSheetClose) { learnSheetBox().innerHTML = ""; document.body.classList.remove("ls-open"); learnSheetClose = null; } });
// "Learn why" links from the coach into the library
const LEARN_FOR = { threshold: "run-8020", intervals: "run-4x4", easy: "run-8020", long: "run-8020", zone2: "run-8020",
  upper: "st-volume", lower: "st-volume", full: "st-volume", full_b: "st-volume", breath: "br-resonance" };
const learnLink = (kind, label = "Why this works") => LEARN_FOR[kind] ? `<a class="learn-link" href="#/learn/${LEARN_FOR[kind]}">${label} →</a>` : "";

// ================================================================== Progress check: a story-style recap
// Full-screen slides that advance on their own (tap, arrows or Space to control; hold or the pause button to stop).
// Motion language: a logo sting, count-ups that ease out, rises with a 60 ms stagger, one light sweep per slide.
// Everything respects prefers-reduced-motion: final values at once, no auto-advance.
const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const PC_GROUP = { running: ["Running", 1], strength: ["Strength", 2], cycling: ["Cycling", 4], other: ["Other", 5] };
const PERIOD_NAME = { 4: "Last 4 weeks", 12: "Last 12 weeks", 26: "Last 6 months", 52: "Last 12 months" };
// Letters animate one by one, but a line may only break between words: each word is an unbreakable group
const split = (text, base = 0) => { let i = base;
  return text.split(" ").map((w) => `<span class="w">${[...w].map((ch) => `<span class="ch" style="--i:${i++}">${esc(ch)}</span>`).join("")}</span>`).join(" "); };

function countUp(el, to, digits = 0, dur = 1300) {
  if (!isNum(to)) { el.textContent = "–"; return; }
  if (reducedMotion()) { el.textContent = fmt.n(to, digits); return; }
  const t0 = performance.now(), ease = (x) => (x >= 1 ? 1 : 1 - Math.pow(2, -10 * x));
  const step = (now) => {
    const k = Math.min(1, (now - t0) / dur);
    el.textContent = fmt.n(to * ease(k), digits);
    if (k < 1 && el.isConnected) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
const runCounts = (root) => root.querySelectorAll("[data-count]").forEach((el, i) =>
  setTimeout(() => countUp(el, Number(el.dataset.count), Number(el.dataset.digits || 0)), 250 + i * 160));

function pcRecord(r) {
  if (r.time_s) return { what: r.what, value: fmt.dur(r.time_s), note: r.previous_s ? `${fmt.n(r.previous_s - r.time_s)} s faster` : "first on record" };
  return { what: r.what.replace(" (est. 1RM)", ""), value: `${fmt.n(r.kg, 1)} kg`, note: r.previous_kg ? `+${fmt.n(r.kg - r.previous_kg, 1)} kg est. max` : "first estimate" };
}

function progressSlides(d) {
  const S = [], N = d.now, P = d.prev, wk = d.weeks, hasPrev = P.sessions > 0;
  const range = `${fmt.dshort(d.start)} – ${fmt.dshort(d.end)}`;
  S.push({ id: "sting", dur: 3600, html: `<div class="pc-sting">
      <svg class="sting-mark" viewBox="0 0 120 120" aria-hidden="true"><rect class="sm-box" x="6" y="6" width="108" height="108" rx="34"/>
        <path class="sm-z" d="M35.6 39.2H82.4L37.6 80.4h26.8L86.8 57.2"/><circle class="sm-dot" cx="86.8" cy="57.2" r="9"/></svg>
      <div class="sting-sweep" aria-hidden="true"></div>
      <div class="pc-kicker rise" style="--d:1.25s">Your progress check</div>
      <h2 class="pc-title">${split(PERIOD_NAME[wk] || `Last ${wk} weeks`)}</h2>
      <div class="pc-sub rise" style="--d:1.9s">${esc(range)}</div></div>` });

  const perWeek = N.days / wk, cols = wk;
  S.push({ id: "days", dur: 5600, html: `<div class="pc-kicker rise">Showing up</div>
      <div class="pc-big"><span data-count="${N.days}">0</span></div><div class="pc-label rise" style="--d:.3s">training days</div>
      <div class="pc-cal ${wk > 12 ? "dense" : wk <= 4 ? "rows" : ""}" style="--cols:${cols}">${d.calendar.map((c, i) =>
        `<i class="l${c.min === 0 ? 0 : c.min < 30 ? 1 : c.min < 60 ? 2 : 3}" style="--i:${i};--n:${d.calendar.length}" title="${esc(fmt.dshort(c.date))}${c.min ? ` · ${c.min} min` : ""}"></i>`).join("")}</div>
      <p class="pc-line rise" style="--d:1.6s">That's <b>${fmt.n(perWeek, 1)}</b> a week.${d.streak_weeks >= 2 ? ` <b>${d.streak_weeks} weeks</b> in a row with 3+ days.` : ""}</p>` });

  const groups = Object.entries(N.hours_by_group).filter(([, h]) => h > 0);
  const diff = N.hours - P.hours;
  const vs = !hasPrev ? "" : Math.abs(diff) < 0.5 ? `About the same as the ${wk} weeks before.`
    : diff > 0 ? `<b>${fmt.n(diff, 1)} h more</b> than the ${wk} weeks before.` : `A lighter block than the ${wk} weeks before (${fmt.n(P.hours, 1)} h).`;
  S.push({ id: "hours", dur: 5600, html: `<div class="pc-kicker rise">Time invested</div>
      <div class="pc-big"><span data-count="${N.hours}" data-digits="1">0</span><small>h</small></div>
      <div class="pc-label rise" style="--d:.3s">of training${N.breathwork ? `, plus ${N.breathwork} breathwork session${N.breathwork > 1 ? "s" : ""}` : ""}</div>
      <div class="pc-split" role="img" aria-label="${esc(groups.map(([g, h]) => `${PC_GROUP[g][0]} ${fmt.n(h, 1)} hours`).join(", "))}">${groups.map(([g, h], i) =>
        `<span style="--w:${(h / N.hours) * 100}%;--c:${seriesColor(PC_GROUP[g][1])};--i:${i}"></span>`).join("")}</div>
      <div class="pc-legend rise" style="--d:1.2s">${groups.map(([g, h]) => `<span><i style="background:${seriesColor(PC_GROUP[g][1])}"></i>${PC_GROUP[g][0]} <b>${fmt.n(h, 1)} h</b></span>`).join("")}</div>
      ${vs ? `<p class="pc-line rise" style="--d:1.5s">${vs}</p>` : ""}` });

  const stats = [];
  if (N.run_km > 0) stats.push([N.run_km, 1, "km run", N.run_km >= 42.2 ? `about ${fmt.n(N.run_km / 42.195, 1)} marathons` : ""]);
  if (N.lifted_kg > 0) stats.push([N.lifted_kg, 0, "kg lifted", N.lifted_kg >= 3000 ? `the weight of ${fmt.n(N.lifted_kg / 1500)} cars, at 1.5 t each` : ""]);
  if (stats.length) S.push({ id: "volume", dur: 5200, html: `<div class="pc-kicker rise">Work done</div>
      <div class="pc-duo">${stats.map(([v, dg, l, eq], i) => `<div class="rise" style="--d:${0.15 + i * 0.35}s"><div class="pc-big sm"><span data-count="${v}" data-digits="${v < 100 ? dg : 0}">0</span></div>
        <div class="pc-label">${l}</div>${eq ? `<div class="pc-eq">${eq}</div>` : ""}</div>`).join("")}</div>` });

  const F = { ...d.fitness, series: d.fitness.series || [] };
  // history that starts inside the period has no "before" to compare with: show it as built from the first day
  const fresh = !isNum(F.from) && F.since && F.since > d.start && F.series.length >= 7;
  if (fresh) { F.from = F.series[0]; }
  if (isNum(F.from) && isNum(F.to) && F.series.length >= 7 && (F.from > 1 || fresh)) {
    const pct = fresh ? 0 : ((F.to - F.from) / F.from) * 100, up = pct >= 1, flat = !fresh && Math.abs(pct) < 1;
    const W = 640, H = 200, lo = Math.min(...F.series) * 0.92, hi = Math.max(...F.series) * 1.04;
    const pts = F.series.map((v, i) => `${((i / (F.series.length - 1)) * W).toFixed(1)},${(H - ((v - lo) / (hi - lo || 1)) * H).toFixed(1)}`);
    const why = fresh ? `Built from zero since your first session on ${esc(fmt.dshort(F.since))}. It grows from weeks of steady training.`
      : up || flat ? "It builds from weeks of steady training, not single big sessions."
      : hasPrev && P.run_km - N.run_km > 10 ? `It follows your training load, and running went from ${fmt.n(P.run_km)} km to ${fmt.n(N.run_km)} km.`
      : "It follows your recent training load, so lighter weeks show up here first.";
    S.push({ id: "fitness", dur: 5600, html: `<div class="pc-kicker rise">Fitness</div>
      <h2 class="pc-head rise" style="--d:.15s">${fresh ? `Fitness built to ${fmt.n(F.to, 1)}` : flat ? "Fitness held steady" : up ? `Fitness up ${fmt.n(pct)}%` : `Fitness eased ${fmt.n(-pct)}%`}</h2>
      <svg class="pc-line-chart" viewBox="-8 -12 ${W + 16} ${H + 24}" role="img" aria-label="Fitness from ${fmt.n(F.from, 1)} to ${fmt.n(F.to, 1)}">
        <polyline points="${pts.join(" ")}" pathLength="1"/><circle cx="${pts[pts.length - 1].split(",")[0]}" cy="${pts[pts.length - 1].split(",")[1]}" r="7"/></svg>
      <div class="pc-ends rise" style="--d:1.4s"><span>${fmt.n(F.from, 1)}<small>${esc(fmt.dshort(fresh ? F.since : d.start))}</small></span><span>${fmt.n(F.to, 1)}<small>today</small></span></div>
      <p class="pc-line rise" style="--d:1.7s">${why}</p>` });
  }

  if (d.changes.length) {
    const best = d.changes[0], gain = best.change > 0, worst = d.changes[d.changes.length - 1];
    const flat = !gain && worst.change > -2; // every axis within a point of where it was
    S.push({ id: "shape", dur: 6200, html: `<div class="pc-kicker rise">Your shape</div>
      <h2 class="pc-head rise" style="--d:.15s">${gain ? `${esc(best.label)} <span class="up">${fmt.signed(best.change)}</span>` : flat ? "Your shape held steady" : "Your shape shifted"}</h2>
      <div class="pc-hex-wrap"><svg class="pc-hex" viewBox="0 0 360 330" aria-hidden="true"></svg></div>
      <div class="pc-key rise" style="--d:1.6s"><i class="now"></i>now <i class="then"></i>${esc((PERIOD_NAME[wk] || "").replace(/^last /i, "").toLowerCase() || `${wk} weeks`)} ago</div>
      <p class="pc-line rise" style="--d:1.9s">${gain ? `Your biggest gain, from ${best.from} to ${best.to}.` : flat ? "No axis moved by more than a point."
        : `Nothing rose this time; ${esc(worst.label)} eased from ${worst.from} to ${worst.to}. Steady weeks bring it back.`}${d.changes.filter((c) => c.change > 0).length > 1
        ? ` Also up: ${d.changes.slice(1).filter((c) => c.change > 0).slice(0, 2).map((c) => `${esc(c.label)} ${fmt.signed(c.change)}`).join(", ")}.` : ""}</p>`,
      enter: (root) => drawHexMorph(root.querySelector(".pc-hex"), d.shape, best.axis) });
  }

  if (d.records.length) {
    const R = d.records.slice(0, 5).map(pcRecord), more = d.records.length - R.length;
    S.push({ id: "records", dur: 5200 + R.length * 250, html: `<div class="pc-kicker rise">New records</div>
      <div class="pc-big sm"><span data-count="${d.records.length}">0</span></div><div class="pc-label rise" style="--d:.2s">personal record${d.records.length > 1 ? "s" : ""}</div>
      <ul class="pc-list">${R.map((r, i) => `<li class="rise" style="--d:${0.6 + i * 0.18}s"><span>${esc(r.what)}</span><b>${esc(r.value)}</b><em>${esc(r.note)}</em></li>`).join("")}</ul>
      ${more > 0 ? `<p class="pc-line rise" style="--d:${0.6 + R.length * 0.18}s">+ ${more} more in your records.</p>` : ""}` });
  }

  if (d.unlocked.length) {
    S.push({ id: "skills", dur: 5000, html: `<div class="pc-kicker rise">Skills unlocked</div>
      <h2 class="pc-head rise" style="--d:.15s">${d.unlocked.length} level${d.unlocked.length > 1 ? "s" : ""} up</h2>
      <div class="pc-badges">${d.unlocked.slice(0, 8).map((u, i) => `<span class="pop" style="--d:${0.5 + i * 0.12}s"><b>L${u.level}</b>${esc(u.name)}</span>`).join("")}</div>` });
  }

  if (d.adherence.planned && isNum(d.adherence.pct)) {
    const p = d.adherence.pct, C = 2 * Math.PI * 70;
    S.push({ id: "plan", dur: 5000, html: `<div class="pc-kicker rise">Plan vs reality</div>
      <div class="pc-ring"><svg viewBox="0 0 170 170" aria-hidden="true"><circle cx="85" cy="85" r="70" class="bg"/>
        <circle cx="85" cy="85" r="70" class="fg" style="--len:${(C * Math.min(p, 100)) / 100};--c:${C}" transform="rotate(-90 85 85)"/></svg>
        <div><span data-count="${p}">0</span><small>%</small></div></div>
      <p class="pc-line rise" style="--d:1.2s">of planned sessions done${p >= 80 ? ". That's what makes plans work." : p >= 50 ? ". Moving sessions counts; life happens." : ". The plan adapts to the days you can actually train."}</p>` });
  }

  const A = d.archetype, changed = A.then.name !== A.now.name && A.then.name !== "Getting started";
  const od = isNum(d.overall.from) && isNum(d.overall.to) ? d.overall.to - d.overall.from : null;
  const hexMark = (() => { // the shape you ended on, as a quiet emblem behind the name
    const sh = d.shape; if (!sh || !sh.axes) return "";
    const n = sh.axes.length, pt = (i, v) => { const a = -Math.PI / 2 + (i * 2 * Math.PI) / n; return [100 + Math.cos(a) * 90 * (v / 100), 100 + Math.sin(a) * 90 * (v / 100)]; };
    const poly = (vals) => vals.map((v, i) => pt(i, v).map((x) => x.toFixed(1)).join(",")).join(" ");
    return `<svg class="pc-emblem" viewBox="0 0 200 200" aria-hidden="true"><polygon class="ring" points="${poly(sh.axes.map(() => 100))}"/>
      <polygon class="fill" points="${poly(sh.axes.map((k) => sh.now[k] ?? 0))}"/></svg>`;
  })();
  S.push({ id: "finale", dur: 0, html: `${hexMark}<div class="pc-kicker rise">${changed ? `From ${esc(A.then.name)} to` : "You are"}</div>
      <h2 class="pc-arch">${split(A.now.name.toUpperCase())}</h2>
      <p class="pc-line rise" style="--d:1.1s">${esc(A.now.line)}</p>
      ${isNum(d.overall.to) ? `<div class="pc-score rise" style="--d:1.4s">${esc(d.overall_name)} <b data-count="${d.overall.to}">0</b>${od ? ` <span class="${od > 0 ? "up" : "down"}">${fmt.signed(od)}</span>` : ""}</div>` : ""}
      <div class="pc-actions rise" style="--d:1.8s"><button class="btn" type="button" data-pc="share">Download card</button>
        <button class="btn ghost" type="button" data-pc="replay">Watch again</button><button class="btn ghost" type="button" data-pc="close">Done</button></div>
      <div class="pc-periods rise" style="--d:2s"><span>See another period:</span>${[4, 12, 26, 52].filter((w) => w !== wk).map((w) =>
        `<button type="button" data-weeks="${w}">${PERIOD_NAME[w].replace("Last ", "")}</button>`).join("")}</div>` });
  return S;
}

function drawHexMorph(svg, sh, hot) {
  const cx = 180, cy = 168, R = 118, n = sh.axes.length;
  const pt = (i, v) => { const a = -Math.PI / 2 + (i * 2 * Math.PI) / n; return [cx + Math.cos(a) * R * (v / 100), cy + Math.sin(a) * R * (v / 100)]; };
  const poly = (vals) => vals.map((v, i) => pt(i, v ?? 0).map((x) => x.toFixed(1)).join(",")).join(" ");
  const then = sh.axes.map((k) => sh.then[k] ?? sh.now[k] ?? 0), now = sh.axes.map((k) => sh.now[k] ?? 0);
  let s = [40, 70, 100].map((r) => `<polygon class="grid" points="${poly(sh.axes.map(() => r))}"/>`).join("");
  s += `<polygon class="then" points="${poly(then)}"/><polygon class="now" points="${poly(then)}"/>`;
  sh.axes.forEach((k, i) => {
    const [x, y] = pt(i, 128);
    s += `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" class="${k === hot ? "hot" : ""}" text-anchor="middle" dominant-baseline="middle">${esc(sh.labels[k])}</text>`;
  });
  svg.innerHTML = s;
  const el = svg.querySelector(".now");
  if (reducedMotion()) { el.setAttribute("points", poly(now)); return; }
  const t0 = performance.now() + 500, dur = 1400, ease = (x) => 1 - Math.pow(1 - x, 4);
  const step = (t) => {
    const k = Math.max(0, Math.min(1, (t - t0) / dur)), e = ease(k);
    el.setAttribute("points", poly(then.map((v, i) => v + (now[i] - v) * e)));
    if (k < 1 && el.isConnected) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

let pcState = null, pcToken = 0;
async function openProgress(weeks = 4) {
  closeProgress(false);
  const token = ++pcToken; // a later open, or a close, while this one loads wins
  const d = await api(`/api/progress?weeks=${weeks}`);
  if (token !== pcToken) return;
  const ov = document.createElement("div");
  ov.className = "pc-overlay"; ov.setAttribute("role", "dialog"); ov.setAttribute("aria-modal", "true"); ov.setAttribute("aria-label", "Progress check");
  if (d.empty) {
    ov.innerHTML = `<div class="pc-stage"><div class="pc-slide on"><div class="pc-kicker">Progress check</div><h2 class="pc-head">Not enough yet</h2>
      <p class="pc-line">${esc(d.message)}</p><div class="pc-actions"><button class="btn" type="button" data-pc="close">Close</button></div></div></div>`;
    document.body.appendChild(ov); document.body.classList.add("pc-open");
    ov.querySelector("[data-pc=close]").addEventListener("click", () => closeProgress());
    const keys = (e) => { if (e.key === "Escape") closeProgress(); };
    document.addEventListener("keydown", keys);
    pcState = { ov, timer: null, keys }; ov.querySelector("button").focus();
    return;
  }
  const slides = progressSlides(d), reduce = reducedMotion();
  ov.innerHTML = `<div class="pc-bars">${slides.map(() => `<span><i></i></span>`).join("")}</div>
    <div class="pc-top"><span class="pc-brand">zmena · progress check</span>
      <button class="pc-icon" type="button" data-pc="pause" aria-label="Pause">❚❚</button><button class="pc-icon" type="button" data-pc="close" aria-label="Close">✕</button></div>
    <div class="pc-stage">${slides.map((s, i) => `<section class="pc-slide pc-${s.id}" data-i="${i}" aria-hidden="true">${s.html}</section>`).join("")}</div>
    <button class="pc-nav prev" type="button" aria-label="Previous"></button><button class="pc-nav next" type="button" aria-label="Next"></button>
    <div class="pc-live sr" aria-live="polite"></div>`;
  document.body.appendChild(ov); document.body.classList.add("pc-open");
  const st = pcState = { ov, slides, i: -1, timer: null, left: 0, started: 0, paused: reduce, d, weeks };
  const bars = [...ov.querySelectorAll(".pc-bars i")];
  const setPaused = (p) => {
    st.paused = p; ov.classList.toggle("paused", p);
    const b = ov.querySelector("[data-pc=pause]"); b.textContent = p ? "▶" : "❚❚"; b.setAttribute("aria-label", p ? "Play" : "Pause");
    clearTimeout(st.timer);
    if (p) { st.left -= performance.now() - st.started; } else schedule(st.left);
  };
  const schedule = (ms) => {
    clearTimeout(st.timer);
    if (!slides[st.i].dur || st.paused) return;
    st.started = performance.now(); st.left = ms;
    st.timer = setTimeout(() => go(st.i + 1), ms);
  };
  const go = (i) => {
    if (i < 0) i = 0;
    if (i >= slides.length) return;
    const prev = ov.querySelector(".pc-slide.on");
    if (prev) { prev.classList.remove("on"); prev.setAttribute("aria-hidden", "true"); }
    st.i = i;
    const el = ov.querySelector(`.pc-slide[data-i="${i}"]`);
    // restart CSS animations by re-inserting the content
    el.innerHTML = slides[i].html; el.classList.add("on"); el.setAttribute("aria-hidden", "false");
    bars.forEach((b, j) => { b.style.animation = "none"; b.style.width = j < i ? "100%" : "0"; });
    const bar = bars[i]; void bar.offsetWidth;
    if (slides[i].dur && !reduce) { bar.style.width = ""; bar.style.animation = `pc-fill ${slides[i].dur}ms linear forwards`; }
    else bar.style.width = "100%";
    runCounts(el);
    if (slides[i].enter) slides[i].enter(el);
    wireFinale(el);
    ov.querySelector(".pc-live").textContent = `Slide ${i + 1} of ${slides.length}: ${el.querySelector(".pc-kicker")?.textContent || ""}`;
    schedule(slides[i].dur);
  };
  const wireFinale = (el) => {
    el.querySelectorAll("[data-pc]").forEach((b) => b.addEventListener("click", (e) => {
      e.stopPropagation();
      if (b.dataset.pc === "close") closeProgress();
      if (b.dataset.pc === "replay") go(0);
      if (b.dataset.pc === "share") shareButtonOnce(b, () => downloadProgressCard(d));
    }));
    el.querySelectorAll("[data-weeks]").forEach((b) => b.addEventListener("click", (e) => { e.stopPropagation(); openProgress(Number(b.dataset.weeks)); }));
  };
  const tap = (dir) => () => { if (st.justHeld) { st.justHeld = false; return; } go(st.i + dir); }; // a hold isn't a tap
  ov.querySelector(".pc-nav.next").addEventListener("click", tap(1));
  ov.querySelector(".pc-nav.prev").addEventListener("click", tap(-1));
  ov.querySelector(".pc-top [data-pc=close]").addEventListener("click", () => closeProgress());
  ov.querySelector(".pc-top [data-pc=pause]").addEventListener("click", () => setPaused(!st.paused));
  let hold = null; // press and hold on the slide to pause, like stories; buttons keep their own meaning
  ov.addEventListener("pointerdown", (e) => {
    if (e.target.closest(".pc-top, [data-pc], [data-weeks]") || st.paused) return;
    hold = setTimeout(() => { hold = "held"; st.justHeld = true; setPaused(true); }, 220);
  });
  const release = () => { if (hold === "held") setPaused(false); else clearTimeout(hold); hold = null; };
  ov.addEventListener("pointerup", release); ov.addEventListener("pointercancel", release);
  st.keys = (e) => {
    if (e.key === "Escape") closeProgress();
    else if (e.key === "ArrowRight") go(st.i + 1);
    else if (e.key === "ArrowLeft") go(st.i - 1);
    else if (e.key === " " && !(e.target instanceof HTMLButtonElement)) { e.preventDefault(); setPaused(!st.paused); }
  };
  document.addEventListener("keydown", st.keys);
  if (reduce) ov.classList.add("paused");
  ov.querySelector("[data-pc=pause]").textContent = reduce ? "▶" : "❚❚";
  ov.querySelector(".pc-top [data-pc=close]").focus({ preventScroll: true });
  go(0);
}
function shareButtonOnce(btn, make) {
  if (btn.disabled) return;
  const label = btn.textContent; btn.disabled = true; btn.textContent = "Drawing…";
  Promise.resolve().then(make).catch(() => alert("Sorry, the share card could not be drawn in this browser."))
    .finally(() => { btn.disabled = false; btn.textContent = label; });
}
function closeProgress(updateHash = true) {
  pcToken++; // cancels an open still loading
  if (!pcState) return;
  clearTimeout(pcState.timer);
  if (pcState.keys) document.removeEventListener("keydown", pcState.keys);
  pcState.ov.remove(); pcState = null;
  document.body.classList.remove("pc-open");
  if (updateHash && location.hash.startsWith("#/progress")) history.replaceState(null, "", "#/");
}
async function renderProgress(app, arg) {
  await renderToday(app);
  openProgress(Number(arg) || 4);
}
window.addEventListener("hashchange", () => { if (!location.hash.startsWith("#/progress")) closeProgress(false); });

function progressCardBody(d) {
  const N = d.now, A = d.archetype.now;
  const stat = (x, label, value) => `<g transform="translate(${x} 300)"><text font-size="17" font-weight="600" letter-spacing="2" fill="${CARD.text3}">${label}</text>
    <text y="84" ${D} font-size="92" font-weight="700" fill="${CARD.text}">${value}</text></g>`;
  const third = N.run_km > 0 ? ["KM RUN", fmt.n(N.run_km, N.run_km < 100 ? 1 : 0)] : ["KG LIFTED", fmt.n(N.lifted_kg)];
  const wins = d.records.slice(0, 3).map(pcRecord).map((r) => `${r.what} ${r.value}`);
  return `<text x="64" y="96" font-size="18" font-weight="600" letter-spacing="3" fill="${CARD.accent}">MY PROGRESS CHECK · ${esc((PERIOD_NAME[d.weeks] || "").toUpperCase())}</text>
    <text x="64" y="176" ${D} font-size="72" font-weight="700" fill="${CARD.text}">${esc(A.name.toUpperCase())}</text>
    <text x="64" y="218" font-size="21" fill="${CARD.text2}">${esc(fmt.dshort(d.start))} – ${esc(fmt.dshort(d.end))}${isNum(d.overall.to) ? ` · ${esc(d.overall_name)} ${d.overall.to}` : ""}</text>
    ${stat(64, "TRAINING DAYS", N.days)}${stat(330, "HOURS", fmt.n(N.hours, 1))}${stat(600, third[0], third[1])}
    <g transform="translate(910 300)"><text font-size="17" font-weight="600" letter-spacing="2" fill="${CARD.text3}">RECORDS</text>
      ${wins.length ? wins.map((w, i) => `<text y="${44 + i * 36}" font-size="21" fill="${CARD.text}"><tspan fill="${CARD.up}">●</tspan> ${esc(w.length > 22 ? w.slice(0, 21) + "…" : w)}</text>`).join("")
        : `<text y="44" font-size="21" fill="${CARD.text2}">Building the base.</text>`}</g>`;
}
function downloadProgressCard(d) { return downloadCard(progressCardBody(d), `zmena-progress-${d.weeks}w-${d.end}.png`); }

// ---------- share cards: 1200×630 PNGs in the ink style. An SVG drawn as an image can't load
// web fonts, so Barlow Condensed is fetched once and embedded as base64.
let _cardFonts = null;
function cardFonts() {
  if (!_cardFonts) {
    const b64 = (url) => fetch(url).then((r) => r.ok ? r.blob() : Promise.reject(r.status)).then((b) => new Promise((ok, no) => {
      const f = new FileReader(); f.onload = () => ok(f.result.split(",")[1]); f.onerror = no; f.readAsDataURL(b);
    }));
    _cardFonts = Promise.all([b64("/static/fonts/BarlowCondensed-SemiBold.ttf"), b64("/static/fonts/BarlowCondensed-Bold.ttf")])
      .then(([semi, bold]) => `@font-face{font-family:"ZD";font-weight:600;src:url(data:font/ttf;base64,${semi}) format("truetype")}
        @font-face{font-family:"ZD";font-weight:700;src:url(data:font/ttf;base64,${bold}) format("truetype")}`)
      .catch(() => { _cardFonts = null; return ""; }); // no font: fall back to the system face, try again next time
  }
  return _cardFonts;
}
const CARD = { W: 1200, H: 630, ink: "#0f1318", panel: "#161b22", text: "#eef1f5", text2: "#9ba5b3", text3: "#6b7684", line: "rgba(255,255,255,0.10)", accent: "#6fb0ff", up: "#4cc38a", down: "#ff8a7a" };
const D = `font-family="ZD,'Barlow Condensed',Bahnschrift,'Arial Narrow',sans-serif"`;
function cardFrame(body, fontCss) {
  const { W, H } = CARD;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" font-family="system-ui,-apple-system,'Segoe UI',sans-serif">
    <style>${fontCss}</style>
    <defs><linearGradient id="zg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#161d27"/><stop offset="1" stop-color="${CARD.ink}"/></linearGradient></defs>
    <rect width="${W}" height="${H}" fill="url(#zg)"/>
    <rect x="0" y="0" width="${W}" height="6" fill="${CARD.accent}"/>
    ${body}
    <g transform="translate(64 556)"><rect width="34" height="34" rx="10" fill="#257de0"/>
      <path d="M10 11.1H23.4L10.6 22.9h7.6L24.6 16.3" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/><circle cx="24.6" cy="16.3" r="2.6" fill="#fff"/>
      <text x="46" y="26" font-size="28" font-weight="750" letter-spacing="-0.9" fill="${CARD.text}">zmena</text></g>
    <text x="${W - 64}" y="583" font-size="18" text-anchor="end" fill="${CARD.text3}">free and local · see what's changing</text>
  </svg>`;
}
async function downloadCard(body, filename) {
  const svg = cardFrame(body, await cardFonts());
  const img = new Image();
  await new Promise((ok, no) => { img.onload = ok; img.onerror = no; img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg); })
    .catch(() => { throw new Error("draw"); });
  const cv = document.createElement("canvas"); cv.width = CARD.W * 2; cv.height = CARD.H * 2;
  const g = cv.getContext("2d"); g.scale(2, 2); g.drawImage(img, 0, 0);
  const a = document.createElement("a"); a.download = filename; a.href = cv.toDataURL("image/png"); a.click();
  return svg;
}
function shareButton(btn, make) { // disable while drawing, explain failures inline
  btn.addEventListener("click", async () => {
    const label = btn.textContent; btn.disabled = true; btn.textContent = "Drawing…";
    try { await make(); } catch (e) { alert("Sorry, the share card could not be drawn in this browser."); }
    btn.disabled = false; btn.textContent = label;
  });
}

function shapeCardBody(d) {
  const c = { grid: "rgba(255,255,255,0.14)", text: CARD.text, text2: CARD.text2, text3: CARD.text3, accent: CARD.accent, then: "#5c6672", surface: CARD.ink, goal: "#b49cff" };
  const radar = radarSVG(d, c, { size: 500, hover: false, attrs: `x="40" y="40" width="500" height="500"` });
  const rows = d.axes.map((k, i) => {
    const s = d.now[k].score, y = 284 + i * 38;
    return `<text x="640" y="${y}" font-size="20" fill="${CARD.text2}">${esc(d.labels[k])}</text>
      <rect x="820" y="${y - 12}" width="240" height="6" rx="3" fill="${CARD.line}"/>
      ${s != null ? `<rect x="820" y="${y - 12}" width="${Math.max(6, 2.4 * s)}" height="6" rx="3" fill="${CARD.accent}"/>` : ""}
      <text x="1136" y="${y + 2}" ${D} font-size="28" font-weight="700" text-anchor="end" fill="${CARD.text}">${s ?? "–"}</text>`;
  }).join("");
  return `${radar}
    <text x="640" y="110" font-size="18" font-weight="600" letter-spacing="3" fill="${CARD.accent}">MY ATHLETE SHAPE</text>
    <text x="640" y="182" ${D} font-size="76" font-weight="700" fill="${CARD.text}">${esc(d.archetype.name.toUpperCase())}</text>
    <text x="640" y="226" font-size="21" fill="${CARD.text2}">${esc(d.overall_name)} <tspan font-weight="700" fill="${CARD.text}">${d.overall ?? "–"}</tspan> · ${esc(new Date().toLocaleDateString(undefined, { month: "long", year: "numeric" }))}</text>
    ${rows}
    <g transform="translate(640 532)" font-size="16" fill="${CARD.text2}">${[
      ["now", `<line x2="26" stroke="${c.accent}" stroke-width="3"/>`, true],
      [`${d.weeks_back} weeks ago`, `<line x2="26" stroke="${c.then}" stroke-width="2" stroke-dasharray="5 4"/>`, d.axes.some((k) => isNum(d.then[k].score))],
      ["my goal", `<line x2="26" stroke="${c.goal}" stroke-width="2"/>`, d.goal_shape && Object.keys(d.goal_shape).length],
    ].filter((x) => x[2]).map(([t, m], i) => `<g transform="translate(${i * 170} 0)">${m}<text x="36" y="6">${esc(t)}</text></g>`).join("")}</g>`;
}
function downloadShareCard(d) { return downloadCard(shapeCardBody(d), "zmena-athlete-shape.png"); }

function weekCardBody(r) {
  const delta = (a, b, digits = 0) => {
    if (!b) return "";
    const up = a >= b;
    return `<tspan fill="${up ? CARD.up : CARD.down}">${up ? "▲" : "▼"} ${fmt.n(Math.abs(a - b), digits)}</tspan><tspan fill="${CARD.text3}"> vs 4-wk avg</tspan>`;
  };
  const stat = (x, label, value, sub) => `<g transform="translate(${x} 300)">
      <text font-size="17" font-weight="600" letter-spacing="2" fill="${CARD.text3}">${label}</text>
      <text y="84" ${D} font-size="96" font-weight="700" fill="${CARD.text}">${value}</text>
      <text y="120" font-size="18">${sub || ""}</text></g>`;
  const wins = [...r.prs.map((p) => `${p.what} ${p.time_s ? fmt.dur(p.time_s) : fmt.n(p.kg, 1) + " kg"}`),
    ...r.unlocked.map((u) => `${u.name} level ${u.level}`),
    ...r.shape_changes.filter((c) => c.change > 0).map((c) => `${c.label} ${c.from} → ${c.to}`)].slice(0, 3);
  // the verdict is the headline; long ones wrap onto a second line
  const words = r.verdict.split(" "), l1 = [], l2 = [];
  words.forEach((w) => ((l1.join(" ") + " " + w).length <= 62 && !l2.length ? l1 : l2).push(w));
  const l2s = l2.join(" ");
  return `<text x="64" y="96" font-size="18" font-weight="600" letter-spacing="3" fill="${CARD.accent}">MY WEEK · ${esc(fmt.dshort(r.week_start).toUpperCase())} – ${esc(fmt.dshort(r.week_end).toUpperCase())}</text>
    <text x="64" y="160" ${D} font-size="50" font-weight="700" fill="${CARD.text}">${esc(l1.join(" "))}</text>
    ${l2s ? `<text x="64" y="214" ${D} font-size="50" font-weight="700" fill="${CARD.text}">${esc(l2s.length > 62 ? l2s.slice(0, 60) + "…" : l2s)}</text>` : ""}
    ${stat(64, "TRAINING DAYS", r.days, `<tspan fill="${CARD.text3}">${r.sessions} session${r.sessions === 1 ? "" : "s"}</tspan>`)}
    ${stat(330, "HOURS", fmt.n(r.hours, 1), delta(r.hours, r.hours_avg, 1))}
    ${stat(620, "TRAINING LOAD", fmt.n(r.load), delta(r.load, r.load_avg))}
    <g transform="translate(910 300)"><text font-size="17" font-weight="600" letter-spacing="2" fill="${CARD.text3}">WINS</text>
      ${wins.length ? wins.map((w, i) => `<text y="${44 + i * 36}" font-size="21" fill="${CARD.text}"><tspan fill="${CARD.up}">●</tspan> ${esc(w.length > 24 ? w.slice(0, 23) + "…" : w)}</text>`).join("")
        : `<text y="44" font-size="21" fill="${CARD.text2}">Showing up counts.</text>`}</g>`;
}
function downloadWeekCard(r) { return downloadCard(weekCardBody(r), `zmena-week-${r.week_start}.png`); }

route();
