// CarbonVerify - SPA core: router, API client, formatting, icons, chart theming.

export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// ------------------------------------------------------------------ API
// Static demo (GitHub Pages): the API responses were snapshotted by scripts/build_demo.py.
export const DEMO = true;
const DEMO_POSTS = { "/api/ledger/tamper-demo": "api/ledger/tamper-demo.json" };
const slug = (s) => String(s).replace(/[^A-Za-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
function demoUrl(path) {
  if (DEMO_POSTS[path]) return DEMO_POSTS[path];
  const [p, q] = path.split("?");
  let f = decodeURIComponent(p).replace(/^\//, "");
  if (q) { const s = new URLSearchParams(q); f += `/${slug(s.get("depth"))}__${s.get("metric")}`; }
  return `${f}.json`;
}
export async function api(path, opts = {}) {
  const method = (opts.method || "GET").toUpperCase();
  if (method !== "GET" && !DEMO_POSTS[path]) {
    throw new Error("This is the read-only web demo. Predictions, uploads and re-verification run the Python model - clone the repo and run `python serve.py` to try them.");
  }
  const res = await fetch(demoUrl(path));
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try { const j = await res.json(); msg = j.detail || msg; } catch (_) { /* not json */ }
    throw new Error(msg);
  }
  return res.json();
}

// ------------------------------------------------------------------ formatting
const nf = (d) => new Intl.NumberFormat("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
export const fmt = {
  n: (v, d = 0) => (v == null || Number.isNaN(v) ? "—" : nf(d).format(v)),
  pct: (v, d = 1) => (v == null ? "—" : `${nf(d).format(v * 100)}%`),
  compact: (v) => {
    if (v == null) return "—";
    const a = Math.abs(v);
    if (a >= 1e6) return `${nf(2).format(v / 1e6)}M`;
    if (a >= 1e4) return `${nf(0).format(v / 1e3)}k`;
    if (a >= 1e3) return `${nf(1).format(v / 1e3)}k`;
    return nf(0).format(v);
  },
  signed: (v, d = 1) => (v == null ? "—" : `${v >= 0 ? "+" : "−"}${nf(d).format(Math.abs(v))}`),
  date: (s) => (s ? new Date(s).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—"),
  bytes: (b) => (b > 1e6 ? `${nf(1).format(b / 1e6)} MB` : `${nf(0).format(b / 1e3)} KB`),
};

// ------------------------------------------------------------------ icons (lucide-style, 24px grid)
const P = {
  dashboard: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
  map: '<path d="M9 4 3 6.5v13.5l6-2.5 6 2.5 6-2.5V4l-6 2.5z"/><path d="M9 4v13.5M15 6.5V20"/>',
  spectrum: '<path d="M2 18c2.5 0 3-12 5.5-12S10 15 12 15s2.5-9 5-9 2.5 9 5 9"/><path d="M2 21h20"/>',
  model: '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 15h3M1 9h3M1 15h3"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
  chain: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
  database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  book: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5z"/><path d="M4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5M12 3v12"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5M12 15V3"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  checkCircle: '<circle cx="12" cy="12" r="10"/><path d="m8 12 3 3 5-6"/>',
  alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  xCircle: '<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6M9 9l6 6"/>',
  octagon: '<path d="M7.9 2h8.2L22 7.9v8.2L16.1 22H7.9L2 16.1V7.9z"/><path d="M12 8v4M12 16h.01"/>',
  flag: '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><path d="M4 22v-7"/>',
  scale: '<path d="M12 3v18M5 21h14M3 7h18"/><path d="m6 7-3 7a3.5 3.5 0 0 0 6 0zM18 7l-3 7a3.5 3.5 0 0 0 6 0z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  refresh: '<path d="M21 12a9 9 0 0 1-15 6.7L3 16"/><path d="M3 12a9 9 0 0 1 15-6.7L21 8"/><path d="M21 3v5h-5M3 21v-5h5"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h5"/>',
  layers: '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5M2 12l10 5 10-5"/>',
  leaf: '<path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.5 19 2c1 2 2 4.2 2 8 0 5.5-4.8 10-10 10z"/><path d="M2 21c0-3 1.9-5.4 5.2-6.1A20 20 0 0 1 13 12"/>',
  zap: '<path d="M13 2 3 14h9l-1 8 10-12h-9z"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  hash: '<path d="M4 9h16M4 15h16M10 3 8 21M16 3l-2 18"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  printer: '<path d="M6 9V2h12v7"/><rect x="6" y="14" width="12" height="8"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  target: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 9h6v6H9zM9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/>',
  grid: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18M15 3v18"/>',
  clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  pin: '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0z"/><circle cx="12" cy="10" r="3"/>',
  close: '<path d="M18 6 6 18M6 6l12 12"/>',
  sparkle: '<path d="M12 3l1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2z"/>',
  flask: '<path d="M9 3h6M10 3v6L4.5 18.5A2 2 0 0 0 6.2 21h11.6a2 2 0 0 0 1.7-2.5L14 9V3"/><path d="M7 15h10"/>',
};
export const icon = (name, cls = "") =>
  `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[name] || ""}</svg>`;

// ------------------------------------------------------------------ verdict / status helpers
export const VERDICT = {
  VERIFIED: { icon: "checkCircle", label: "Verified", color: "--good", text: "Claim supported - credits can be issued in full." },
  ADJUSTED: { icon: "scale", label: "Adjusted", color: "--warn", text: "Claim exceeds verifiable removals - issuance capped." },
  FLAGGED: { icon: "flag", label: "Flagged", color: "--serious", text: "Material issues found - sent for manual audit." },
  REJECTED: { icon: "xCircle", label: "Rejected", color: "--crit", text: "Claim cannot be supported - no credits issued." },
};
export const badge = (v) => {
  const d = VERDICT[v] || { icon: "info", label: v };
  return `<span class="badge b-${v}">${icon(d.icon)}${esc(d.label)}</span>`;
};
export const checkBadge = (s) =>
  `<span class="badge b-${s}">${icon(s === "pass" ? "check" : s === "warn" ? "alert" : "xCircle")}${s === "pass" ? "Pass" : s === "warn" ? "Warning" : "Fail"}</span>`;
export const riskBar = (r) => {
  const c = r >= 60 ? "var(--crit)" : r >= 30 ? "var(--serious)" : r >= 10 ? "var(--warn)" : "var(--good)";
  return `<div class="risk"><div class="risk-track"><div class="risk-fill" style="width:${Math.max(r, 3)}%;background:${c}"></div></div><span class="num small">${r}</span></div>`;
};

// ------------------------------------------------------------------ colors
export const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
export const SOC_BREAKS = [0.5, 1, 1.5, 2, 3, 5];
export const socColor = (v) => {
  let i = 0;
  while (i < SOC_BREAKS.length && v >= SOC_BREAKS[i]) i++;
  return css(`--soc-${i}`);
};
export const socRamp = () => [0, 1, 2, 3, 4, 5, 6].map((i) => css(`--soc-${i}`));
export const alpha = (hex, a) => {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
};

// ------------------------------------------------------------------ charts
let charts = [];
export function chart(el, config) {
  const C = window.Chart;
  C.defaults.font.family = css("--font").replace(/"/g, "") || "system-ui";
  C.defaults.font.size = 12;
  C.defaults.color = css("--ink-2");
  C.defaults.borderColor = css("--grid");
  const tt = C.defaults.plugins.tooltip;
  Object.assign(tt, {
    backgroundColor: css("--surface"), titleColor: css("--ink"), bodyColor: css("--ink-2"),
    borderColor: css("--border-strong"), borderWidth: 1, padding: 10, cornerRadius: 8,
    boxPadding: 4, usePointStyle: true, titleFont: { weight: "600" },
  });
  C.defaults.plugins.legend.labels.usePointStyle = true;
  C.defaults.plugins.legend.labels.boxWidth = 8;
  C.defaults.plugins.legend.labels.boxHeight = 8;
  C.defaults.elements.bar.borderRadius = 4;
  C.defaults.elements.line.borderWidth = 2;
  C.defaults.maintainAspectRatio = false;
  C.defaults.animation.duration = 450;
  const c = new C(typeof el === "string" ? $(el) : el, config);
  charts.push(c);
  return c;
}
export const axis = (title, extra = {}) => ({
  grid: { color: css("--grid"), drawTicks: false },
  border: { color: css("--axis") },
  ticks: { padding: 6, color: css("--muted") },
  title: title ? { display: true, text: title, color: css("--ink-2"), font: { weight: "550" } } : undefined,
  ...extra,
});
function destroyCharts() { charts.forEach((c) => c.destroy()); charts = []; }

// ------------------------------------------------------------------ basemap (Esri canvas tiles - no API key needed)
export function basemap() {
  const style = isDark() ? "World_Dark_Gray_Base" : "World_Light_Gray_Base";
  return L.tileLayer(`https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/${style}/MapServer/tile/{z}/{y}/{x}`, {
    attribution: "Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors", maxZoom: 16,
  });
}

// ------------------------------------------------------------------ toast / misc
export function toast(msg, err = false) {
  let box = $(".toast-box");
  if (!box) { box = document.createElement("div"); box.className = "toast-box"; document.body.appendChild(box); }
  const t = document.createElement("div");
  t.className = `toast${err ? " err" : ""}`;
  t.textContent = msg;
  box.appendChild(t);
  setTimeout(() => t.remove(), 4200);
}
export const loading = (msg = "Loading") => `<div class="loading"><div class="spinner"></div><div>${esc(msg)}…</div></div>`;
export function download(name, text, type = "text/csv") {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
export const toCSV = (rows) => {
  if (!rows.length) return "";
  const cols = Object.keys(rows[0]);
  const q = (v) => (v == null ? "" : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : v);
  return [cols.join(","), ...rows.map((r) => cols.map((c) => q(r[c])).join(","))].join("\n");
};
export function dropzone(el, onFile) {
  const input = document.createElement("input");
  input.type = "file"; input.accept = ".csv,text/csv"; input.hidden = true;
  el.appendChild(input);
  el.addEventListener("click", () => input.click());
  input.addEventListener("change", () => input.files[0] && onFile(input.files[0]));
  el.addEventListener("dragover", (e) => { e.preventDefault(); el.classList.add("drag"); });
  el.addEventListener("dragleave", () => el.classList.remove("drag"));
  el.addEventListener("drop", (e) => { e.preventDefault(); el.classList.remove("drag"); e.dataTransfer.files[0] && onFile(e.dataTransfer.files[0]); });
}

// ------------------------------------------------------------------ theme
const store = {
  get: (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch (_) { /* storage unavailable */ } },
};
export const isDark = () => document.documentElement.dataset.theme === "dark" ||
  (!document.documentElement.dataset.theme && matchMedia("(prefers-color-scheme: dark)").matches);
function applyTheme(t) {
  if (t) document.documentElement.dataset.theme = t; else delete document.documentElement.dataset.theme;
  $("#theme-btn").innerHTML = `${icon(isDark() ? "sun" : "moon")}<span>${isDark() ? "Light" : "Dark"} mode</span>`;
}

// ------------------------------------------------------------------ router
const ROUTES = [
  [/^$/, "overview", "Overview"],
  [/^map$/, "map", "SOC Map"],
  [/^lab$/, "lab", "Spectral Lab"],
  [/^model$/, "model", "Model Lab"],
  [/^verify$/, "verify", "Verification"],
  [/^verify\/new$/, "verify_new", "Verification"],
  [/^verify\/(.+)$/, "verify_detail", "Verification"],
  [/^certificate\/(\d+)$/, "certificate", "Audit Ledger"],
  [/^ledger$/, "ledger", "Audit Ledger"],
  [/^pipeline$/, "pipeline", "Data Pipeline"],
  [/^about$/, "about", "Methodology"],
];
let cleanup = null;
export const go = (h) => { location.hash = `#/${h}`; };
export function setCrumbs(parts) {
  $("#crumbs").innerHTML = parts.map((p, i) => (i === parts.length - 1 ? `<b>${esc(p)}</b>` : `<span>${esc(p)}</span>${icon("arrow")}`))
    .join(" ").replace(/<svg/g, '<svg style="width:12px;height:12px"');
}

async function route() {
  const hash = location.hash.replace(/^#\/?/, "").split("?")[0];
  const match = ROUTES.find(([re]) => re.test(hash)) || ROUTES[0];
  const [re, page, title] = match;
  const params = hash.match(re)?.slice(1) || [];
  if (cleanup) { try { cleanup(); } catch (_) { /* ignore */ } cleanup = null; }
  destroyCharts();
  $$(".nav a").forEach((a) => a.classList.toggle("active", a.dataset.nav === title));
  $(".sidebar").classList.remove("open");
  const content = $("#content");
  content.className = `content${page === "map" ? " full" : ""}`;
  content.innerHTML = loading();
  setCrumbs(["CarbonVerify", title]);
  document.title = `${title} · CarbonVerify`;
  window.scrollTo(0, 0);
  try {
    const mod = await import(`./pages/${page}.js`);
    cleanup = (await mod.render(content, ...params)) || null;
    content.classList.add("fade-in");
  } catch (e) {
    console.error(e);
    content.innerHTML = `<div class="card card-pad empty">${icon("octagon")}<h2 class="mt12">Something went wrong</h2><p class="mt8">${esc(e.message)}</p></div>`;
  }
}

// ------------------------------------------------------------------ boot
function boot() {
  applyTheme(store.get("cv-theme"));
  $("#theme-btn").addEventListener("click", () => {
    const next = isDark() ? "light" : "dark";
    store.set("cv-theme", next);
    applyTheme(next);
    route();
  });
  $(".menu-btn").addEventListener("click", () => $(".sidebar").classList.toggle("open"));
  window.addEventListener("hashchange", route);
  api("/api/projects").then((p) => { $("#nav-projects").textContent = p.length; }).catch(() => {});
  route();
}
boot();
