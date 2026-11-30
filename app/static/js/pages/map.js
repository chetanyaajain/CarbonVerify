import { $, $$, api, axis, badge, basemap, chart, css, esc, fmt, icon, isDark, SOC_BREAKS, socColor, socRamp } from "../app.js";

const DEPTHS = ["Topsoil 0-30 cm", "Subsoil 30-100 cm", "Deep >100 cm", "all"];
const UNC_BREAKS = [0.5, 1, 1.5, 2.5, 4, 6];

export async function render(el) {
  el.innerHTML = `
  <div class="map-wrap">
    <div id="map"></div>
    <div class="map-panel">
      <h3>Soil organic carbon map</h3>
      <p class="small muted">1,202 georeferenced samples across the USA with an inverse-distance surface (cells within 130 km of a sample).</p>
      <div class="section">
        <div class="sec-title">Variable</div>
        <div class="seg" id="metric">
          <button data-v="observed" class="on">Lab SOC</button><button data-v="predicted">Predicted</button><button data-v="uncertainty">Uncertainty</button>
        </div>
      </div>
      <div class="section">
        <div class="sec-title">Depth stratum</div>
        <select class="input" id="depth">${DEPTHS.map((d) => `<option value="${d}">${d === "all" ? "All depths" : d}</option>`).join("")}</select>
      </div>
      <div class="section">
        <div class="sec-title">Layers</div>
        <div class="toggle" data-layer="surface"><span>Interpolated surface</span><span class="switch on"></span></div>
        <div class="toggle" data-layer="points"><span>Sample points</span><span class="switch on"></span></div>
        <div class="toggle" data-layer="projects"><span>Carbon projects</span><span class="switch on"></span></div>
      </div>
      <div class="section">
        <div class="sec-title" id="legend-title">SOC, % by mass</div>
        <div class="legend-ramp" id="legend-ramp"></div>
        <div class="legend-ticks" id="legend-ticks"></div>
        <div class="row mt12 small ink2" style="gap:14px">
          <span class="row" style="gap:6px"><svg width="12" height="12"><circle cx="6" cy="6" r="5" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>Sample</span>
          <span class="row" style="gap:6px"><svg width="12" height="12"><circle cx="6" cy="6" r="5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-dasharray="2 2"/></svg>Project boundary</span>
        </div>
      </div>
      <div class="section small muted" id="map-stats"></div>
    </div>
    <aside class="drawer" id="drawer"></aside>
  </div>`;

  const map = L.map("map", { zoomControl: false, preferCanvas: true, worldCopyJump: true }).fitBounds([[25, -124], [49, -67]], { paddingTopLeft: [innerWidth > 960 ? 330 : 0, 0] });
  L.control.zoom({ position: "bottomright" }).addTo(map);
  basemap().addTo(map);
  const renderer = L.canvas({ padding: 0.3 });
  const layers = { surface: L.layerGroup().addTo(map), points: L.layerGroup().addTo(map), projects: L.layerGroup().addTo(map) };

  const [samples, projects] = await Promise.all([api("/api/samples"), api("/api/projects")]);
  const cols = samples.columns;
  const rows = samples.rows.map((r) => Object.fromEntries(cols.map((c, i) => [c, r[i]])));
  const state = { metric: "observed", depth: DEPTHS[0] };

  const value = (r) => (state.metric === "observed" ? r.soc_pct : state.metric === "predicted" ? r.oof_soc : r.oof_hi - r.oof_lo);
  const color = (v) => {
    if (state.metric !== "uncertainty") return socColor(v);
    let i = 0;
    while (i < UNC_BREAKS.length && v >= UNC_BREAKS[i]) i++;
    return uncRamp()[i];
  };

  function legend() {
    const unc = state.metric === "uncertainty";
    const ramp = unc ? uncRamp() : socRamp();
    const br = unc ? UNC_BREAKS : SOC_BREAKS;
    $("#legend-title").textContent = unc ? "90% interval width, SOC percentage points" : "SOC, % by mass";
    $("#legend-ramp").style.background = `linear-gradient(90deg, ${ramp.map((c, i) => `${c} ${(i / 7) * 100}% ${((i + 1) / 7) * 100}%`).join(",")})`;
    $("#legend-ticks").innerHTML = ["0", ...br.map(String), ""].map((t) => `<span>${t}</span>`).join("");
  }

  async function drawSurface() {
    layers.surface.clearLayers();
    const s = await api(`/api/map/surface?depth=${encodeURIComponent(state.depth)}&metric=${state.metric}`);
    const h = s.res / 2;
    s.cells.forEach(([la, lo, v]) => {
      L.rectangle([[la - h, lo - h], [la + h, lo + h]], { renderer, stroke: false, fillColor: color(v), fillOpacity: 0.62, interactive: false }).addTo(layers.surface);
    });
  }

  function drawPoints() {
    layers.points.clearLayers();
    const sel = rows.filter((r) => state.depth === "all" || r.depth_class === state.depth);
    sel.forEach((r) => {
      const m = L.circleMarker([r.lat, r.lon], {
        renderer, radius: 5, weight: 1.2, color: isDark() ? "rgba(255,255,255,.75)" : "rgba(20,20,20,.55)",
        fillColor: color(value(r)), fillOpacity: 0.95,
      });
      m.bindTooltip(`<b>${esc(r.sample_id)}</b><br>Lab SOC ${fmt.n(r.soc_pct, 2)}% · predicted ${fmt.n(r.oof_soc, 2)}%`, { direction: "top", offset: [0, -4] });
      m.on("click", () => openSample(r.sample_id));
      m.addTo(layers.points);
    });
    const vals = sel.map((r) => r.soc_pct).sort((a, b) => a - b);
    $("#map-stats").innerHTML = `<b class="ink2">${fmt.n(sel.length)}</b> samples shown · median lab SOC <b class="ink2">${fmt.n(vals[Math.floor(vals.length / 2)], 2)}%</b>`;
  }

  function drawProjects() {
    layers.projects.clearLayers();
    projects.forEach((p) => {
      const v = p.latest?.verdict;
      const c = css(v === "VERIFIED" ? "--good" : v === "ADJUSTED" ? "--warn" : v === "FLAGGED" ? "--serious" : "--crit");
      L.circle(p.center, { radius: p.radius_km * 1000, color: c, weight: 1.5, dashArray: "5 5", fill: true, fillOpacity: 0.04 }).addTo(layers.projects)
        .bindPopup(`<b>${esc(p.name)}</b><br><span class="small">${esc(p.practice)} · ${fmt.n(p.area_ha)} ha</span><div style="margin:8px 0">${v ? badge(v) : ""}</div><a href="#/verify/${p.project_id}">Open verification report →</a>`);
      L.marker(p.center, { icon: L.divIcon({ className: "", html: `<div style="width:14px;height:14px;border-radius:4px;background:${c};border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.4);transform:rotate(45deg)"></div>`, iconSize: [14, 14] }) })
        .addTo(layers.projects).on("click", () => { location.hash = `#/verify/${p.project_id}`; });
    });
  }

  async function openSample(id) {
    const dr = $("#drawer");
    dr.classList.add("open");
    dr.innerHTML = `<div class="loading" style="min-height:200px"><div class="spinner"></div></div>`;
    const s = await api(`/api/samples/${encodeURIComponent(id)}`);
    const p = s.prediction;
    dr.innerHTML = `
      <div class="row between"><div><div class="eyebrow">Soil sample</div><h2>${esc(s.sample_id)}</h2></div>
        <button class="btn btn-icon btn-ghost" id="dr-close" aria-label="Close">${icon("close")}</button></div>
      <div class="row wrap mt8"><span class="chip">${icon("pin")}${fmt.n(s.lat, 3)}, ${fmt.n(s.lon, 3)}</span><span class="chip">${icon("layers")}${s.depth_upper}–${s.depth_lower} cm</span><span class="chip">${icon("clock")}${s.year}</span></div>
      ${s.holdout ? `<div class="callout mt12">${icon("info")}<div>Held out of model training — used as a baseline plot in a simulated carbon project.</div></div>` : ""}
      <div class="grid g2 mt16">
        <div class="card stat" style="padding:12px 14px"><div class="label">Lab-measured SOC</div><div class="value num" style="font-size:22px">${fmt.n(s.soc_pct, 2)}<small>%</small></div></div>
        <div class="card stat" style="padding:12px 14px"><div class="label">Cross-validated prediction</div><div class="value num" style="font-size:22px">${fmt.n(s.oof.soc, 2)}<small>%</small></div><div class="sub">90% PI ${fmt.n(s.oof.lo, 2)}–${fmt.n(s.oof.hi, 2)}</div></div>
      </div>
      ${piGauge(s.oof.lo, s.oof.soc, s.oof.hi, s.soc_pct)}
      <h3 class="mt16">NIR absorbance spectrum</h3>
      <div class="chart short mt8"><canvas id="dr-spec"></canvas></div>
      <h3 class="mt16">Environmental context</h3>
      <p class="tiny muted">Percentile within the 1,202-sample library</p>
      <div class="mt8">${s.covariates.map((c) => `
        <div class="row between small mt8"><span class="ink2">${esc(c.name)}</span><b class="num">${fmt.n(c.percentile)}<span class="muted">th</span></b></div>
        <div class="risk-track mt8" style="height:4px"><div class="risk-fill" style="width:${c.percentile}%;background:var(--s1)"></div></div>`).join("")}</div>
      <div class="divider"></div>
      <div class="row"><a class="btn btn-sm" href="#/lab?${encodeURIComponent(s.sample_id)}">${icon("flask")}Open in Spectral Lab</a>
        <span class="tiny muted">Ensemble now: ${fmt.n(p.soc_pct, 2)}% ${p.in_domain ? "· in domain" : "· out of domain"}</span></div>`;
    $("#dr-close").onclick = () => dr.classList.remove("open");
    chart("#dr-spec", {
      type: "line",
      data: { labels: s.wavelengths, datasets: [{ data: s.spectrum, borderColor: css("--soc-4"), pointRadius: 0, borderWidth: 2, tension: 0 }] },
      options: { plugins: { legend: { display: false }, tooltip: { mode: "index", intersect: false, callbacks: { title: (i) => `${i[0].label} nm`, label: (c) => ` Absorbance ${fmt.n(c.raw, 4)}` } } },
        interaction: { mode: "index", intersect: false },
        scales: { x: axis("Wavelength (nm)", { type: "linear", min: 1350, max: 2550, ticks: { color: css("--muted"), stepSize: 300 } }), y: axis(null) } },
    });
  }

  async function refresh() { legend(); drawPoints(); await drawSurface(); }

  $$("#metric button").forEach((b) => b.addEventListener("click", () => {
    $$("#metric button").forEach((x) => x.classList.toggle("on", x === b));
    state.metric = b.dataset.v;
    refresh();
  }));
  $("#depth").addEventListener("change", (e) => { state.depth = e.target.value; refresh(); });
  $$(".toggle").forEach((t) => t.addEventListener("click", () => {
    const sw = t.querySelector(".switch");
    sw.classList.toggle("on");
    const lyr = layers[t.dataset.layer];
    sw.classList.contains("on") ? lyr.addTo(map) : map.removeLayer(lyr);
  }));

  drawProjects();
  await refresh();
  setTimeout(() => map.invalidateSize(), 50);
  return () => map.remove();
}

function uncRamp() {
  const a = css("--unc-0"), b = css("--unc-6");
  const pa = [1, 3, 5].map((i) => parseInt(a.slice(i, i + 2), 16)), pb = [1, 3, 5].map((i) => parseInt(b.slice(i, i + 2), 16));
  return [0, 1, 2, 3, 4, 5, 6].map((k) => `rgb(${pa.map((v, j) => Math.round(v + ((pb[j] - v) * k) / 6)).join(",")})`);
}

export function piGauge(lo, mid, hi, obs) {
  const max = Math.max(hi, obs ?? 0) * 1.15 || 1;
  const x = (v) => `${(v / max) * 100}%`;
  return `<div class="pi" title="90% prediction interval">
      <div class="pi-axis"></div>
      <div class="pi-band" style="left:${x(lo)};width:calc(${x(hi)} - ${x(lo)})"></div>
      <div class="pi-pt" style="left:${x(mid)}"></div>
      ${obs != null ? `<div class="pi-obs" style="left:${x(obs)}"></div>` : ""}
    </div>
    <div class="pi-ticks"><span>0%</span><span class="row" style="gap:12px"><span class="row" style="gap:5px"><i style="width:10px;height:10px;border-radius:2px;background:var(--s1);display:inline-block"></i>Prediction + 90% PI</span>${obs != null ? `<span class="row" style="gap:5px"><i style="width:9px;height:9px;transform:rotate(45deg);background:var(--s2);display:inline-block"></i>Lab value</span>` : ""}</span><span>${fmt.n(max, 1)}%</span></div>`;
}
