import { $, api, esc, fmt, icon, setCrumbs, VERDICT } from "../app.js";

export async function render(el, idx) {
  const r = await api(`/api/ledger/${idx}`);
  const p = r.project, a = r.accounting || {};
  const V = VERDICT[r.verdict];
  const col = { VERIFIED: "#0a7d0a", ADJUSTED: "#9a6a00", FLAGGED: "#b4532a", REJECTED: "#b02a2a" }[r.verdict];
  setCrumbs(["CarbonVerify", "Audit Ledger", `Certificate #${idx}`]);
  el.innerHTML = `
  <div class="row between no-print" style="max-width:860px;margin:0 auto 16px">
    <a class="btn btn-sm" href="#/verify/${encodeURIComponent(p.project_id)}">${icon("arrow")}Back to report</a>
    <button class="btn btn-sm btn-primary" id="print">${icon("printer")}Print / save as PDF</button>
  </div>
  <article class="cert">
    <div class="cert-seal" style="color:${col};border-color:${col}">${V.label.toUpperCase()}<br>MRV<br>#${idx}</div>
    <div style="font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:#6b6450;font-weight:700">CarbonVerify · Automated MRV Statement</div>
    <h1 style="margin-top:8px">Soil Carbon Verification Statement</h1>
    <p style="color:#555;margin-top:6px">Issued ${fmt.date(r.verified_at)} · engine v${esc(r.engine_version)}</p>
    <div style="height:1px;background:#e2dccb;margin:22px 0"></div>
    <table>
      <tr><td>Project</td><td>${esc(p.name)} (${esc(p.project_id)})</td></tr>
      <tr><td>Developer</td><td>${esc(p.developer)}</td></tr>
      <tr><td>Practice · methodology</td><td>${esc(p.practice)} · ${esc(p.methodology || "VM0042-aligned")}</td></tr>
      <tr><td>Area · crediting period</td><td>${fmt.n(p.area_ha)} ha · ${p.baseline_year}–${p.monitoring_year}</td></tr>
      <tr><td>Decision</td><td style="color:${col}">${V.label}${r.reasons?.length ? ` — ${esc(r.reasons.join("; "))}` : ""}</td></tr>
      <tr><td>Estimate basis</td><td>${esc(a.basis || "—")}</td></tr>
      <tr><td>SOC stock change (0–${a.reporting_depth_cm ?? 30} cm)</td><td>${fmt.signed(a.delta_tc_ha, 2)} ± ${fmt.n(a.se_tc_ha, 2)} t C/ha</td></tr>
      <tr><td>90% lower confidence bound</td><td>${fmt.signed(a.lcb_tc_ha, 2)} t C/ha</td></tr>
      <tr><td>Credits claimed</td><td>${fmt.n(p.claimed_credits_tco2e)} t CO₂e</td></tr>
      <tr><td>Verifiable removals (after uncertainty, ${a.leakage_pct ?? 5}% leakage, ${a.buffer_pct ?? 20}% buffer)</td><td>${fmt.n(a.verifiable_tco2e)} t CO₂e</td></tr>
      <tr><td><b>Credits approved for issuance</b></td><td style="font-size:16px">${fmt.n(r.issuable_tco2e)} t CO₂e</td></tr>
      <tr><td>Risk score</td><td>${r.risk_score} / 100</td></tr>
    </table>
    <h3 style="margin-top:24px;color:#12462d">Checks performed</h3>
    <table>${r.checks.map((c) => `<tr><td>${c.id} · ${esc(c.name)}</td><td style="color:${c.status === "pass" ? "#0a7d0a" : c.status === "warn" ? "#9a6a00" : "#b02a2a"}">${c.status.toUpperCase()}</td></tr>`).join("")}</table>
    <h3 style="margin-top:24px;color:#12462d">Integrity</h3>
    <p style="font-size:12px;color:#555;margin-top:6px">Report SHA-256</p><div class="hash">${esc(r.report_hash)}</div>
    <p style="font-size:12px;color:#555;margin-top:8px">Ledger block #${r.ledger.idx} hash</p><div class="hash">${esc(r.ledger.block_hash)}</div>
    <p style="font-size:11px;color:#888;margin-top:26px">This statement was generated automatically from the submitted soil spectra and lab data. Its hash is chained into the CarbonVerify audit ledger; any later alteration of the underlying report invalidates the chain. Academic prototype — not an accredited verification body.</p>
  </article>`;
  $("#print").onclick = () => print();
}
