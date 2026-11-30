import { $, $$, alpha, api, axis, chart, css, download, dropzone, esc, fmt, icon, toCSV, toast } from "../app.js";
import { piGauge } from "./map.js";

export async function render(el) {
  el.innerHTML = `
  <div class="page-head">
    <div><div class="eyebrow">Component 1 · Prediction</div><h1>Spectral Lab</h1>
      <p>Predict soil organic carbon from a near-infrared spectrum. Every prediction comes with a conformal 90% interval and an
      applicability-domain check that refuses to trust spectra unlike anything in the calibration library.</p></div>
    <div class="row"><a class="btn" href="/api/templates/prediction.csv">${icon("download")}Sample CSV</a></div>
  </div>

  <div class="grid" style="grid-template-columns:320px minmax(0,1fr);align-items:start" id="lab-grid">
    <div class="stack">
      <div class="card card-pad">
        <h3>Pick a library sample</h3>
        <div class="search mt12">${icon("search")}<input class="input" id="q" placeholder="Search sample ID, e.g. S11580" autocomplete="off"></div>
        <div class="scroll-y mt8" style="max-height:300px" id="list"></div>
        <button class="btn btn-sm mt12" id="rand" style="width:100%">${icon("sparkle")}Random sample</button>
      </div>
      <div class="card card-pad">
        <h3>Batch prediction</h3>
        <p class="small muted mt8">Upload a CSV with one spectrum per row (columns 1350…2550 nm). Other grids are resampled automatically. Optional columns: sample_id, depth_upper, depth_lower, lab_soc_pct.</p>
        <div class="dropzone mt12" id="dz">${icon("upload")}<div class="dz-title">Drop CSV here or click</div><div class="tiny muted">up to 20,000 spectra</div></div>
      </div>
    </div>

    <div class="stack" id="result">
      <div class="card card-pad empty">${icon("spectrum")}<p class="mt8">Select a sample or upload spectra to begin.</p></div>
    </div>
  </div>

  <div class="grid g2 mt16">
    <div class="card">
      <div class="card-head"><div><h2>Spectral signatures by SOC class</h2><p>Mean absorbance of each class, computed in Spark (gold layer)</p></div></div>
      <div class="card-body"><div class="chart tall"><canvas id="c-sig"></canvas></div></div>
    </div>
    <div class="card">
      <div class="card-head"><div><h2>Which wavelengths carry the carbon signal?</h2><p>PLSR variable importance (VIP &gt; 1 = influential) with known absorption features</p></div></div>
      <div class="card-body"><div class="chart tall"><canvas id="c-vip"></canvas></div></div>
    </div>
  </div>`;

  if (innerWidth < 960) $("#lab-grid").style.gridTemplateColumns = "minmax(0,1fr)";
  const [samples, spec] = await Promise.all([api("/api/samples"), api("/api/spectral")]);
  const ids = samples.rows.map((r) => ({ id: r[0], soc: r[7], depth: r[6] }));

  const list = $("#list");
  const drawList = (q = "") => {
    const m = ids.filter((s) => s.id.toLowerCase().includes(q.toLowerCase())).slice(0, 80);
    list.innerHTML = m.map((s) => `<div class="row between click-row" data-id="${s.id}" style="padding:8px 6px;border-bottom:1px solid var(--border);cursor:pointer">
        <span class="mono">${s.id}</span><span class="small muted">${fmt.n(s.soc, 2)}% · ${s.depth.split(" ")[0]}</span></div>`).join("") || `<div class="small muted mt8">No match</div>`;
    $$("[data-id]", list).forEach((r) => r.addEventListener("click", () => showSample(r.dataset.id)));
  };
  drawList();
  $("#q").addEventListener("input", (e) => drawList(e.target.value));
  $("#rand").addEventListener("click", () => showSample(ids[Math.floor(Math.random() * ids.length)].id));
  dropzone($("#dz"), batch);

  // ---- signature + VIP charts
  const sigColors = [css("--soc-1"), css("--soc-3"), css("--soc-5"), css("--soc-6")];
  chart("#c-sig", {
    type: "line",
    data: { labels: spec.wavelengths, datasets: spec.signatures.map((s, i) => ({ label: `${s.class} (n=${s.n})`, data: s.mean, borderColor: sigColors[i], pointRadius: 0, tension: 0 })) },
    options: { interaction: { mode: "index", intersect: false },
      plugins: { legend: { position: "bottom" }, tooltip: { callbacks: { title: (i) => `${i[0].label} nm`, label: (c) => ` ${c.dataset.label.split(" (")[0]}: ${fmt.n(c.raw, 4)}` } } },
      scales: { x: axis("Wavelength (nm)", { type: "linear", min: 1350, max: 2550, ticks: { color: css("--muted"), stepSize: 200 } }), y: axis("Absorbance") } },
  });
  const feats = spec.absorption_features;
  chart("#c-vip", {
    type: "line",
    data: { labels: spec.wavelengths, datasets: [
      { label: "VIP score", data: spec.vip, borderColor: css("--s1"), backgroundColor: alpha(css("--s1"), 0.12), fill: true, pointRadius: 0, tension: 0 },
      { label: "VIP = 1", data: spec.wavelengths.map(() => 1), borderColor: css("--muted"), borderDash: [4, 4], borderWidth: 1, pointRadius: 0 },
    ] },
    options: { interaction: { mode: "index", intersect: false },
      plugins: { legend: { position: "bottom" }, tooltip: { filter: (c) => c.datasetIndex === 0, callbacks: { title: (i) => `${i[0].label} nm`, label: (c) => ` VIP ${fmt.n(c.raw, 2)} · r(SOC) ${fmt.n(spec.band_r[c.dataIndex], 2)}`,
        afterLabel: (c) => { const f = feats.find((f) => Math.abs(f.nm - spec.wavelengths[c.dataIndex]) <= 12); return f ? ` ${f.label}` : ""; } } } },
      scales: { x: axis("Wavelength (nm)", { type: "linear", min: 1350, max: 2550, ticks: { color: css("--muted"), stepSize: 200 } }), y: axis("VIP", { beginAtZero: true }) } },
    plugins: [featureLines(feats)],
  });

  const pre = decodeURIComponent(location.hash.split("?")[1] || "");
  if (pre) showSample(pre); else showSample(ids[0].id);

  async function showSample(id) {
    $$("[data-id]", list).forEach((r) => (r.style.background = r.dataset.id === id ? "var(--brand-soft)" : ""));
    const res = $("#result");
    res.innerHTML = `<div class="card">${'<div class="loading" style="min-height:300px"><div class="spinner"></div></div>'}</div>`;
    const s = await api(`/api/samples/${encodeURIComponent(id)}`);
    const p = s.prediction;
    const ad = Math.max(p.t2_ratio, p.q_ratio);
    res.innerHTML = `
      <div class="card">
        <div class="card-head"><div><div class="eyebrow">${esc(s.depth_class)} · ${s.year}</div><h2 class="mono">${esc(s.sample_id)}</h2></div>
          <div class="seg" id="spec-mode"><button class="on" data-m="raw">Absorbance</button><button data-m="snv">SNV-normalised</button></div></div>
        <div class="card-body"><div class="chart"><canvas id="c-spec"></canvas></div></div>
      </div>
      <div class="grid g3">
        <div class="card card-pad">
          <div class="label small ink2">Predicted SOC (ensemble)</div>
          <div class="value num" style="font-size:30px;font-weight:750;margin-top:4px">${fmt.n(p.soc_pct, 2)}<small style="font-size:15px;color:var(--ink-2)"> %</small></div>
          <div class="small muted">90% PI ${fmt.n(p.soc_lo, 2)} – ${fmt.n(p.soc_hi, 2)} %</div>
          ${piGauge(p.soc_lo, p.soc_pct, p.soc_hi, s.soc_pct)}
          ${s.holdout ? "" : `<div class="tiny muted mt8">This sample is in the training set — see the cross-validated value for an honest estimate.</div>`}
        </div>
        <div class="card card-pad">
          <div class="label small ink2">Model components</div>
          <dl class="kv mt12">
            <dt>PLSR (linear)</dt><dd>${fmt.n(p.soc_pls, 2)}%</dd>
            <dt>LightGBM (non-linear)</dt><dd>${fmt.n(p.soc_gbm, 2)}%</dd>
            <dt>Cross-validated</dt><dd>${fmt.n(s.oof.soc, 2)}%</dd>
            <dt>Lab measurement</dt><dd style="color:var(--s2)">${fmt.n(s.soc_pct, 2)}%</dd>
            <dt>Abs. error (CV)</dt><dd>${fmt.n(Math.abs(s.oof.soc - s.soc_pct), 2)} pp</dd>
          </dl>
        </div>
        <div class="card card-pad">
          <div class="label small ink2">Applicability domain</div>
          <div class="mt8">${p.in_domain ? `<span class="badge b-pass">${icon("check")}Within calibration domain</span>` : `<span class="badge b-fail">${icon("alert")}Outside domain — do not credit</span>`}</div>
          <dl class="kv mt12">
            <dt>Hotelling T² / limit</dt><dd>${fmt.n(p.t2_ratio, 2)}</dd>
            <dt>Q residual / limit</dt><dd>${fmt.n(p.q_ratio, 2)}</dd>
          </dl>
          <div class="risk-track mt12"><div class="risk-fill" style="width:${Math.min(100, (ad / 1.5) * 100)}%;background:${ad > 1.5 ? "var(--crit)" : ad > 1 ? "var(--warn)" : "var(--good)"}"></div></div>
          <div class="tiny muted mt8">Rejection threshold at 1.5× the 99th-percentile limits.</div>
        </div>
      </div>`;
    const ds = (m) => [{ data: m === "raw" ? s.spectrum : s.snv, borderColor: css("--soc-4"), backgroundColor: alpha(css("--soc-3"), 0.1), fill: m === "raw", pointRadius: 0, tension: 0 }];
    const c = chart("#c-spec", {
      type: "line",
      data: { labels: s.wavelengths, datasets: ds("raw") },
      options: { interaction: { mode: "index", intersect: false },
        plugins: { legend: { display: false }, tooltip: { callbacks: { title: (i) => `${i[0].label} nm`, label: (x) => ` ${fmt.n(x.raw, 4)}` } } },
        scales: { x: axis("Wavelength (nm)", { type: "linear", min: 1350, max: 2550, ticks: { color: css("--muted"), stepSize: 100 } }), y: axis(null) } },
      plugins: [featureLines(feats)],
    });
    $$("#spec-mode button").forEach((b) => b.addEventListener("click", () => {
      $$("#spec-mode button").forEach((x) => x.classList.toggle("on", x === b));
      c.data.datasets = ds(b.dataset.m);
      c.update();
    }));
  }

  async function batch(file) {
    const res = $("#result");
    res.innerHTML = `<div class="card">${'<div class="loading" style="min-height:300px"><div class="spinner"></div><div>Scoring spectra…</div></div>'}</div>`;
    const fd = new FormData();
    fd.append("file", file);
    let r;
    try { r = await api("/api/predict", { method: "POST", body: fd }); } catch (e) { toast(e.message, true); res.innerHTML = `<div class="card card-pad empty">${esc(e.message)}</div>`; return; }
    const hasLab = r.rows.some((x) => x.lab_soc_pct != null);
    const ood = r.rows.filter((x) => !x.in_domain).length;
    const mae = hasLab ? r.rows.reduce((a, x) => a + Math.abs(x.soc_pct - x.lab_soc_pct), 0) / r.rows.length : null;
    res.innerHTML = `
      <div class="grid g3">
        <div class="card stat"><div class="label">${icon("spectrum")}Spectra scored</div><div class="value num">${fmt.n(r.n)}</div><div class="sub">${r.resampled ? "resampled to 2 nm grid" : "native 2 nm grid"}</div></div>
        <div class="card stat"><div class="label">${icon("alert")}Out of domain</div><div class="value num">${fmt.n(ood)}</div><div class="sub">${fmt.pct(ood / r.n)} of submitted spectra</div></div>
        <div class="card stat"><div class="label">${icon("target")}${hasLab ? "Mean absolute error" : "Mean predicted SOC"}</div><div class="value num">${hasLab ? fmt.n(mae, 2) : fmt.n(r.rows.reduce((a, x) => a + x.soc_pct, 0) / r.n, 2)}<small>${hasLab ? "pp" : "%"}</small></div><div class="sub">${r.defaults_used.length ? `defaults used: ${r.defaults_used.join(", ")}` : "all metadata supplied"}</div></div>
      </div>
      <div class="card"><div class="card-head"><div><h2>Uploaded spectra</h2><p>First ${Math.min(50, r.n)} shown</p></div>
        <button class="btn btn-sm btn-primary" id="dl">${icon("download")}Download predictions</button></div>
        <div class="card-body"><div class="chart"><canvas id="c-batch"></canvas></div></div></div>
      <div class="card"><div class="table-wrap scroll-y"><table class="t"><thead><tr><th>Sample</th><th class="r">Predicted %</th><th class="r">90% PI</th>${hasLab ? '<th class="r">Lab %</th>' : ""}<th>Domain</th></tr></thead>
        <tbody>${r.rows.map((x) => `<tr><td class="mono">${esc(x.sample_id)}</td><td class="r"><b>${fmt.n(x.soc_pct, 2)}</b></td><td class="r muted">${fmt.n(x.soc_lo, 2)}–${fmt.n(x.soc_hi, 2)}</td>${hasLab ? `<td class="r">${fmt.n(x.lab_soc_pct, 2)}</td>` : ""}<td>${x.in_domain ? '<span class="badge b-pass">In</span>' : '<span class="badge b-fail">Out</span>'}</td></tr>`).join("")}</tbody></table></div></div>`;
    $("#dl").onclick = () => download("carbonverify_predictions.csv", toCSV(r.rows));
    chart("#c-batch", {
      type: "line",
      data: { labels: r.wavelengths, datasets: r.spectra.map((sp, i) => ({ data: sp, borderColor: alpha(css("--soc-4"), r.rows[i].in_domain ? 0.5 : 0), borderWidth: 1.2, pointRadius: 0 }))
        .concat(r.spectra.map((sp, i) => (!r.rows[i].in_domain ? { data: sp, borderColor: css("--crit"), borderWidth: 1.5, pointRadius: 0 } : null)).filter(Boolean)) },
      options: { plugins: { legend: { display: false }, tooltip: { enabled: false } }, animation: false,
        scales: { x: axis("Wavelength (nm)", { type: "linear", min: 1350, max: 2550, ticks: { color: css("--muted"), stepSize: 200 } }), y: axis("Absorbance") } },
    });
    toast(`Scored ${r.n} spectra`);
  }
}

function featureLines(feats) {
  return {
    id: "features",
    afterDatasetsDraw(c) {
      const { ctx, chartArea: a, scales: { x } } = c;
      ctx.save();
      ctx.font = `500 10px ${getComputedStyle(document.body).fontFamily}`;
      ctx.textAlign = "center";
      feats.forEach((f, i) => {
        const px = x.getPixelForValue(f.nm);
        ctx.strokeStyle = css("--axis");
        ctx.setLineDash([3, 3]);
        ctx.beginPath(); ctx.moveTo(px, a.top + 12); ctx.lineTo(px, a.bottom); ctx.stroke();
        ctx.fillStyle = css("--muted");
        ctx.fillText(`${f.nm}`, px, a.top + (i % 2 ? 20 : 8));
      });
      ctx.restore();
    },
  };
}
