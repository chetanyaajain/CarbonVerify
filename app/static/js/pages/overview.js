import { api, axis, badge, chart, css, esc, fmt, icon, socRamp, VERDICT } from "../app.js";

export async function render(el) {
  const d = await api("/api/overview");
  const k = d.kpis;
  const v = k.verdicts;
  const totalV = Object.values(v).reduce((a, b) => a + b, 0) || 1;

  el.innerHTML = `
  <section class="hero">
    <svg class="hero-art" viewBox="0 0 200 200" fill="none" stroke="#fff" stroke-width="1.2">
      <path d="M20 150c30-8 50 8 80 0s50-8 80 0M20 165c30-8 50 8 80 0s50-8 80 0M20 180c30-8 50 8 80 0s50-8 80 0"/>
      <path d="M100 135V70"/><path d="M100 95c-18 0-30-12-30-30 18 0 30 12 30 30zM100 85c16 0 28-12 28-28-16 0-28 12-28 28z"/>
      <circle cx="60" cy="172" r="2"/><circle cx="140" cy="158" r="2"/><circle cx="118" cy="176" r="2"/><circle cx="40" cy="158" r="2"/>
    </svg>
    <div class="eyebrow">Big Data Technology Project</div>
    <h1>Automated Carbon Credit Verification &amp; Soil Organic Carbon Mapping</h1>
    <p>An end-to-end MRV platform: a Spark lakehouse ingests ${fmt.n(k.samples)} NIR soil spectra with ${k.covariates} geo-covariates, a
      calibrated ML ensemble predicts soil organic carbon with honest uncertainty, and an automated engine re-verifies carbon-credit
      claims against the spectra, writing every decision to a tamper-evident ledger.</p>
    <div class="chips">
      <span class="chip">${icon("spectrum")}${fmt.n(k.samples)} spectra × ${k.bands} bands</span>
      <span class="chip">${icon("zap")}Apache Spark lakehouse</span>
      <span class="chip">${icon("cpu")}PLSR + LightGBM ensemble</span>
      <span class="chip">${icon("shield")}VM0042-aligned verification</span>
      <span class="chip">${icon("lock")}SHA-256 audit chain</span>
    </div>
    <div class="hero-actions">
      <a class="btn btn-primary" href="#/map" style="background:#fff;color:#12462d;border-color:#fff">${icon("map")}Explore the SOC map</a>
      <a class="btn btn-ghost" href="#/verify">${icon("shield")}Open verification console</a>
    </div>
  </section>

  <div class="grid g5">
    ${tile("leaf", "Soil samples analysed", fmt.n(k.samples), `${k.years[0]}–${k.years[1]} · median SOC <b>${fmt.n(k.median_soc, 2)}%</b>`)}
    ${tile("target", "Model accuracy (R²)", fmt.n(k.r2_random, 2), `spatial-CV <b>${fmt.n(k.r2_spatial, 2)}</b> · RPIQ <b>${fmt.n(k.rpiq, 2)}</b>`)}
    ${tile("activity", "90% interval coverage", fmt.pct(k.coverage), `conformal, on held-out samples`)}
    ${tile("file", "Credits claimed", fmt.compact(k.claimed_tco2e), `t CO₂e across <b>${k.projects}</b> projects`, "t")}
    ${tile("shield", "Credits issuable", fmt.compact(k.issuable_tco2e), `<b>${fmt.compact(k.prevented_tco2e)}</b> t blocked by verification`, "t")}
  </div>

  <div class="grid g3 mt16">
    <div class="card">
      <div class="card-head"><div><h2>Verification outcomes</h2><p>Latest decision per registered project</p></div>
        <a class="btn btn-sm" href="#/verify">View all</a></div>
      <div class="card-body">
        ${Object.entries(VERDICT).map(([key, meta]) => `
          <div class="row between mt12">
            <div class="row">${badge(key)}<span class="small muted">${esc(meta.text.split(" - ")[0])}</span></div>
            <b class="num">${v[key] || 0}</b>
          </div>
          <div class="risk-track mt8"><div class="risk-fill" style="width:${((v[key] || 0) / totalV) * 100}%;background:var(${meta.color})"></div></div>`).join("")}
        <div class="callout mt16">${icon("info")}<div>${fmt.n(k.dq_passed)}/${fmt.n(k.dq_rules)} data-quality rules passed in the latest Spark run; ${k.lake_tables} Parquet tables in the lakehouse.</div></div>
      </div>
    </div>
    <div class="card span2">
      <div class="card-head"><div><h2>Claimed vs issuable credits</h2><p>t CO₂e per project — the gap is what automated verification withheld</p></div>
        <div class="legend"><span><i style="background:${css("--axis")}"></i>Claimed</span><span><i style="background:${css("--brand")}"></i>Issuable</span></div></div>
      <div class="card-body"><div class="chart tall"><canvas id="c-claims"></canvas></div></div>
    </div>
  </div>

  <div class="grid g3 mt16">
    <div class="card">
      <div class="card-head"><div><h2>SOC distribution</h2><p>Soil organic carbon, % by mass</p></div></div>
      <div class="card-body"><div class="chart"><canvas id="c-hist"></canvas></div></div>
    </div>
    <div class="card">
      <div class="card-head"><div><h2>SOC by depth</h2><p>Median and interquartile range per stratum</p></div></div>
      <div class="card-body"><div class="chart"><canvas id="c-depth"></canvas></div></div>
    </div>
    <div class="card">
      <div class="card-head"><div><h2>Sampling through time</h2><p>Samples per observation year</p></div></div>
      <div class="card-body"><div class="chart"><canvas id="c-year"></canvas></div></div>
    </div>
  </div>

  <div class="card mt16">
    <div class="card-head"><div><h2>How the platform works</h2><p>From raw spectra to an auditable credit decision</p></div>
      <a class="btn btn-sm" href="#/pipeline">Pipeline details ${icon("arrow")}</a></div>
    <div class="card-body">
      <div class="flow">
        ${flow("database", "Ingest", "Spark reads raw CSVs into the bronze layer", "layer-bronze")}
        ${flow("check", "Validate & curate", "12 data-quality rules, joined silver table", "layer-silver")}
        ${flow("grid", "Aggregate", "Gold tables: grids, signatures, correlations", "layer-gold")}
        ${flow("cpu", "Predict SOC", "Calibrated ensemble + uncertainty", "")}
        ${flow("shield", "Verify claims", "11 automated MRV checks", "")}
        ${flow("lock", "Record", "Hash-chained audit ledger", "")}
      </div>
    </div>
  </div>`;

  // claims chart
  const ps = d.projects;
  chart("#c-claims", {
    type: "bar",
    data: {
      labels: ps.map((p) => p.project_id.replace("CV-2024-", "#").replace(/^USR-\d+-/, "U")),
      datasets: [
        { label: "Claimed", data: ps.map((p) => p.claimed), backgroundColor: css("--axis"), borderSkipped: "start", barPercentage: 0.85, categoryPercentage: 0.7 },
        { label: "Issuable", data: ps.map((p) => p.issuable), backgroundColor: css("--brand"), borderSkipped: "start", barPercentage: 0.85, categoryPercentage: 0.7 },
      ],
    },
    options: {
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { title: (i) => ps[i[0].dataIndex].name, afterTitle: (i) => VERDICT[ps[i[0].dataIndex].verdict].label, label: (c) => ` ${c.dataset.label}: ${fmt.n(c.raw)} t CO₂e` } },
      },
      scales: { x: axis(null, { grid: { display: false } }), y: axis("t CO₂e", { ticks: { color: css("--muted"), callback: (v) => fmt.compact(v) } }) },
      onClick: (_, els) => { if (els[0]) location.hash = `#/verify/${ps[els[0].index].project_id}`; },
    },
  });

  const ramp = socRamp();
  chart("#c-hist", {
    type: "bar",
    data: { labels: d.soc_hist.map((h) => h.bin), datasets: [{ data: d.soc_hist.map((h) => h.n), backgroundColor: d.soc_hist.map((_, i) => ramp[Math.min(6, i)]), borderSkipped: "start", barPercentage: 0.94, categoryPercentage: 0.94 }] },
    options: { plugins: { legend: { display: false }, tooltip: { callbacks: { title: (i) => `SOC ${i[0].label} %`, label: (c) => ` ${fmt.n(c.raw)} samples` } } },
      scales: { x: axis("SOC %", { grid: { display: false } }), y: axis("Samples") } },
  });

  const dep = d.by_depth;
  chart("#c-depth", {
    type: "bar",
    data: {
      labels: dep.map((r) => r.depth_class.replace(" cm", "")),
      datasets: [
        { label: "Interquartile range", data: dep.map((r) => [r.q1, r.q3]), backgroundColor: css("--soc-2"), borderSkipped: false, barPercentage: 0.55, order: 2 },
        { type: "line", showLine: false, order: 1, pointHoverRadius: 8, label: "Median", data: dep.map((r) => r.median_soc), backgroundColor: css("--soc-6"), pointRadius: 6, pointStyle: "rectRot", borderColor: css("--surface"), borderWidth: 2 },
      ],
    },
    options: {
      plugins: { legend: { position: "bottom" }, tooltip: { callbacks: { label: (c) => c.dataset.type === "line" ? ` Median ${fmt.n(c.raw, 2)}%` : ` IQR ${fmt.n(c.raw[0], 2)}–${fmt.n(c.raw[1], 2)}% (n=${dep[c.dataIndex].n})` } } },
      scales: { x: axis(null, { grid: { display: false } }), y: axis("SOC %", { beginAtZero: true }) },
    },
  });

  chart("#c-year", {
    type: "bar",
    data: { labels: d.by_year.map((r) => r.year), datasets: [{ data: d.by_year.map((r) => r.n), backgroundColor: css("--s1"), borderSkipped: "start", barPercentage: 0.8 }] },
    options: { plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => ` ${c.raw} samples · mean SOC ${fmt.n(d.by_year[c.dataIndex].mean_soc, 2)}%` } } },
      scales: { x: axis(null, { grid: { display: false }, ticks: { color: css("--muted"), maxRotation: 0, autoSkip: true, maxTicksLimit: 6 } }), y: axis("Samples") } },
  });
}

function tile(ic, label, value, sub, unit = "") {
  return `<div class="card stat"><div class="label">${icon(ic)}${label}</div>
    <div class="value num">${value}${unit ? `<small>${unit}</small>` : ""}</div><div class="sub">${sub}</div></div>`;
}

function flow(ic, title, sub, cls) {
  const arrow = `<div class="flow-arrow">${icon("arrow")}</div>`;
  return `<div class="flow-node ${cls}"><div class="fn-ico">${icon(ic)}</div><div class="fn-title">${title}</div><div class="fn-sub">${sub}</div></div>${ic === "lock" ? "" : arrow}`;
}
