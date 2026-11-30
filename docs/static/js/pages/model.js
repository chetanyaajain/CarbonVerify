import { $, $$, alpha, api, axis, chart, css, esc, fmt, icon } from "../app.js";

export async function render(el) {
  const m = await api("/api/model");
  const lb = m.leaderboard;
  const prod = (s) => lb.find((r) => r.production && r.scheme === s);
  const pr = prod("random"), ps = prod("spatial");

  el.innerHTML = `
  <div class="page-head">
    <div><div class="eyebrow">Component 1 · Machine learning</div><h1>Model Lab</h1>
      <p>Six model families benchmarked under random and spatial-block cross-validation on ${fmt.n(m.n_samples)} samples. The production model
      blends PLSR and LightGBM (w = ${fmt.n(m.ensemble_weight_lgbm, 2)}) and is refit on ${fmt.n(m.n_final_fit)} samples — ${fmt.n(m.n_holdout_mrv)} are held out for the verification scenarios.</p></div>
  </div>

  <div class="grid g4">
    ${tile("target", "R² (random 5-fold)", fmt.n(pr.r2, 3), `spatial-block CV <b>${fmt.n(ps.r2, 3)}</b>`)}
    ${tile("activity", "RMSE", fmt.n(pr.rmse_pct, 2), `SOC percentage points · log-RMSE <b>${fmt.n(pr.rmse, 3)}</b>`, "pp")}
    ${tile("scale", "RPIQ", fmt.n(pr.rpiq, 2), `Lin's CCC <b>${fmt.n(pr.ccc, 3)}</b> · bias <b>${fmt.n(pr.bias, 3)}</b>`)}
    ${tile("shield", "90% PI coverage", fmt.pct(m.conformal.coverage_holdout), `under spatial shift <b>${fmt.pct(m.conformal.coverage_spatial)}</b>`)}
  </div>

  <div class="card mt16">
    <div class="card-head"><div><h2>Model leaderboard</h2><p>Out-of-fold metrics on log1p(SOC). Spatial CV holds out whole geographic clusters (${m.spatial_groups} K-means groups).</p></div>
      <div class="seg" id="scheme"><button class="on" data-s="random">Random CV</button><button data-s="spatial">Spatial CV</button></div></div>
    <div class="card-body"><div class="table-wrap" id="lb"></div></div>
  </div>

  <div class="grid g2 mt16">
    <div class="card">
      <div class="card-head"><div><h2>R² by validation scheme</h2><p>The drop from random to spatial CV measures how well each model transfers to new regions</p></div>
        <div class="legend"><span><i style="background:${css("--s1")}"></i>Random CV</span><span><i style="background:${css("--s2")}"></i>Spatial CV</span></div></div>
      <div class="card-body"><div class="chart tall"><canvas id="c-r2"></canvas></div></div>
    </div>
    <div class="card">
      <div class="card-head"><div><h2>Observed vs predicted</h2><p>Cross-validated ensemble predictions, log axes, by depth stratum</p></div></div>
      <div class="card-body"><div class="chart tall"><canvas id="c-sc"></canvas></div></div>
    </div>
  </div>

  <div class="grid g3 mt16">
    <div class="card">
      <div class="card-head"><div><h2>Learning curve</h2><p>Test R² vs training-set size — more data still helps</p></div></div>
      <div class="card-body"><div class="chart"><canvas id="c-lc"></canvas></div></div>
    </div>
    <div class="card">
      <div class="card-head"><div><h2>Top LightGBM features</h2><p>Share of total gain — derivative bands at given wavelength</p></div></div>
      <div class="card-body"><div class="chart"><canvas id="c-imp"></canvas></div></div>
    </div>
    <div class="card">
      <div class="card-head"><div><h2>Spectral space (PCA)</h2><p>First two PCs of SNV spectra; ${fmt.n(m.ad.in_domain_pct, 1)}% in domain</p></div></div>
      <div class="card-body"><div class="chart"><canvas id="c-pca"></canvas></div></div>
    </div>
  </div>

  <div class="grid g2 mt16">
    <div class="card">
      <div class="card-head"><div><h2>Distributed training on Spark MLlib</h2><p>${esc(m.spark_mllib?.engine || "Run the pipeline with Spark enabled")} · ${esc(m.spark_mllib?.split || "")}</p></div></div>
      <div class="card-body">
        ${m.spark_mllib ? `<table class="t"><thead><tr><th>Pipeline</th><th class="r">R²</th><th class="r">RMSE</th><th class="r">Time</th></tr></thead><tbody>
          ${m.spark_mllib.results.map((r) => `<tr><td><b>${esc(r.model)}</b><div class="tiny muted">${esc(r.notes)}</div></td><td class="r">${fmt.n(r.r2, 3)}</td><td class="r">${fmt.n(r.rmse, 3)}</td><td class="r">${fmt.n(r.seconds, 0)} s</td></tr>`).join("")}
          </tbody></table>
          <div class="callout mt12">${icon("info")}<div>VectorAssembler (601 bands) → StandardScaler → PCA(30) → regressor, tuned with a parallel CrossValidator. It trails the single-node ensemble at this data size but scales horizontally when the spectral library grows to millions of scans.</div></div>` : `<div class="empty">No Spark MLlib results yet.</div>`}
      </div>
    </div>
    <div class="card">
      <div class="card-head"><div><h2>Uncertainty calibration</h2><p>Mondrian split-conformal intervals in log space, one per prediction tercile</p></div></div>
      <div class="card-body">
        <table class="t"><thead><tr><th>Prediction range (log1p SOC)</th><th class="r">Half-width</th><th class="r">≈ relative ±</th></tr></thead><tbody>
        ${m.conformal.half_widths_log.map((h, i) => {
          const lo = m.conformal.bin_edges_log[i], hi = m.conformal.bin_edges_log[i + 1];
          return `<tr><td>${lo == null ? "−∞" : fmt.n(lo, 2)} … ${hi == null ? "+∞" : fmt.n(hi, 2)}</td><td class="r">${fmt.n(h, 3)}</td><td class="r">${fmt.n((Math.exp(h) - 1) * 100, 0)}%</td></tr>`;
        }).join("")}</tbody></table>
        <div class="callout mt12 warn">${icon("alert")}<div>Coverage holds at ${fmt.pct(m.conformal.coverage_holdout)} on exchangeable data but falls to ${fmt.pct(m.conformal.coverage_spatial)} on unseen regions — which is why the verification engine also applies an applicability-domain gate before crediting.</div></div>
      </div>
    </div>
  </div>`;

  const SHORT = { "PLSR (SNV spectra)": "PLSR", "LightGBM (geo-covariates only)": "LightGBM · geo only", "Random Forest (PCA spectra + depth)": "Random Forest · PCA",
    "LightGBM (spectra + depth)": "LightGBM · spectra", "LightGBM (spectra + depth + location/year)": "LightGBM · + location",
    "LightGBM fusion (spectra + 214 covariates)": "LightGBM · fusion", "CarbonVerify Ensemble (PLSR + LightGBM)": "Ensemble ★" };
  const short = (n) => SHORT[n] || n;
  const drawTable = (scheme) => {
    const rows = lb.filter((r) => r.scheme === scheme).sort((a, b) => b.r2 - a.r2);
    $("#lb").innerHTML = `<table class="t"><thead><tr><th>#</th><th>Model</th><th class="r">R²</th><th class="r">RMSE (log)</th><th class="r">RMSE (pp)</th><th class="r">RPIQ</th><th class="r">CCC</th><th class="r">Bias</th></tr></thead><tbody>
      ${rows.map((r, i) => `<tr class="${r.production ? "hl" : ""}"><td class="muted">${i + 1}</td><td><b>${esc(r.model)}</b>${r.production ? ' <span class="badge b-pass" style="margin-left:6px">Production</span>' : ""}<div class="tiny muted">${esc(r.description)}</div></td>
      <td class="r"><b>${fmt.n(r.r2, 3)}</b></td><td class="r">${fmt.n(r.rmse, 3)}</td><td class="r">${fmt.n(r.rmse_pct, 2)}</td><td class="r">${fmt.n(r.rpiq, 2)}</td><td class="r">${fmt.n(r.ccc, 3)}</td><td class="r">${fmt.n(r.bias, 3)}</td></tr>`).join("")}</tbody></table>`;
  };
  drawTable("random");
  $$("#scheme button").forEach((b) => b.addEventListener("click", () => {
    $$("#scheme button").forEach((x) => x.classList.toggle("on", x === b));
    drawTable(b.dataset.s);
  }));

  const names = [...new Set(lb.map((r) => r.model))];
  const get = (n, s) => lb.find((r) => r.model === n && r.scheme === s)?.r2;
  chart("#c-r2", {
    type: "bar",
    data: { labels: names.map(short), datasets: [
      { label: "Random CV", data: names.map((n) => get(n, "random")), backgroundColor: css("--s1"), borderSkipped: "start", barPercentage: 0.85, categoryPercentage: 0.7 },
      { label: "Spatial CV", data: names.map((n) => get(n, "spatial")), backgroundColor: css("--s2"), borderSkipped: "start", barPercentage: 0.85, categoryPercentage: 0.7 },
    ] },
    options: { indexAxis: "y", plugins: { legend: { display: false }, tooltip: { callbacks: { title: (i) => names[i[0].dataIndex], label: (c) => ` ${c.dataset.label}: R² ${fmt.n(c.raw, 3)}` } } },
      scales: { x: axis("R²", { min: 0, max: 1 }), y: axis(null, { grid: { display: false }, ticks: { color: css("--ink-2"), font: { size: 11 } } }) } },
  });

  const groups = ["Topsoil 0-30 cm", "Subsoil 30-100 cm", "Deep >100 cm"];
  const cols = [css("--s1"), css("--s2"), css("--s3")];
  const lim = [0.03, 45];
  chart("#c-sc", {
    type: "scatter",
    data: { datasets: [
      ...groups.map((g, i) => ({ label: g, data: m.scatter.filter((r) => r[5] === g).map((r) => ({ x: Math.max(r[3], 0.03), y: Math.max(r[4], 0.03), id: r[0] })),
        backgroundColor: alpha(cols[i], 0.55), borderColor: css("--surface"), borderWidth: 0.6, pointRadius: 3.2, pointHoverRadius: 6 })),
      { type: "line", label: "1:1", data: [{ x: lim[0], y: lim[0] }, { x: lim[1], y: lim[1] }], borderColor: css("--muted"), borderDash: [5, 4], borderWidth: 1.2, pointRadius: 0 },
    ] },
    options: { plugins: { legend: { position: "bottom", labels: { filter: (l) => l.text !== "1:1" } },
      tooltip: { callbacks: { label: (c) => c.raw.id ? ` ${c.raw.id}: lab ${fmt.n(c.raw.x, 2)}% → predicted ${fmt.n(c.raw.y, 2)}%` : "" } } },
      scales: { x: axis("Lab SOC (%)", { type: "logarithmic", min: lim[0], max: lim[1], ticks: { color: css("--muted"), callback: (v) => [0.1, 0.3, 1, 3, 10, 30].includes(v) ? v : "" } }),
        y: axis("Predicted SOC (%)", { type: "logarithmic", min: lim[0], max: lim[1], ticks: { color: css("--muted"), callback: (v) => [0.1, 0.3, 1, 3, 10, 30].includes(v) ? v : "" } }) } },
  });

  chart("#c-lc", {
    type: "line",
    data: { labels: m.learning_curve.map((r) => r.n_train), datasets: [{ label: "Test R²", data: m.learning_curve.map((r) => r.r2), borderColor: css("--s1"), backgroundColor: css("--s1"), pointRadius: 4, pointBorderColor: css("--surface"), pointBorderWidth: 2, tension: 0.25 }] },
    options: { plugins: { legend: { display: false }, tooltip: { callbacks: { title: (i) => `${i[0].label} training samples`, label: (c) => ` R² ${fmt.n(c.raw, 3)} · RMSE ${fmt.n(m.learning_curve[c.dataIndex].rmse, 3)}` } } },
      scales: { x: axis("Training samples"), y: axis("R²", { suggestedMin: 0.4, suggestedMax: 0.85 }) } },
  });

  const imp = m.lgbm_importance.slice(0, 12);
  chart("#c-imp", {
    type: "bar",
    data: { labels: imp.map((f) => f.feature.replace("d1_", "").replace("nm", " nm").replace("depth_mid", "depth (mid)").replace("depth_thickness", "layer thickness")),
      datasets: [{ data: imp.map((f) => f.share * 100), backgroundColor: imp.map((f) => (f.feature.startsWith("depth") ? css("--s2") : css("--soc-4"))), borderSkipped: "start", barPercentage: 0.8 }] },
    options: { indexAxis: "y", plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => ` ${fmt.n(c.raw, 1)}% of total gain` } } },
      scales: { x: axis("% of gain"), y: axis(null, { grid: { display: false }, ticks: { color: css("--ink-2"), font: { size: 11 } } }) } },
  });

  chart("#c-pca", {
    type: "scatter",
    data: { datasets: [
      { label: "In domain", data: m.pca.filter((r) => r[3]).map((r) => ({ x: r[0], y: r[1], s: r[2] })), backgroundColor: alpha(css("--s1"), 0.45), pointRadius: 2.6 },
      { label: "Outside domain", data: m.pca.filter((r) => !r[3]).map((r) => ({ x: r[0], y: r[1], s: r[2] })), backgroundColor: css("--crit"), pointRadius: 4, pointStyle: "triangle" },
    ] },
    options: { plugins: { legend: { position: "bottom" }, tooltip: { callbacks: { label: (c) => ` PC1 ${fmt.n(c.raw.x, 2)}, PC2 ${fmt.n(c.raw.y, 2)} · SOC ${fmt.n(c.raw.s, 2)}%` } } },
      scales: { x: axis(`PC1 (${fmt.n(m.ad.explained_variance[0] * 100, 0)}%)`), y: axis(`PC2 (${fmt.n(m.ad.explained_variance[1] * 100, 0)}%)`) } },
  });
}

function tile(ic, label, value, sub, unit = "") {
  return `<div class="card stat"><div class="label">${icon(ic)}${label}</div><div class="value num">${value}${unit ? `<small>${unit}</small>` : ""}</div><div class="sub">${sub}</div></div>`;
}
