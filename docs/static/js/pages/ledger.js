import { $, api, badge, esc, fmt, icon, toast } from "../app.js";

export async function render(el) {
  const d = await api("/api/ledger");
  const ok = d.integrity.valid;
  el.innerHTML = `
  <div class="page-head">
    <div><div class="eyebrow">Trust layer</div><h1>Audit ledger</h1>
      <p>Every verification is appended as a block whose SHA-256 hash commits to the full report and to the previous block.
      Editing any historical decision — even one number — breaks every link after it, so tampering is detectable by anyone who re-checks the chain.</p></div>
    <div class="row"><button class="btn" id="check">${icon("refresh")}Re-check integrity</button><button class="btn btn-primary" id="tamper">${icon("zap")}Simulate tampering</button></div>
  </div>

  <div class="verdict ${ok ? "VERIFIED" : "REJECTED"}" id="integrity">
    <div class="v-ico">${icon(ok ? "lock" : "octagon")}</div>
    <div><div class="v-title">${ok ? "Chain intact" : "Chain broken"}</div>
      <div class="v-sub">${ok ? `${d.integrity.blocks} blocks verified · head <span class="mono">${esc(d.integrity.head.slice(0, 24))}…</span>` : `Broken at block #${d.integrity.broken_at}: ${esc(d.integrity.reason)}`}</div></div>
  </div>
  <div id="demo"></div>

  <div class="grid mt16" style="grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);align-items:start" id="lg">
    <div class="card card-pad"><h2>Blocks</h2><p class="small muted mt8">Newest first</p>
      <div class="chain mt16">${d.entries.map((e, i) => `
        <div class="block">
          <div class="block-idx"><div class="cube">#${e.idx}</div>${i < d.entries.length - 1 ? '<div class="link"></div>' : ""}</div>
          <div class="card block-body">
            <div class="row between wrap"><div><b>${esc(e.project_name || e.project_id)}</b><div class="tiny muted">${esc(e.project_id)} · ${fmt.date(e.ts)}</div></div>
              <div class="row">${badge(e.verdict)}<a class="btn btn-sm" href="#/certificate/${e.idx}">${icon("file")}Certificate</a></div></div>
            <div class="grid g2 mt12 small"><div><span class="muted">Claimed</span> <b class="num">${fmt.n(e.claimed_tco2e)}</b> t</div><div><span class="muted">Issuable</span> <b class="num">${fmt.n(e.issuable_tco2e)}</b> t</div></div>
            <div class="mt8"><span class="tiny muted">block</span> <span class="hash">${esc(e.block_hash)}</span></div>
            <div><span class="tiny muted">prev&nbsp;</span> <span class="hash" style="opacity:.7">${esc(e.prev_hash)}</span></div>
          </div>
        </div>`).join("")}</div>
    </div>
    <div class="stack">
      <div class="card card-pad"><h3>How a block is formed</h3>
        <div class="formula mt12">report_hash = SHA256(canonical JSON of report)
block_hash  = SHA256(idx | timestamp | project |
                     verdict | issuable | report_hash |
                     prev_block_hash)</div>
        <p class="small ink2 mt12">The genesis block links to 64 zeros. Re-checking recomputes all three hashes for every block in order.</p></div>
      <div class="card card-pad"><h3>Why not a blockchain?</h3>
        <p class="small ink2 mt8">A hash chain gives the property MRV needs — tamper evidence — without consensus overhead. Publishing the head hash periodically (or anchoring it to a public chain) makes the whole history externally verifiable.</p></div>
    </div>
  </div>`;
  if (innerWidth < 960) $("#lg").style.gridTemplateColumns = "minmax(0,1fr)";

  $("#check").onclick = async () => {
    const r = await api("/api/ledger");
    toast(r.integrity.valid ? `All ${r.integrity.blocks} blocks verified — chain intact` : `Chain broken at block #${r.integrity.broken_at}`, !r.integrity.valid);
  };
  $("#tamper").onclick = async () => {
    try {
      const r = await api("/api/ledger/tamper-demo", { method: "POST" });
      $("#demo").innerHTML = `
        <div class="card card-pad mt16">
          <div class="row between wrap"><h3>Tampering experiment (on a copy of the ledger)</h3><span class="badge b-fail">${icon("octagon")}Detected</span></div>
          <div class="grid g3 mt12 small">
            <div><div class="muted">Edited</div><b>Block #${r.tampered_block}</b> — ${esc(r.change)}</div>
            <div><div class="muted">Integrity check on the copy</div><b style="color:var(--crit-text)">Broken at block #${r.result.broken_at}</b> — ${esc(r.result.reason)}</div>
            <div><div class="muted">Real ledger</div><b style="color:var(--good-text)">${r.real_ledger.valid ? "Still intact" : "Broken"}</b> — ${r.real_ledger.blocks} blocks</div>
          </div></div>`;
    } catch (e) { toast(e.message, true); }
  };
}
