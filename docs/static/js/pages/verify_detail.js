import { $, alpha, api, axis, badge, basemap, chart, checkBadge, css, download, esc, fmt, icon, isDark, setCrumbs, toast, VERDICT } from "../app.js";

export async function render(el, pid) {
  const d = await api(`/api/projects/${encodeURIComponent(pid)}`);
  setCrumbs(["CarbonVerify", "Verification", pid]);
  return draw(el, d.project, d.report, d.history);
}

export function draw(el, p, rep, history = []) {
  if (!rep) {
    el.innerHTML = `<div class="card card-pad empty">No verification yet. <button class="btn btn-primary mt12" id="run">${icon("refresh")}Run verification</button></div>`;
    $("#run").onclick = () => rerun(el, p);
    return;
  }
  const a = rep.accounting || {};
  const V = VERDICT[rep.verdict];
  const by = (id) => rep.checks.find((c) => c.id === id);
  const groups = [...new Set(rep.checks.map((c) => c.category))];
  const nFail = rep.checks.filter((c) => c.status === "fail").length, nWarn = rep.checks.filter((c) => c.status === "warn").length;

  el.innerHTML = `
  <div class="page-head">
    <div><div class="eyebrow">${esc(p.project_id)} · ${esc(p.region || "")}</div><h1>${esc(p.name)}</h1>
      <div class="row wrap mt12">
        <span class="chip">${icon("leaf")}${esc(p.practice)}</span><span class="chip">${icon("file")}${esc(p.developer)}</span>
        <span class="chip">${icon("grid")}${fmt.n(p.area_ha)} ha</span><span class="chip">${icon("clock")}${p.baseline_year} → ${p.monitoring_year}</span>
        <span class="chip">${icon("book")}${esc(p.methodology || "VM0042-aligned")}</span>
      </div></div>
    <div class="row wrap">
      <button class="btn" id="rerun">${icon("refresh")}Re-run</button>
      <button class="btn" id="json">${icon("download")}JSON</button>
      ${rep.ledger ? `<a class="btn btn-primary" href="#/certificate/${rep.ledger.idx}">${icon("printer")}Certificate</a>` : ""}
    </div>
  </div>

  <div class="verdict ${rep.verdict}">
    <div class="v-ico">${icon(V.icon)}</div>
    <div style="flex:1;min-width:0">
      <div class="v-title">${V.label}</div>
      <div class="v-sub">${esc(V.text)}${rep.reasons?.length ? ` <b>Reason${rep.reasons.length > 1 ? "s" : ""}:</b> ${rep.reasons.map(esc).join("; ")}.` : ""}</div>
    </div>
    <div style="text-align:right">
      <div class="small ink2">Issuable credits</div>
      <div class="num" style="font-size:26px;font-weight:750">${fmt.n(rep.issuable_tco2e)} <small style="font-size:13px;font-weight:550">t CO₂e</small></div>
      <div class="small ink2">of ${fmt.n(p.claimed_credits_tco2e)} claimed · risk score <b>${rep.risk_score}</b>/100</div>
    </div>
  </div>

  <div class="grid g3 mt16">
    <div class="card span2">
      <div class="card-head"><div><h2>Credit calculation</h2><p>From measured stock change to creditable tonnes, ${a.reporting_depth_cm ?? 30} cm reporting depth, ${fmt.pct(a.confidence ?? 0.9, 0)} one-sided confidence</p></div></div>
      <div class="card-body" id="wf"></div>
    </div>
    <div class="card">
      <div class="card-head"><div><h2>Stock change statistics</h2><p>Estimate basis: <b>${esc(a.basis || "—")}</b></p></div></div>
      <div class="card-body">
        <dl class="kv">
          <dt>Sampling design</dt><dd>${a.design === "paired" ? `Paired · ${a.n_pairs} plots` : "Unpaired"}</dd>
          <dt>Baseline stock</dt><dd>${fmt.n(a.baseline?.mean, 1)} t C/ha</dd>
          <dt>Monitoring stock</dt><dd>${fmt.n(a.monitoring?.mean, 1)} t C/ha</dd>
          <dt>Δ stock (${a.basis?.startsWith("lab") ? "lab" : "spectral"})</dt><dd>${fmt.signed(a.delta_tc_ha, 2)} ± ${fmt.n(a.se_tc_ha, 2)}</dd>
          <dt>Lower confidence bound</dt><dd>${fmt.signed(a.lcb_tc_ha, 2)} t C/ha</dd>
          <dt>Sequestration rate</dt><dd>${fmt.n(a.rate_tc_ha_yr, 2)} t C/ha/yr</dd>
          <dt>p (gain &gt; 0)</dt><dd>${a.p_gain != null ? (a.p_gain < 0.001 ? "&lt; 0.001" : fmt.n(a.p_gain, 3)) : "—"}</dd>
          <dt>Min. detectable Δ</dt><dd>${fmt.n(a.mdd_tc_ha, 2)} t C/ha</dd>
        </dl>
        <div class="divider"></div>
        <div class="small ink2"><b>Independent spectral estimate:</b> ${fmt.signed(a.spectral_delta_tc_ha, 2)} ± ${fmt.n(a.spectral_se_tc_ha, 2)} t C/ha
          ${a.lab_delta_tc_ha != null ? `<br><b>Developer lab estimate:</b> ${fmt.signed(a.lab_delta_tc_ha, 2)} ± ${fmt.n(a.lab_se_tc_ha, 2)} t C/ha` : ""}
          ${a.lab?.detection_efficiency != null ? `<br><span class="muted">Spectral/lab ratio ${fmt.n(a.lab.detection_efficiency, 2)} (regression dilution).</span>` : ""}</div>
      </div>
    </div>
  </div>

  <div class="grid g2 mt16">
    <div class="card">
      <div class="card-head"><div><h2>Automated checks</h2><p>${rep.checks.length - nFail - nWarn} passed · ${nWarn} warnings · ${nFail} failed</p></div></div>
      <div class="card-body">
        ${groups.map((g) => `<div class="check-cat mt12">${esc(g)}</div>${rep.checks.filter((c) => c.category === g).map((c) => `
          <div class="check"><div class="check-ico ${c.status}">${icon(c.status === "pass" ? "check" : c.status === "warn" ? "alert" : "xCircle")}</div>
            <div><div class="check-name">${esc(c.name)} <span class="tiny muted mono">${c.id}</span></div><div class="check-detail">${esc(c.detail)}</div></div>
            <div>${checkBadge(c.status)}</div></div>`).join("")}`).join("")}
      </div>
    </div>
    <div class="stack">
      <div class="card">
        <div class="card-head"><div><h2>Paired plots: baseline vs monitoring</h2><p>Each point is one plot; above the diagonal = carbon gained. ${a.basis?.startsWith("lab") ? "Lab values (audited) and spectral estimates." : "Spectral estimates (lab values not trusted or absent)."}</p></div></div>
        <div class="card-body"><div class="chart tall"><canvas id="c-pairs"></canvas></div></div>
      </div>
      <div class="card">
        <div class="card-head"><div><h2>Sample locations</h2><p>Declared boundary ${fmt.n(p.radius_km)} km · excluded samples in red</p></div></div>
        <div class="card-body"><div id="pmap" style="height:300px;border-radius:10px;overflow:hidden"></div></div>
      </div>
    </div>
  </div>

  ${p.scenario_truth ? `<div class="card mt16 card-pad"><details><summary>${icon("target")} Simulation ground truth (hidden from the engine)</summary>
    <div class="truth mt12"><b>Scenario:</b> ${esc(p.scenario_truth)}<br><b>True mean SOC change:</b> ${fmt.signed(p.true_gain_pp, 2)} percentage points over ${p.monitoring_year - p.baseline_year} years.<br>
    <b>Engine decision:</b> ${V.label} — ${esc(rep.reasons?.join("; ") || "claim supported")}.</div></details></div>` : ""}

  <div class="card mt16">
    <div class="card-head"><div><h2>Submitted samples</h2><p>${rep.samples.length} samples · predictions, prediction intervals and exclusion flags</p></div>
      <button class="btn btn-sm" id="csv">${icon("download")}CSV</button></div>
    <div class="table-wrap scroll-y" style="max-height:380px"><table class="t"><thead><tr><th>Sample</th><th>Period</th><th>Plot</th><th class="r">Lab SOC %</th><th class="r">Spectral %</th><th class="r">90% PI</th><th class="r">Stock t C/ha</th><th>Flags</th></tr></thead><tbody>
      ${rep.samples.map((s) => `<tr><td class="mono small">${esc(s.sample_id)}</td><td><span class="badge b-neutral">${esc(s.period)}</span></td><td class="mono small muted">${esc(s.pair_id || "—")}</td>
        <td class="r">${fmt.n(s.reported_soc_pct, 2)}</td><td class="r"><b>${fmt.n(s.soc_pct, 2)}</b></td><td class="r muted small">${fmt.n(s.soc_lo, 2)}–${fmt.n(s.soc_hi, 2)}</td><td class="r">${fmt.n(s.stock_tc_ha, 1)}</td>
        <td class="small">${flags(s, p)}</td></tr>`).join("")}</tbody></table></div>
  </div>

  <div class="card mt16">
    <div class="card-head"><div><h2>Ledger history</h2><p>Every run of the engine on this project is a block in the audit chain</p></div><a class="btn btn-sm" href="#/ledger">${icon("chain")}Full ledger</a></div>
    <div class="card-body"><table class="t"><thead><tr><th>Block</th><th>Timestamp</th><th>Decision</th><th class="r">Issuable</th><th>Block hash</th></tr></thead><tbody>
      ${(history.length ? history : rep.ledger ? [{ idx: rep.ledger.idx, ts: rep.ledger.ts || rep.verified_at, verdict: rep.verdict, issuable_tco2e: rep.issuable_tco2e, block_hash: rep.ledger.block_hash }] : [])
        .map((h) => `<tr><td><a href="#/certificate/${h.idx}">#${h.idx}</a></td><td class="small">${fmt.date(h.ts)}</td><td>${badge(h.verdict)}</td><td class="r">${fmt.n(h.issuable_tco2e)}</td><td class="hash">${esc(h.block_hash.slice(0, 32))}…</td></tr>`).join("")}
    </tbody></table></div>
  </div>`;

  waterfall($("#wf"), a, p.claimed_credits_tco2e);
  pairsChart(rep, a);
  const m = sampleMap(p, rep);

  $("#rerun").onclick = () => rerun(el, p);
  $("#json").onclick = () => download(`${p.project_id}_verification.json`, JSON.stringify(rep, null, 2), "application/json");
  $("#csv").onclick = () => {
    const cols = Object.keys(rep.samples[0]);
    download(`${p.project_id}_samples.csv`, [cols.join(","), ...rep.samples.map((s) => cols.map((c) => s[c] ?? "").join(","))].join("\n"));
  };
  return () => m.remove();
}

async function rerun(el, p) {
  const btn = $("#rerun");
  if (btn) { btn.disabled = true; btn.innerHTML = `<div class="spinner" style="width:14px;height:14px;border-width:2px"></div>Verifying…`; }
  try {
    await api(`/api/projects/${encodeURIComponent(p.project_id)}/verify`, { method: "POST" });
    toast("Verification complete — new block appended to the ledger");
    const d = await api(`/api/projects/${encodeURIComponent(p.project_id)}`);
    draw(el, d.project, d.report, d.history);
  } catch (e) { toast(e.message, true); if (btn) btn.disabled = false; }
}

function flags(s, p) {
  const f = [];
  if (s.duplicate) f.push('<span class="badge b-fail">duplicate</span>');
  if (s.in_domain === false) f.push('<span class="badge b-fail">out of domain</span>');
  if (s.qc_ok === false) f.push('<span class="badge b-fail">QC</span>');
  if (s.dist_km > p.radius_km) f.push('<span class="badge b-warn">outside boundary</span>');
  if (s.reported_outside_pi) f.push('<span class="badge b-warn">lab ≠ spectra</span>');
  return f.join(" ") || '<span class="muted">—</span>';
}

function waterfall(box, a, claimed) {
  if (a.potential_tco2e == null) { box.innerHTML = `<div class="empty">Accounting not computed — submission rejected before analysis.</div>`; return; }
  const pot = a.potential_tco2e, ded = a.uncertainty_deduction_tco2e, gross = a.gross_tco2e, leak = a.leakage_tco2e, buf = a.buffer_tco2e, net = a.net_tco2e;
  const max = Math.max(pot, claimed, 1) * 1.06;
  const pc = (v) => `${(v / max) * 100}%`;
  const row = (label, from, to, color, val, sign = "") => `
    <div class="wf-row"><div class="wf-label">${label}</div>
      <div class="wf-track"><div class="wf-bar" style="left:${pc(Math.min(from, to))};width:${pc(Math.abs(to - from))};background:${color}"></div>
        ${label.startsWith("Verifiable") ? `<div class="wf-claim" style="left:${pc(claimed)}" data-label="Claimed ${fmt.compact(claimed)}"></div>` : ""}</div>
      <div class="wf-val">${sign}${fmt.n(val)}</div></div>`;
  box.innerHTML = `
    ${row("Potential removals (mean Δ)", 0, pot, css("--soc-3"), pot)}
    ${row("Uncertainty deduction", pot - ded, pot, alpha(css("--crit"), 0.55), ded, "−")}
    ${row("Conservative removals", 0, gross, css("--soc-4"), gross)}
    ${row(`Leakage (${a.leakage_pct}%)`, gross - leak, gross, alpha(css("--serious"), 0.6), leak, "−")}
    ${row(`Buffer pool (${a.buffer_pct}%)`, gross - leak - buf, gross - leak, alpha(css("--warn"), 0.7), buf, "−")}
    <div class="divider"></div>
    ${row("Verifiable credits", 0, net, css("--brand"), net)}
    <div class="row between small mt16"><span class="ink2">Claim / verifiable ratio</span><b>${a.claim_ratio != null ? `${fmt.n(a.claim_ratio, 2)}×` : "∞ (nothing verifiable)"}</b></div>
    <div class="tiny muted mt8">t CO₂e. Conservative removals use the one-sided ${fmt.pct(a.confidence, 0)} lower confidence bound of the stock change (t = ${fmt.n(a.t_crit, 2)}, df = ${fmt.n(a.df, 1)}) × ${fmt.n(a.area_ha)} ha × 44/12.</div>`;
}

function pairsChart(rep, a) {
  const S = rep.samples;
  const base = Object.fromEntries(S.filter((s) => s.period === "baseline" && s.pair_id).map((s) => [s.pair_id, s]));
  const pairs = S.filter((s) => s.period === "monitoring" && s.pair_id && base[s.pair_id]).map((m) => [base[m.pair_id], m]);
  const spec = pairs.filter(([b, m]) => b.used && m.used).map(([b, m]) => ({ x: b.stock_tc_ha, y: m.stock_tc_ha, id: m.pair_id }));
  const lab = pairs.filter(([b, m]) => b.lab_stock_tc_ha != null && m.lab_stock_tc_ha != null).map(([b, m]) => ({ x: b.lab_stock_tc_ha, y: m.lab_stock_tc_ha, id: m.pair_id }));
  const all = [...spec, ...lab].flatMap((p) => [p.x, p.y]);
  const lo = Math.min(...all, 0) * 0.95, hi = Math.max(...all, 10) * 1.05;
  chart("#c-pairs", {
    type: "scatter",
    data: { datasets: [
      { label: "Lab values (developer)", data: lab, backgroundColor: alpha(css("--s1"), 0.75), borderColor: css("--surface"), borderWidth: 1.5, pointRadius: 5, pointHoverRadius: 7 },
      { label: "Spectral estimate (engine)", data: spec, backgroundColor: alpha(css("--s2"), 0.8), borderColor: css("--surface"), borderWidth: 1.5, pointRadius: 5, pointStyle: "rectRot", pointHoverRadius: 7 },
      { type: "line", label: "No change", data: [{ x: lo, y: lo }, { x: hi, y: hi }], borderColor: css("--muted"), borderDash: [5, 4], borderWidth: 1.2, pointRadius: 0 },
    ] },
    options: { plugins: { legend: { position: "bottom" }, tooltip: { callbacks: { label: (c) => c.raw.id ? ` ${c.raw.id}: ${fmt.n(c.raw.x, 1)} → ${fmt.n(c.raw.y, 1)} t C/ha (${fmt.signed(c.raw.y - c.raw.x, 1)})` : "" } } },
      scales: { x: axis("Baseline stock (t C/ha)", { min: lo, max: hi }), y: axis("Monitoring stock (t C/ha)", { min: lo, max: hi }) } },
  });
}

function sampleMap(p, rep) {
  const map = L.map("pmap", { zoomControl: true, attributionControl: false, scrollWheelZoom: false });
  basemap().addTo(map);
  L.circle(p.center, { radius: p.radius_km * 1000, color: css("--brand"), weight: 1.5, dashArray: "5 5", fillOpacity: 0.04 }).addTo(map);
  rep.samples.forEach((s) => {
    const bad = !s.used || s.dist_km > p.radius_km;
    L.circleMarker([s.lat, s.lon], { radius: s.period === "baseline" ? 6 : 4, weight: bad ? 2 : 1.2,
      color: bad ? css("--crit") : css("--surface"), fillColor: s.period === "baseline" ? css("--s1") : css("--s2"), fillOpacity: 0.9 })
      .bindTooltip(`${esc(s.sample_id)} · ${s.period}${bad ? " · excluded/flagged" : ""}`).addTo(map);
  });
  const pts = rep.samples.map((s) => [s.lat, s.lon]);
  map.fitBounds(L.latLngBounds(pts).extend(L.latLng(p.center).toBounds(p.radius_km * 2000)), { padding: [10, 10] });
  return map;
}
