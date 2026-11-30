import { $, $$, api, badge, esc, fmt, icon, riskBar, VERDICT } from "../app.js";

export async function render(el) {
  const ps = await api("/api/projects");
  const done = ps.filter((p) => p.latest);
  const sum = (f) => done.reduce((a, p) => a + (f(p) || 0), 0);
  const claimed = sum((p) => p.claimed_credits_tco2e);
  const issuable = sum((p) => p.latest.issuable_tco2e);
  const flagged = done.filter((p) => ["FLAGGED", "REJECTED"].includes(p.latest.verdict)).length;

  el.innerHTML = `
  <div class="page-head">
    <div><div class="eyebrow">Component 2 · Automated MRV</div><h1>Carbon credit verification</h1>
      <p>Each project submits baseline and monitoring soil samples (NIR spectra, coordinates, depth and its own lab SOC values) together with the credits it claims.
      The engine independently re-estimates SOC from the spectra, audits the lab data, recomputes the stock change with uncertainty and reconciles the claim.</p></div>
    <a class="btn btn-primary" href="#/verify/new">${icon("upload")}Submit a project</a>
  </div>

  <div class="grid g4">
    ${tile("file", "Projects in registry", ps.length, `${done.filter((p) => p.source === "uploaded").length} uploaded · ${done.filter((p) => p.source !== "uploaded").length} simulated scenarios`)}
    ${tile("leaf", "Credits claimed", fmt.compact(claimed), "t CO₂e submitted for issuance", "t")}
    ${tile("shield", "Credits issuable", fmt.compact(issuable), `${fmt.pct(claimed ? issuable / claimed : 0)} of claimed volume`, "t")}
    ${tile("flag", "Flagged or rejected", flagged, `${fmt.compact(claimed - issuable)} t CO₂e withheld`)}
  </div>

  <div class="card mt16">
    <div class="card-head">
      <div><h2>Project registry</h2><p>Latest verification decision for each project · click a row for the full report</p></div>
      <div class="row wrap">
        <div class="search">${icon("search")}<input class="input" id="q" placeholder="Filter projects" style="width:200px;height:34px"></div>
        <div class="seg" id="vf"><button class="on" data-v="">All</button>${Object.keys(VERDICT).map((v) => `<button data-v="${v}">${VERDICT[v].label}</button>`).join("")}</div>
      </div>
    </div>
    <div class="card-body"><div class="table-wrap" id="tbl"></div></div>
  </div>

  <div class="callout mt16">${icon("info")}<div><b>About the CV-2024 projects.</b> The SS4GG dataset contains real soil spectra and lab SOC but no carbon-credit records, so these
    projects are <i>simulated MRV scenarios</i> built from real, held-out spectra (paired re-measurement design). Several carry deliberate fraud signatures —
    the engine is never told which. Open a project and expand “Simulation ground truth” to check the engine's call.</div></div>`;

  const state = { q: "", v: "" };
  const draw = () => {
    const rows = ps.filter((p) => (!state.v || p.latest?.verdict === state.v) &&
      (`${p.project_id} ${p.name} ${p.developer} ${p.practice} ${p.region}`.toLowerCase().includes(state.q.toLowerCase())));
    $("#tbl").innerHTML = `<table class="t"><thead><tr><th>Project</th><th>Practice</th><th>Period</th><th class="r">Area</th><th class="r">Claimed</th><th class="r">Verifiable</th><th class="r">Issuable</th><th>Decision</th><th>Risk</th></tr></thead><tbody>
      ${rows.map((p) => {
        const l = p.latest || {};
        return `<tr class="click" data-id="${esc(p.project_id)}">
          <td><b>${esc(p.name)}</b><div class="tiny muted mono">${esc(p.project_id)} · ${esc(p.developer)}</div></td>
          <td class="small ink2">${esc(p.practice)}</td>
          <td class="num small nowrap">${p.baseline_year} → ${p.monitoring_year}</td>
          <td class="r small">${fmt.n(p.area_ha)} ha</td>
          <td class="r">${fmt.n(p.claimed_credits_tco2e)}</td>
          <td class="r">${fmt.n(l.verifiable_tco2e)}</td>
          <td class="r"><b>${fmt.n(l.issuable_tco2e)}</b></td>
          <td>${l.verdict ? badge(l.verdict) : '<span class="badge b-neutral">Pending</span>'}</td>
          <td>${l.verdict ? riskBar(l.risk_score) : ""}</td></tr>`;
      }).join("") || `<tr><td colspan="9" class="empty">No projects match.</td></tr>`}</tbody></table>`;
    $$("tr[data-id]").forEach((r) => r.addEventListener("click", () => { location.hash = `#/verify/${r.dataset.id}`; }));
  };
  draw();
  $("#q").addEventListener("input", (e) => { state.q = e.target.value; draw(); });
  $$("#vf button").forEach((b) => b.addEventListener("click", () => {
    $$("#vf button").forEach((x) => x.classList.toggle("on", x === b));
    state.v = b.dataset.v;
    draw();
  }));
}

function tile(ic, label, value, sub, unit = "") {
  return `<div class="card stat"><div class="label">${icon(ic)}${label}</div><div class="value num">${value}${unit ? `<small>${unit}</small>` : ""}</div><div class="sub">${sub}</div></div>`;
}
