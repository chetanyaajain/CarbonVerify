import { api, fmt, icon } from "../app.js";

const CHECKS = [
  ["C01", "Submission schema & completeness", "Data integrity", "Critical", "All required fields and both periods present"],
  ["C02", "Spectral signal quality", "Data integrity", "Minor", "Finite, in-range, non-flat, low-noise absorbance"],
  ["C03", "Duplicate / recycled spectra", "Fraud detection", "Critical", "Smoothed-SNV RMS distance < 0.005 (0 false hits on the library)"],
  ["C04", "Samples inside project boundary", "Spatial integrity", "Minor", "Haversine distance to the declared centre ≤ radius"],
  ["C05", "Crediting-period consistency", "Temporal integrity", "Critical", "Monitoring after baseline; ≥ 3 years recommended"],
  ["C06", "Spectra within calibration domain", "Model validity", "Major", "PCA Hotelling T² and Q residual ≤ 1.5 × 99th-percentile limits"],
  ["C07", "Sampling adequacy", "Statistical rigour", "Major", "≥ 8 usable samples per period (fail below 5)"],
  ["C08", "Spectral audit of reported lab SOC", "Fraud detection", "Major", "One-sided t-test: monitoring lab values exceed the spectral estimate by more than the attenuation tolerance (+13%)"],
  ["C09", "Biophysical plausibility of rate", "Model validity", "Major", "Gain ≤ 2 t C/ha/yr for management-driven change"],
  ["C10", "Statistically significant gain", "Statistical rigour", "Minor", "One-sided p < 0.10 for Δ stock > 0"],
  ["C11", "Claimed vs verifiable credits", "Claim reconciliation", "Decisive", "≤ 1.05× verified · ≤ 1.5× adjusted · otherwise flagged"],
];

export async function render(el) {
  const [m, o] = await Promise.all([api("/api/model"), api("/api/overview")]);
  const r = (s) => m.leaderboard.find((x) => x.production && x.scheme === s);
  const geo = m.leaderboard.find((x) => x.model.startsWith("LightGBM (geo") && x.scheme === "random");
  const k = o.kpis;
  el.innerHTML = `
  <div class="page-head"><div><div class="eyebrow">Documentation</div><h1>Methodology</h1>
    <p>How CarbonVerify maps soil organic carbon and verifies carbon-credit claims — the data, models, equations, decision rules and the evidence behind them.</p></div></div>

  <div class="grid" style="grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);align-items:start" id="ab">
    <div class="stack">
      <div class="card card-pad prose">
        <h2>1 · Problem</h2>
        <p>Soil carbon credits pay farmers for practices that move CO₂ from the atmosphere into soil organic carbon (SOC). Verifying those removals
        today means expensive, slow laboratory analysis of thousands of samples, and the verification step is where over-crediting and fraud slip through.
        This project automates two things: <b>(1) mapping SOC</b> from rapid, cheap near-infrared (NIR) spectra, and <b>(2) verifying credit claims</b>
        by independently re-measuring the carbon change and reconciling it with what a project claims.</p>

        <h3>Why the SS4GG NIR soil-spectroscopy dataset</h3>
        <p>The Soil Spectroscopy for Global Good (SS4GG) Kaggle dataset pairs real laboratory SOC measurements with NIR spectra, coordinates, depth and
        ${k.covariates} environmental covariates. That combination lets us train models that predict SOC from spectra and map its geographic distribution.
        It contains no carbon-credit records, so the verification component is evaluated on simulated MRV scenarios built from real, held-out spectra (§4).</p>
        <ul>
          <li><b>Target:</b> SOC %, modelled as log(1 + SOC) — ${fmt.n(k.samples)} samples, median ${fmt.n(k.median_soc, 2)}%, ${k.years[0]}–${k.years[1]}</li>
          <li><b>Spectra:</b> ${k.bands} absorbance bands, 1350–2550 nm at 2 nm</li>
          <li><b>Geo-covariates:</b> CHELSA climate, MODIS land-surface temperature and EVI, terrain (MERIT DEM), land cover, snow, wetlands</li>
        </ul>

        <h2 class="mt24">2 · Big-data pipeline</h2>
        <p>A Spark medallion lakehouse ingests the raw CSVs (bronze), enforces ${k.dq_rules} data-quality rules, writes a curated joined table (silver) and computes gold
        aggregates (1° SOC grid, spectral signatures, 818 band and covariate correlations in single passes). Spark MLlib trains distributed baselines with a parallel CrossValidator,
        and batch inference broadcasts the trained model to executors via <code>mapInPandas</code>; throughput grows near-linearly with data volume.</p>

        <h2 class="mt24">3 · SOC prediction model</h2>
        <p>Spectra are pre-processed with Standard Normal Variate (scatter correction) and a Savitzky-Golay first derivative (window 11, order 2). Two learners are blended:</p>
        <div class="formula">ŷ = w · LightGBM(SG′(SNV(x)), depth) + (1 − w) · PLSR₁₅(SNV(x)),   w = ${fmt.n(m.ensemble_weight_lgbm, 2)}</div>
        <p>Location and year are <b>deliberately excluded</b> from the production model: a monitoring sample is re-taken at the same plot as its baseline, so a
        location-aware model would anchor on its spatial prior and under-report genuine change. Uncertainty is quantified by Mondrian split-conformal prediction
        on out-of-fold residuals, and an applicability-domain test (PCA Hotelling T² + Q residual) rejects spectra unlike the calibration library.</p>
        <p><b>Results:</b> R² ${fmt.n(r("random").r2, 3)} (random CV), ${fmt.n(r("spatial").r2, 3)} (spatial-block CV), RPIQ ${fmt.n(r("random").rpiq, 2)},
        90% interval coverage ${fmt.pct(m.conformal.coverage_holdout)}. Spectra clearly outperform remote-sensing covariates alone (R² ${fmt.n(geo.r2, 3)}).</p>

        <h2 class="mt24">4 · Verification engine</h2>
        <p>Stocks follow IPCC 2006 / VM0042, with bulk density from the Adams (1973) pedotransfer function because the library has no measured BD:</p>
        <div class="formula">BD   = 100 / (OM/0.244 + (100 − OM)/1.64),     OM = 1.724 · SOC
Stock (t C/ha) = SOC% × BD (g/cm³) × depth (30 cm)
Δ    = mean over plots of (Stock_monitoring − Stock_baseline)      [paired design]
LCB  = Δ − t₀.₉₀,ₙ₋₁ · SE(Δ)
Credits (t CO₂e) = max(0, LCB) × Area × 44/12 × (1 − leakage) × (1 − buffer)</div>
        <p><b>Hybrid MRV.</b> The developer's lab measurements are the primary estimate; the spectral model acts as an independent auditor (C08). If the lab values fail
        the audit — or are absent — the engine falls back to its own, conservative spectral estimate. This mirrors how verification bodies re-measure a subsample.</p>
        <p><b>Regression dilution.</b> In validation, spectral predictions captured only ~35–55% of a genuine SOC change (predictions shrink toward the mean). The
        audit therefore tests lab values against a tolerance that allows for this attenuation, rather than demanding equality. This is an important caveat for
        spectroscopy-only MRV.</p>

        <h3>Evaluation scenarios</h3>
        <p>Eleven grouped projects were simulated from held-out mineral topsoils using a paired re-measurement design: each plot's monitoring spectrum is generated from its
        own baseline spectrum plus the local spectral response to SOC (estimated from its 25 nearest spectral neighbours), sub-plot heterogeneity, scan noise and 4% lab error.
        Scenarios include honest projects, an over-claim without uncertainty deduction, a 3× over-claim, recycled spectra, tampered lab values, a default-factor claim,
        an under-sampled pilot and a foreign-instrument survey. The engine classified all eleven consistently with their ground truth.</p>

        <h2 class="mt24">5 · Limitations</h2>
        <ul>
          <li>Carbon projects are simulated; real MRV data (multi-year re-sampling of the same plots) is needed for field validation.</li>
          <li>Bulk density is estimated, not measured; errors in BD propagate directly into stocks.</li>
          <li>Sparse national sampling makes the interpolated map indicative only (cells within 130 km of a sample).</li>
          <li>Interval coverage drops under spatial shift (${fmt.pct(m.conformal.coverage_spatial)}); local recalibration is recommended for new regions.</li>
          <li>Academic prototype — not an accredited validation/verification body.</li>
        </ul>
      </div>
    </div>
    <div class="stack">
      <div class="card"><div class="card-head"><div><h2>Automated checks</h2><p>Critical → rejected · Major → flagged</p></div></div>
        <div class="card-body">${CHECKS.map(([id, n, c, sev, rule]) => `
          <div class="check" style="grid-template-columns:44px 1fr"><span class="mono small muted">${id}</span>
            <div><div class="check-name">${n} <span class="badge b-${sev === "Critical" ? "fail" : sev === "Major" ? "warn" : "neutral"}" style="margin-left:4px">${sev}</span></div>
            <div class="check-cat mt8">${c}</div><div class="check-detail">${rule}</div></div></div>`).join("")}</div></div>
      <div class="card card-pad"><h3>Decision rules</h3>
        <ul class="small ink2" style="padding-left:18px;line-height:1.8;margin:8px 0 0">
          <li><b>Rejected</b> — critical check failed, or nothing verifiable while credits are claimed</li>
          <li><b>Flagged</b> — a major check failed, or claim &gt; 1.5× verifiable</li>
          <li><b>Adjusted</b> — claim 1.05–1.5× verifiable; issuance capped</li>
          <li><b>Verified</b> — all clear; claim ≤ 1.05× verifiable</li>
        </ul></div>
      <div class="card card-pad"><h3>References</h3>
        <ul class="small ink2" style="padding-left:18px;line-height:1.7;margin:8px 0 0">
          <li>Verra (2023). VM0042 Methodology for Improved Agricultural Land Management, v2.0.</li>
          <li>IPCC (2006). Guidelines for National GHG Inventories, Vol. 4, Ch. 2.</li>
          <li>Adams, W.A. (1973). The effect of organic matter on the bulk and true densities of some uncultivated podzolic soils. <i>J. Soil Sci.</i> 24.</li>
          <li>Barnes, Dhanoa &amp; Lister (1989). Standard normal variate transformation and de-trending of NIR diffuse reflectance spectra.</li>
          <li>Wold, Sjöström &amp; Eriksson (2001). PLS-regression: a basic tool of chemometrics.</li>
          <li>Ke et al. (2017). LightGBM: a highly efficient gradient boosting decision tree. NeurIPS.</li>
          <li>Vovk, Gammerman &amp; Shafer (2005). Algorithmic Learning in a Random World (conformal prediction).</li>
          <li>Safanelli et al. (2023). Open Soil Spectral Library / Soil Spectroscopy for Global Good.</li>
          <li>Zaharia et al. (2016). Apache Spark: a unified engine for big data processing. CACM 59(11).</li>
        </ul></div>
    </div>
  </div>`;
  if (innerWidth < 960) el.querySelector("#ab").style.gridTemplateColumns = "minmax(0,1fr)";
}
