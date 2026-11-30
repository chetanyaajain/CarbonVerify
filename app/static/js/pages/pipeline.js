import { api, axis, chart, css, esc, fmt, icon } from "../app.js";

export async function render(el) {
  const d = await api("/api/pipeline");
  const man = d.manifest || { stages: [], data_quality: [] };
  const sc = d.scaling;
  const layerCls = { bronze: "layer-bronze", silver: "layer-silver", gold: "layer-gold", dq: "" };
  const byLayer = (l) => d.lake.filter((t) => t.layer === l);
  const total = d.lake.reduce((a, t) => a + t.bytes, 0);
  const rawBytes = man.stages.filter((s) => s.source_bytes).reduce((a, s) => a + s.source_bytes, 0);

  el.innerHTML = `
  <div class="page-head">
    <div><div class="eyebrow">Big data engineering</div><h1>Data pipeline</h1>
      <p>A medallion lakehouse built with Apache Spark: raw CSVs land in <b>bronze</b>, pass a data-quality gate into the curated <b>silver</b> table,
      and are aggregated into <b>gold</b> tables that feed the map, the models and the dashboards. Model scoring is distributed with <code>mapInPandas</code> and a broadcast model.</p></div>
    <div class="chip">${icon("zap")}${esc(man.engine || "Spark")}</div>
  </div>

  <div class="card">
    <div class="card-head"><div><h2>Architecture</h2><p>Run all of it with <code>python run_pipeline.py</code></p></div></div>
    <div class="card-body">
      <div class="flow">
        ${node("file", "Raw sources", "train.csv · train_geocovariates.csv", "", `${fmt.bytes(rawBytes)}`)}
        ${node("database", "Bronze", "Spark ingest + lineage columns", "layer-bronze", `${byLayer("bronze").length} tables`)}
        ${node("check", "DQ gate", `${man.data_quality.length} validation rules`, "", `${man.data_quality.filter((r) => !r.failed).length} passed`)}
        ${node("layers", "Silver", "Joined, typed, enriched samples", "layer-silver", `${byLayer("silver").length} table`)}
        ${node("grid", "Gold", "Grids · signatures · correlations", "layer-gold", `${byLayer("gold").length} tables`)}
        ${node("cpu", "ML + MLlib", "Ensemble, conformal, Spark GBT/RF", "", "")}
        ${node("shield", "MRV engine", "11 checks → ledger", "", "")}
        ${node("dashboard", "API + UI", "FastAPI · this app", "", "", true)}
      </div>
    </div>
  </div>

  <div class="grid g2 mt16">
    <div class="card">
      <div class="card-head"><div><h2>Stage timings</h2><p>Last Spark ETL run · ${fmt.date(man.run_at)}</p></div></div>
      <div class="card-body"><div class="chart tall"><canvas id="c-stages"></canvas></div></div>
    </div>
    <div class="card">
      <div class="card-head"><div><h2>Distributed scoring scalability</h2><p>${esc(sc?.engine || "Run the pipeline with Spark to benchmark")} · ${sc?.cores ?? "?"} cores</p></div></div>
      <div class="card-body">
        <div class="chart"><canvas id="c-scale"></canvas></div>
        ${sc ? `<div class="callout mt12">${icon("zap")}<div>Scoring <b>${fmt.n(sc.benchmark.at(-1).rows)}</b> spectra (${fmt.compact(sc.benchmark.at(-1).spectral_values)} absorbance values) took
          <b>${fmt.n(sc.benchmark.at(-1).seconds, 1)} s</b> versus ${fmt.n(sc.benchmark[0].seconds, 1)} s for ${fmt.n(sc.benchmark[0].rows)} — ${fmt.n(sc.benchmark.at(-1).rows / sc.benchmark[0].rows)}× the data for
          ${fmt.n(sc.benchmark.at(-1).seconds / sc.benchmark[0].seconds, 1)}× the time. Fixed job overhead dominates until the cluster saturates.</div></div>` : ""}
      </div>
    </div>
  </div>

  <div class="grid g2 mt16">
    <div class="card">
      <div class="card-head"><div><h2>Data-quality report</h2><p>Each rule computed as a distributed aggregation</p></div></div>
      <div class="card-body"><table class="t"><thead><tr><th>Rule</th><th>Table</th><th class="r">Failed</th><th class="r">Pass rate</th><th></th></tr></thead><tbody>
        ${man.data_quality.map((r) => `<tr><td>${esc(r.rule)}</td><td class="small muted mono">${esc(r.table)}</td><td class="r nowrap">${fmt.n(r.failed)} / ${fmt.n(r.total)}</td><td class="r">${fmt.n(r.pass_rate, 1)}%</td>
          <td>${r.failed ? `<span class="badge b-${r.severity === "warn" ? "warn" : "fail"}">${icon("alert")}${r.severity}</span>` : `<span class="badge b-pass">${icon("check")}pass</span>`}</td></tr>`).join("")}
      </tbody></table></div>
    </div>
    <div class="card">
      <div class="card-head"><div><h2>Lakehouse inventory</h2><p>${d.lake.length} Parquet tables · ${fmt.bytes(total)} (snappy) from ${fmt.bytes(rawBytes)} of CSV</p></div></div>
      <div class="card-body"><table class="t"><thead><tr><th>Layer</th><th>Table</th><th class="r">Rows</th><th class="r">Cols</th><th class="r">Size</th></tr></thead><tbody>
        ${d.lake.map((t) => `<tr><td><span class="badge b-neutral">${esc(t.layer)}</span></td><td class="mono small">${esc(t.table)}</td><td class="r">${fmt.n(t.rows)}</td><td class="r">${fmt.n(t.columns)}</td><td class="r small">${fmt.bytes(t.bytes)}</td></tr>`).join("")}
      </tbody></table></div>
    </div>
  </div>

  <div class="card mt16 card-pad">
    <h2>Technology stack</h2>
    <div class="grid g4 mt16">
      ${stack("zap", "Apache Spark 3.5", "Distributed ETL, DQ rules, window functions, MLlib pipelines, mapInPandas scoring")}
      ${stack("database", "Parquet lakehouse", "Bronze / silver / gold medallion layers, columnar + snappy compression")}
      ${stack("cpu", "scikit-learn · LightGBM", "PLSR, gradient boosting, spatial CV, split-conformal intervals")}
      ${stack("shield", "FastAPI · SQLite", "REST API, verification engine, SHA-256 hash-chained ledger")}
    </div>
  </div>`;

  const st = man.stages;
  const colors = { bronze: "#b98143", silver: "#8d95a3", gold: "#d1a12c", dq: css("--s1") };
  chart("#c-stages", {
    type: "bar",
    data: { labels: st.map((s) => s.name), datasets: [{ data: st.map((s) => s.seconds), backgroundColor: st.map((s) => colors[s.layer] || css("--s1")), borderSkipped: "start", barPercentage: 0.75 }] },
    options: { indexAxis: "y", plugins: { legend: { display: false }, tooltip: { callbacks: { title: (i) => st[i[0].dataIndex].name, label: (c) => ` ${fmt.n(c.raw, 2)} s · ${st[c.dataIndex].layer}${st[c.dataIndex].rows != null ? ` · ${st[c.dataIndex].rows} rows` : ""}`, afterLabel: (c) => ` ${st[c.dataIndex].description}` } } },
      scales: { x: axis("Seconds"), y: axis(null, { grid: { display: false }, ticks: { color: css("--ink-2"), font: { size: 11 }, callback: (v, i) => { const n = st[i].name; return n.length > 26 ? n.slice(0, 25) + "…" : n; } } }) } },
  });
  if (sc) {
    chart("#c-scale", {
      type: "line",
      data: { labels: sc.benchmark.map((b) => fmt.compact(b.rows)), datasets: [
        { label: "Throughput (spectra/s)", data: sc.benchmark.map((b) => b.rows_per_sec), borderColor: css("--s1"), backgroundColor: css("--s1"), pointRadius: 5, pointBorderColor: css("--surface"), pointBorderWidth: 2, tension: 0.2 },
      ] },
      options: { plugins: { legend: { display: false }, tooltip: { callbacks: { title: (i) => `${fmt.n(sc.benchmark[i[0].dataIndex].rows)} spectra (×${sc.benchmark[i[0].dataIndex].replicas})`, label: (c) => ` ${fmt.n(c.raw)} spectra/s · ${fmt.n(sc.benchmark[c.dataIndex].seconds, 2)} s wall time` } } },
        scales: { x: axis("Spectra scored per job"), y: axis("Spectra per second", { beginAtZero: true, ticks: { color: css("--muted"), callback: (v) => fmt.compact(v) } }) } },
    });
  }
}

function node(ic, title, sub, cls, meta, last = false) {
  return `<div class="flow-node ${cls}"><div class="fn-ico">${icon(ic)}</div><div class="fn-title">${title}</div><div class="fn-sub">${sub}</div>${meta ? `<div class="tiny mt8" style="font-weight:650;color:var(--ink-2)">${meta}</div>` : ""}</div>${last ? "" : `<div class="flow-arrow">${icon("arrow")}</div>`}`;
}
function stack(ic, t, s) {
  return `<div class="row" style="align-items:flex-start;gap:12px"><div class="flow-node" style="flex:none;min-width:0;padding:8px"><div class="fn-ico" style="margin:0">${icon(ic)}</div></div><div><b>${t}</b><div class="small muted mt8">${s}</div></div></div>`;
}
