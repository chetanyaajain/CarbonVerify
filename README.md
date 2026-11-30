<div align="center">

<img src="video/assets/logo.png" width="84" alt="CarbonVerify logo" />

# CarbonVerify

### Automated Carbon-Credit Verification & Soil Organic Carbon Mapping

*An end-to-end soil-carbon MRV (Measurement · Reporting · Verification) platform built on Apache Spark, machine learning and a tamper-evident audit ledger.*

[![Live demo](https://img.shields.io/badge/▶_Live_demo-open_the_app-1b6b44?style=for-the-badge)](https://chetanyaajain.github.io/CarbonVerify/)
[![Showcase video](https://img.shields.io/badge/🎬_Showcase-watch_video-24292f?style=for-the-badge)](deliverables/CarbonVerify_Showcase.mp4)
[![Paper](https://img.shields.io/badge/📄_IEEE_paper-read_PDF-0b5394?style=for-the-badge)](deliverables/CarbonVerify_IEEE_Paper_v2.pdf)

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![Apache Spark](https://img.shields.io/badge/Apache_Spark-3.5.3-E25A1C?logo=apachespark&logoColor=white)
![LightGBM](https://img.shields.io/badge/LightGBM-4.5-2c8c3c)
![scikit-learn](https://img.shields.io/badge/scikit--learn-1.5-F7931E?logo=scikitlearn&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-REST-009688?logo=fastapi&logoColor=white)
![Parquet](https://img.shields.io/badge/Lakehouse-Parquet-50ABF1)
![Tests](https://img.shields.io/badge/tests-154_passing-brightgreen)

<a href="https://chetanyaajain.github.io/CarbonVerify/"><img src="video/assets/overview.png" alt="CarbonVerify overview dashboard" width="88%" /></a>

<sub>👆 Click the screenshot to open the interactive demo: explore the SOC map, inspect spectra, browse verification reports and try the ledger's tamper-detection, all in your browser.</sub>

</div>

---

## ✨ At a glance

| | |
|---|---|
| 🧪 **Data** | **1,202** soil samples × **601** NIR spectral bands + **219** geo-covariates (SS4GG soil-spectroscopy library, Kaggle) |
| ⚡ **Big-data stack** | Spark bronze → silver → gold **Parquet lakehouse**, 12-rule data-quality gate, Spark MLlib baselines, distributed batch scoring |
| 🤖 **Model** | Calibrated **PLSR + LightGBM ensemble**: R² **0.79** (random CV) · **0.69** (spatial-block CV), conformal 90 % intervals |
| 🛡️ **Verification** | Re-estimates SOC change, audits lab values, computes conservative creditable tonnes (VM0042-style), runs **11 automated checks** |
| 🔗 **Audit trail** | Every decision is written to a **SHA-256 hash-chained ledger**; editing one number breaks the chain |
| 🖥️ **Web app** | FastAPI + single-page UI: map, spectral lab, model lab, registry, reports, certificates, ledger, dark mode, mobile-ready |

## 🎮 Try it

| Option | What you get |
|---|---|
| **[Open the live demo →](https://chetanyaajain.github.io/CarbonVerify/)** | The real web app running on GitHub Pages with the pipeline's genuine outputs (read-only). Every page, chart, map layer, project report, certificate and the tamper-detection demo work. |
| **Run it locally** ([quick start](#-quick-start)) | Everything above **plus** live SOC prediction from your own spectra CSV, uploading new carbon projects for verification, and re-running verification that appends new ledger blocks. |

<details>
<summary><b>🗺️ Things to try in the demo</b></summary>

1. **SOC Map**: switch *Observed / Predicted / Uncertainty* and the depth filter; click any sample for its spectrum, prediction interval and covariates.
2. **Spectral Lab**: compare mean spectra by SOC class and see which wavelengths the model relies on (VIP scores vs. absorption features).
3. **Model Lab**: the full leaderboard, random vs. spatial cross-validation, learning curve, conformal coverage.
4. **Verification**: open any of the 11 simulated projects (honest, over-claiming, recycled spectra, tampered lab data…) and read *why* each got its verdict.
5. **Audit Ledger**: press **Simulate tampering**: a copy of the ledger is edited and the hash chain shows exactly where it breaks.
6. **Certificate**: from a report, open the printable verification certificate.

</details>

## 🎬 Showcase

<div align="center">
<a href="deliverables/CarbonVerify_Showcase.mp4"><img src="deliverables/CarbonVerify_Showcase_poster.png" alt="CarbonVerify showcase video" width="80%" /></a>
<br/><sub>Click to watch the showcase video (MP4, with <a href="deliverables/CarbonVerify_Showcase.srt">subtitles</a>)</sub>
</div>

<table>
<tr>
<td width="50%"><img src="video/assets/map.png" alt="SOC map" /><br/><b>SOC Map</b>: interpolated soil-carbon surface with sample markers</td>
<td width="50%"><img src="video/assets/lab.png" alt="Spectral lab" /><br/><b>Spectral Lab</b>: per-sample spectrum, SNV, prediction interval</td>
</tr>
<tr>
<td><img src="video/assets/model.png" alt="Model lab" /><br/><b>Model Lab</b>: benchmarks under random and spatial CV</td>
<td><img src="video/assets/registry.png" alt="Verification registry" /><br/><b>Verification registry</b>: verdicts, risk and credits per project</td>
</tr>
<tr>
<td><img src="video/assets/ledger_tamper.png" alt="Ledger tamper demo" /><br/><b>Audit Ledger</b>: live tamper-detection on a copy of the chain</td>
<td><img src="video/assets/pipeline.png" alt="Data pipeline" /><br/><b>Data Pipeline</b>: lakehouse tables, DQ rules, Spark stages</td>
</tr>
<tr>
<td><img src="video/assets/dark_map.png" alt="Dark mode map" /><br/><b>Dark mode</b></td>
<td><img src="video/assets/certificate.png" alt="Certificate" /><br/><b>Verification certificate</b>: printable, ledger-anchored</td>
</tr>
</table>

## 🏗️ Architecture

```mermaid
flowchart LR
    subgraph RAW["📥 Raw data"]
        A1["train.csv<br/>1,202 × 601 NIR bands"]
        A2["train_geocovariates.csv<br/>219 covariates"]
    end
    subgraph LAKE["⚡ Spark lakehouse (Parquet)"]
        B["Bronze<br/>as-ingested + lineage"]
        DQ{"DQ gate<br/>12 rules"}
        S["Silver<br/>soil_samples"]
        G["Gold<br/>soc_grid · signatures ·<br/>correlations · predictions"]
    end
    subgraph ML["🤖 Modelling"]
        M["PLSR + LightGBM ensemble<br/>conformal PI · AD guard"]
        MM["Spark MLlib baselines<br/>RF · GBT"]
        BS["Distributed scoring<br/>mapInPandas + broadcast"]
    end
    subgraph MRV["🛡️ Verification"]
        P["Project submission<br/>baseline + monitoring"]
        V["MRV engine<br/>11 checks"]
        L[("SHA-256<br/>hash-chained ledger")]
    end
    W["🖥️ FastAPI + web app"]
    A1 --> B
    A2 --> B
    B --> DQ --> S --> G
    S --> M
    S --> MM
    M --> BS --> G
    P --> V
    M --> V
    V --> L --> W
    G --> W
```

<details>
<summary><b>🔍 How one verification works</b></summary>

```mermaid
sequenceDiagram
    autonumber
    participant Dev as Project developer
    participant API as FastAPI
    participant Eng as MRV engine
    participant Mod as SOC model
    participant Led as Audit ledger
    Dev->>API: CSV of baseline + monitoring spectra, lab SOC, claim
    API->>Eng: verify_project(project, samples)
    Eng->>Mod: predict SOC + 90% interval per sample
    Mod-->>Eng: predictions, applicability-domain flags
    Eng->>Eng: audit lab values vs spectra, detect recycled spectra
    Eng->>Eng: SOC change → stock change → creditable tCO₂e (buffer, leakage, uncertainty deduction)
    Eng->>Eng: 11 checks → VERIFIED / ADJUSTED / FLAGGED / REJECTED
    Eng->>Led: append report (hash = SHA-256(report + previous hash))
    Led-->>API: block index + hash
    API-->>Dev: report + certificate
```

</details>

## 📊 Key results

| Finding | Evidence |
|---|---|
| **Spectra beat remote sensing** | Ensemble R² **0.79** vs **0.53** for geo-covariates alone (random CV); spatial-block CV R² **0.69** |
| **Calibrated uncertainty** | Conformal 90 % intervals cover **89.7 %** of held-out samples, but only **82.9 %** in unseen regions (spatial shift) |
| **Regression dilution** | Spectral predictions capture only ~35–55 % of a genuine SOC change → spectroscopy works best as an *auditor* of lab data (hybrid MRV) |
| **Location features must be excluded for MRV** | A location-aware model anchors re-sampled plots to their spatial prior and masks real change |
| **Fraud detection** | Recycled-spectrum detector: **0** false positives on the full library, catches **29 / 30** disguised copies; all 11 simulated projects classified consistently with ground truth |
| **Scalability** | Spark scoring throughput rose ~**45×** (138 → 6,192 rows/s) while data grew **64×** (1,202 → 76,928 rows) |

<details>
<summary><b>📈 Full model leaderboard</b> (log-SOC target; from <code>reports/model_report.json</code>)</summary>

| Model | R² random CV | R² spatial CV | RPIQ (random) | Notes |
|---|---:|---:|---:|---|
| PLSR (SNV spectra) | 0.737 | 0.690 | 2.83 | Chemometric baseline |
| LightGBM (geo-covariates only) | 0.529 | 0.358 | 2.12 | No spectra |
| Random Forest (PCA spectra + depth) | 0.730 | 0.633 | 2.79 | |
| LightGBM (spectra + depth) | 0.778 | 0.641 | 3.08 | Production component |
| LightGBM (spectra + depth + location/year) | 0.791 | 0.644 | 3.18 | Excluded from MRV by design |
| LightGBM fusion (spectra + 214 covariates) | 0.800 | 0.618 | 3.25 | Research upper bound |
| **CarbonVerify Ensemble (PLSR + LightGBM)** | **0.789** | **0.687** | **3.16** | **Production** (0.70 LightGBM / 0.30 PLSR) |
| Spark MLlib Random Forest (PCA-30 + site) | 0.741 | – | – | 80/20 hold-out, 3-fold CrossValidator |
| Spark MLlib GBT (PCA-30 + site) | 0.642 | – | – | 80/20 hold-out |

**Spark scaling benchmark** (`reports/scaling_benchmark.json`, 8 cores, `mapInPandas` + broadcast model):

| Replicas | Rows | Spectral values | Seconds | Rows / s |
|---:|---:|---:|---:|---:|
| 1 | 1,202 | 0.72 M | 8.73 | 138 |
| 4 | 4,808 | 2.9 M | 8.93 | 539 |
| 16 | 19,232 | 11.6 M | 9.29 | 2,071 |
| 64 | 76,928 | 46.2 M | 12.42 | 6,192 |

</details>

## 🚀 Quick start

```bash
git clone https://github.com/chetanyaajain/CarbonVerify.git
cd CarbonVerify
pip install -r requirements.txt     # Python 3.11, Java 17 for Spark
python serve.py                     # → http://127.0.0.1:8000   (REST docs at /docs)
```

The repo ships with the lakehouse, trained model, registry and ledger already built, so `serve.py` works straight away.
To rebuild everything from the raw CSVs:

```bash
python run_pipeline.py              # ~10 min: Spark ETL, registry, MLlib, training, scaling benchmark, verification
python run_pipeline.py --no-spark   # skip the slow Spark MLlib + benchmark stages
```

On Windows you can just double-click **`start.bat`**.

<details>
<summary><b>🪟 Windows notes</b></summary>

* Dependencies are pinned to long-established builds: with Smart App Control on, very new wheels (e.g. pandas 3.x, scikit-learn 1.9) can be blocked until they gain reputation.
* PySpark 3.5.3 needs **Java 11 or 17** on `PATH`.

</details>

## 🧪 Testing

```bash
pip install -r requirements-dev.txt
python -m pytest              # 154 tests, ~1 min   (or double-click run_tests.bat)
python -m pytest -m "not e2e" # skip the browser tests
```

<details>
<summary><b>What the 154 tests cover</b></summary>

| Suite | Tests | Covers |
|---|---|---|
| `test_core.py` | 18 | SNV/derivative features, bulk density & stock maths, credit waterfall, model interval ordering, held-out accuracy, applicability domain, duplicate detector (0 false positives / ≥ 27 of 30 copies caught), ledger tamper detection (edit, re-value, delete) |
| `test_verification.py` | 34 | All 11 scenarios get their expected verdict *for the right reason*, conservativeness invariants, determinism, edge cases (missing columns, one period, reversed years, unpaired design, no lab data, corrupt spectra) |
| `test_pipeline.py` | 10 | Bronze/silver/gold tables, aggregate consistency, 12/12 DQ rules, model metric thresholds, holdout integrity, Spark MLlib + scaling reports, Spark vs local predictions identical, ledger state |
| `test_api.py` | 50 | Every endpoint, prediction upload incl. wavelength resampling, project upload (honest → verified, tampered → flagged), persistence + re-verification, 400/404/422 errors, tamper demo |
| `test_ui_e2e.py` | 42 | Real Microsoft Edge via Playwright: every page renders with zero JS errors, map layers, Spectral Lab search + batch upload + CSV export, registry filters, all 11 reports, re-run → new ledger block → certificate, tamper demo, dark mode, no horizontal overflow at 390 px |

All write operations in tests run against temporary copies; the real registry and ledger are never modified.

</details>

## 📁 Project layout

<details>
<summary><b>Show the tree</b></summary>

```
carbonverify/      core library: features, model, carbon accounting, verification engine, ledger
pipeline/          spark_etl · build_registry · spark_ml · train · spark_batch_score · verify_registry
app/               FastAPI backend (main.py) + single-page web UI (static/)
data/raw/          original CSVs
data/lake/         bronze / silver / gold Parquet
data/registry/     simulated carbon projects + uploads
data/ledger.db     SHA-256 hash-chained audit ledger (SQLite)
models/            trained SOC ensemble (joblib)
reports/           model, Spark MLlib, scaling and pipeline reports (JSON)
tests/             154 tests (unit, verification, pipeline, API, browser e2e)
paper/             IEEE paper + figure generators
deliverables/      paper (PDF/DOCX), project summary, showcase video
video/             showcase video capture + render scripts and assets
scripts/           build_demo.py → builds the GitHub Pages demo into docs/
docs/              generated static demo (served by GitHub Pages)
```

</details>

<details>
<summary><b>🌐 How the live demo is built</b></summary>

GitHub Pages can only serve static files, so `scripts/build_demo.py`:

1. imports the real FastAPI app and calls every read-only endpoint in-process, saving each JSON response under `docs/api/`;
2. copies the web UI into `docs/`, makes all paths relative and swaps the API client for one that reads those snapshots;
3. shows a "run it locally" message for actions that need the Python model at request time (prediction, upload, re-verification).

The app source in `app/` is not modified. After re-running the pipeline, rebuild the demo with `python scripts/build_demo.py`.

</details>

## 📄 Paper & deliverables

* 📄 **IEEE-format paper**: [`CarbonVerify_IEEE_Paper_v2.pdf`](deliverables/CarbonVerify_IEEE_Paper_v2.pdf) ([DOCX](deliverables/CarbonVerify_IEEE_Paper_v2.docx)), generated by [`paper/build_paper.py`](paper/build_paper.py)
* 🗂️ **Project summary**: [`CarbonVerify_Project_Summary.pdf`](deliverables/CarbonVerify_Project_Summary.pdf)
* 🎬 **Showcase video**: [`CarbonVerify_Showcase.mp4`](deliverables/CarbonVerify_Showcase.mp4)

## ⚠️ Honest limitations

The Kaggle data has no carbon-credit records, so verification is evaluated on **simulated MRV scenarios** built from real, held-out spectra (paired re-measurement design). Bulk density is estimated with the Adams (1973) pedotransfer function. This is an **academic prototype**, not an accredited verification body.

## 🙏 Acknowledgements

Big Data Technology group project. Spectral data from the **Soil Spectroscopy for Global Good (SS4GG)** initiative, via Kaggle. Basemap tiles © Esri.
