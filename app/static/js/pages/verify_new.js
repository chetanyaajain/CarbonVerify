import { $, $$, api, dropzone, esc, fmt, icon, setCrumbs, toast } from "../app.js";

const DEMOS = {
  honest: { file: "demo-honest-project.csv", name: "Demo — Pasture Restoration (resubmission)", developer: "Soil Health Alliance",
    practice: "Pasture renovation + liming", area_ha: 2900, baseline_year: 2010, monitoring_year: 2019, claimed_credits_tco2e: 45000 },
  suspicious: { file: "demo-suspicious-project.csv", name: "Demo — Compost Amendment (resubmission)", developer: "Valley Green Ventures",
    practice: "Compost application", area_ha: 3800, baseline_year: 2012, monitoring_year: 2020, claimed_credits_tco2e: 250000 },
};

export async function render(el) {
  setCrumbs(["CarbonVerify", "Verification", "New submission"]);
  el.innerHTML = `
  <div class="page-head">
    <div><div class="eyebrow">Component 2 · Submit</div><h1>Verify a carbon-credit claim</h1>
      <p>Upload the project's soil-sample file and declare the claim. The engine runs all eleven checks in seconds and writes the decision to the audit ledger.</p></div>
  </div>
  <div class="grid" style="grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);align-items:start" id="nv-grid">
    <form class="card card-pad" id="form" autocomplete="off">
      <h2>Project declaration</h2>
      <div class="grid g2 mt16">
        ${field("name", "Project name", "text", "", "e.g. Prairie Cover-Crop Program", true)}
        ${field("developer", "Developer", "text", "", "Organisation submitting the claim")}
        ${field("practice", "Management practice", "text", "", "e.g. Cover crops, no-till")}
        ${field("area_ha", "Project area (ha)", "number", "", "Total enrolled area", true)}
        ${field("baseline_year", "Baseline year", "number", "", "", true)}
        ${field("monitoring_year", "Monitoring year", "number", "", "", true)}
        ${field("claimed_credits_tco2e", "Credits claimed (t CO₂e)", "number", "", "Net, after buffer and leakage", true)}
        ${field("radius_km", "Boundary radius (km)", "number", "", "Leave empty to infer from samples")}
        ${field("buffer_pct", "Buffer pool (%)", "number", "20", "Non-permanence risk")}
        ${field("leakage_pct", "Leakage (%)", "number", "5", "Activity shifting")}
      </div>
      <div class="divider"></div>
      <h3>Soil-sample file</h3>
      <div class="dropzone mt12" id="dz">${icon("upload")}<div class="dz-title" id="dz-title">Drop the submission CSV here or click to browse</div>
        <div class="tiny muted">columns: sample_id, period, pair_id (optional), lat, lon, depth_upper, depth_lower, reported_soc_pct (optional), 1350 … 2550</div></div>
      <div class="row mt16 between wrap">
        <span class="small muted" id="status"></span>
        <button class="btn btn-primary" type="submit" id="go">${icon("shield")}Run verification</button>
      </div>
    </form>
    <div class="stack">
      <div class="card card-pad">
        <h3>Try a demo submission</h3>
        <p class="small muted mt8">Pre-fills the form with a real resubmission from the simulated registry.</p>
        <button class="btn mt12" style="width:100%;justify-content:flex-start" data-demo="honest">${icon("checkCircle")}Honest project — expect verification</button>
        <button class="btn mt8" style="width:100%;justify-content:flex-start" data-demo="suspicious">${icon("flag")}Inflated lab values — expect a flag</button>
      </div>
      <div class="card card-pad">
        <h3>File format</h3>
        <ul class="small ink2" style="padding-left:18px;margin:10px 0 0;line-height:1.7">
          <li><b>period</b> — <code>baseline</code> or <code>monitoring</code></li>
          <li><b>pair_id</b> — same value for a plot's baseline and re-measurement (enables the paired design)</li>
          <li><b>reported_soc_pct</b> — your lab SOC; audited against the spectra</li>
          <li><b>1350 … 2550</b> — NIR absorbance; other grids are resampled</li>
        </ul>
        <div class="row mt12"><a class="btn btn-sm" href="/api/templates/demo-honest-project.csv">${icon("download")}Example file</a></div>
      </div>
      <div class="callout">${icon("lock")}<div>Each run is hashed (SHA-256) and chained to the previous ledger block, so the decision cannot be silently edited later.</div></div>
    </div>
  </div>`;
  if (innerWidth < 960) $("#nv-grid").style.gridTemplateColumns = "minmax(0,1fr)";

  let file = null;
  const setFile = (f) => { file = f; $("#dz-title").innerHTML = `${icon("file")} <b>${esc(f.name)}</b> · ${fmt.bytes(f.size)}`; };
  dropzone($("#dz"), setFile);

  $$("[data-demo]").forEach((b) => b.addEventListener("click", async () => {
    const d = DEMOS[b.dataset.demo];
    Object.entries(d).forEach(([k, v]) => { const i = $(`[name=${k}]`); if (i) i.value = v; });
    const txt = await (await fetch(`/api/templates/${d.file}`)).text();
    setFile(new File([txt], d.file, { type: "text/csv" }));
    toast("Demo submission loaded — press Run verification");
  }));

  $("#form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!file) { toast("Please attach the soil-sample CSV", true); return; }
    const fd = new FormData(e.target);
    if (!fd.get("radius_km")) fd.set("radius_km", "0");
    fd.append("file", file);
    const go = $("#go");
    go.disabled = true;
    go.innerHTML = `<div class="spinner" style="width:14px;height:14px;border-width:2px"></div>Verifying…`;
    $("#status").textContent = "Predicting SOC, auditing lab data, computing credits…";
    try {
      const rep = await api("/api/verify/upload", { method: "POST", body: fd });
      toast(`${rep.project.project_id}: ${rep.verdict}`);
      location.hash = `#/verify/${rep.project.project_id}`;
    } catch (err) {
      toast(err.message, true);
      $("#status").textContent = err.message;
      go.disabled = false;
      go.innerHTML = `${icon("shield")}Run verification`;
    }
  });
}

function field(name, label, type, value, hint, required = false) {
  return `<div class="field"><label for="f-${name}">${label}${required ? " *" : ""}</label>
    <input class="input" id="f-${name}" name="${name}" type="${type}" value="${value}" ${required ? "required" : ""} ${type === "number" ? 'step="any"' : ""}>
    ${hint ? `<span class="hint">${hint}</span>` : ""}</div>`;
}
