"""CarbonVerify REST API + single-page web app."""
import io
import json
import re
from datetime import datetime, timezone
from functools import lru_cache

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from scipy.spatial import cKDTree

from carbonverify import ledger
from carbonverify.config import GOLD, LAKE, REGISTRY, REPORTS, ROOT
from carbonverify.data import load_curated
from carbonverify.features import SPECTRAL_COLS, WAVELENGTHS, meta_matrix, snv
from carbonverify.model import SOCModel
from carbonverify.verify import REQUIRED_COLS, haversine_km, to_json_safe, verify_project

STATIC = ROOT / "app" / "static"
USER_PROJECTS = REGISTRY / "user_projects.json"
USER_SUBS = REGISTRY / "user_submissions"
USER_SUBS.mkdir(exist_ok=True)

app = FastAPI(title="CarbonVerify API", version="1.0.0",
              description="Automated carbon-credit verification and soil organic carbon mapping")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

READABLE_COVARIATES = {
    "bioclim.var_chelsa.bio12_m_1km_s_1981_2010_go_epsg.4326_v20231002": "Annual precipitation",
    "bioclim.var_chelsa.bio2_m_1km_s_1981_2010_go_epsg.4326_v20231002": "Mean diurnal temperature range",
    "monthly.evi_mod13q1.v061.m07_p50_1km_s_2000_2021_go_epsg.4326_v20231002": "July vegetation index (EVI)",
    "slope_merit.dem_m_250m_s0..0cm_2017_2017_go_epsg.4326_v20231002": "Terrain slope",
    "lcv_globalcropland_bowen.et.al_p_1km_s0..0cm_{year}_v0.1": "Cropland probability",
    "lcv.forest_hilda_dv1_1km_s0..0cm_{year}_v0.1": "Forest cover",
    "bare.surface_landsat.frequency_m_250m_s0..0cm_1990_2020_go_epsg.4326_v20231002": "Bare-surface frequency",
    "snow.prob_esacci.m01_p90_500m_s_2000_2012_go_epsg.4326_v20231002": "January snow probability",
}


def J(obj):
    return JSONResponse(to_json_safe(obj))


# ------------------------------------------------------------------ cached loaders
@lru_cache(maxsize=1)
def model():
    return SOCModel.load()


@lru_cache(maxsize=1)
def curated():
    return load_curated().set_index("sample_id", drop=False)


@lru_cache(maxsize=1)
def oof():
    df = pd.read_parquet(GOLD / "predictions_oof.parquet")
    hold = set(json.loads((REGISTRY / "holdout_ids.json").read_text())) if (REGISTRY / "holdout_ids.json").exists() else set()
    df["holdout"] = df.sample_id.isin(hold)
    return df


@lru_cache(maxsize=None)
def report(name):
    p = REPORTS / name
    return json.loads(p.read_text()) if p.exists() else None


@lru_cache(maxsize=None)
def gold(name):
    return pd.read_parquet(GOLD / f"{name}.parquet")


def projects():
    base = json.loads((REGISTRY / "projects.json").read_text())
    user = json.loads(USER_PROJECTS.read_text()) if USER_PROJECTS.exists() else []
    return base + user


def project(pid):
    p = next((p for p in projects() if p["project_id"] == pid), None)
    if not p:
        raise HTTPException(404, f"Unknown project {pid}")
    return p


@lru_cache(maxsize=1)
def base_submissions():
    return pd.read_parquet(REGISTRY / "submissions.parquet")


def submission(pid):
    user = USER_SUBS / f"{pid}.parquet"
    if user.exists():
        return pd.read_parquet(user)
    s = base_submissions()
    return s[s.project_id == pid].reset_index(drop=True)


def summarize(rep):
    a = rep.get("accounting") or {}
    return {"verdict": rep["verdict"], "risk_score": rep["risk_score"], "issuable_tco2e": rep["issuable_tco2e"],
            "verifiable_tco2e": a.get("verifiable_tco2e"), "delta_tc_ha": a.get("delta_tc_ha"),
            "checks_failed": sum(c["status"] == "fail" for c in rep["checks"]),
            "checks_warned": sum(c["status"] == "warn" for c in rep["checks"]),
            "verified_at": rep["verified_at"], "ledger_idx": rep.get("ledger", {}).get("idx"),
            "reasons": rep["reasons"]}


def registry_rows():
    rows = []
    for p in projects():
        rep = ledger.latest_for_project(p["project_id"])
        rows.append({**p, "latest": summarize(rep) if rep else None})
    return rows


# ------------------------------------------------------------------ pages
@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


# ------------------------------------------------------------------ overview
@app.get("/api/overview")
def overview():
    df = curated()
    mr = report("model_report.json")
    prod = {r["scheme"]: r for r in mr["leaderboard"] if r.get("production")}
    rows = registry_rows()
    latest = [r["latest"] for r in rows if r["latest"]]
    verdicts = {v: sum(1 for l in latest if l["verdict"] == v) for v in ("VERIFIED", "ADJUSTED", "FLAGGED", "REJECTED")}
    claimed = sum(r["claimed_credits_tco2e"] for r in rows if r["latest"])
    issuable = sum(l["issuable_tco2e"] for l in latest)
    edges = [0, 0.5, 1, 1.5, 2, 3, 4, 6, 10, 100]
    hist = np.histogram(df.soc_pct, bins=edges)[0]
    labels = ["0-0.5", "0.5-1", "1-1.5", "1.5-2", "2-3", "3-4", "4-6", "6-10", ">10"]
    manifest = report("pipeline_manifest.json") or {}
    dq = manifest.get("data_quality", [])
    return J({
        "kpis": {
            "samples": len(df), "bands": len(SPECTRAL_COLS), "covariates": mr["n_covariates"],
            "years": [int(df.year.min()), int(df.year.max())],
            "mean_soc": float(df.soc_pct.mean()), "median_soc": float(df.soc_pct.median()),
            "r2_random": prod["random"]["r2"], "r2_spatial": prod["spatial"]["r2"],
            "rpiq": prod["random"]["rpiq"], "rmse_pct": prod["random"]["rmse_pct"],
            "coverage": mr["conformal"]["coverage_holdout"],
            "projects": len(rows), "claimed_tco2e": claimed, "issuable_tco2e": issuable,
            "prevented_tco2e": claimed - issuable, "verdicts": verdicts,
            "dq_rules": len(dq), "dq_passed": sum(d["failed"] == 0 for d in dq),
            "lake_tables": sum(1 for _ in LAKE.rglob("*.parquet")),
        },
        "soc_hist": [{"bin": l, "n": int(n)} for l, n in zip(labels, hist)],
        "by_depth": gold("soc_by_depth").sort_values("depth_class", key=lambda s: s.map(
            {"Topsoil 0-30 cm": 0, "Subsoil 30-100 cm": 1, "Deep >100 cm": 2})).to_dict("records"),
        "by_year": gold("soc_by_year").to_dict("records"),
        "projects": [{"project_id": r["project_id"], "name": r["name"], "verdict": r["latest"]["verdict"],
                      "claimed": r["claimed_credits_tco2e"], "issuable": r["latest"]["issuable_tco2e"]}
                     for r in rows if r["latest"]],
    })


# ------------------------------------------------------------------ samples & map
@app.get("/api/samples")
def samples():
    d = oof()
    cols = ["sample_id", "lat", "lon", "year", "depth_upper", "depth_lower", "depth_class", "soc_pct",
            "oof_soc", "oof_lo", "oof_hi", "in_domain", "holdout"]
    out = d[cols].copy()
    for c in ("lat", "lon"):
        out[c] = out[c].round(4)
    for c in ("soc_pct", "oof_soc", "oof_lo", "oof_hi"):
        out[c] = out[c].round(3)
    return J({"columns": cols, "rows": out.values.tolist()})


@app.get("/api/samples/{sid}")
def sample(sid: str):
    df = curated()
    if sid not in df.index:
        raise HTTPException(404, "Unknown sample")
    row = df.loc[[sid]]
    X = row[SPECTRAL_COLS].to_numpy(float)
    pred = model().predict(X, meta_matrix(row))
    o = oof().set_index("sample_id").loc[sid]
    covs = []
    for col, label in READABLE_COVARIATES.items():
        if col in df.columns:
            v = float(row[col].iloc[0])
            covs.append({"name": label, "value": v, "percentile": float((df[col] < v).mean() * 100)})
    r = row.iloc[0]
    return J({
        "sample_id": sid, "lat": r.lat, "lon": r.lon, "year": int(r.year),
        "depth_upper": r.depth_upper, "depth_lower": r.depth_lower, "depth_class": r.depth_class,
        "soc_pct": r.soc_pct, "holdout": bool(o.holdout),
        "spectrum": X[0].round(5).tolist(), "snv": snv(X)[0].round(4).tolist(),
        "wavelengths": WAVELENGTHS.tolist(),
        "prediction": {k: float(v[0]) for k, v in pred.items()},
        "oof": {"soc": float(o.oof_soc), "lo": float(o.oof_lo), "hi": float(o.oof_hi)},
        "covariates": covs,
    })


@lru_cache(maxsize=16)
def _surface(depth, metric, res=0.5, max_km=130):
    d = oof()
    if depth != "all":
        d = d[d.depth_class == depth]
    vals = {"observed": np.log1p(d.soc_pct), "predicted": np.log1p(d.oof_soc),
            "uncertainty": d.oof_hi - d.oof_lo}[metric].to_numpy()
    lat, lon = np.radians(d.lat.to_numpy()), np.radians(d.lon.to_numpy())
    xyz = np.column_stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
    tree = cKDTree(xyz)
    glat, glon = np.meshgrid(np.arange(24.25, 71, res), np.arange(-167.75, -66, res), indexing="ij")
    gl, gn = np.radians(glat.ravel()), np.radians(glon.ravel())
    gxyz = np.column_stack([np.cos(gl) * np.cos(gn), np.cos(gl) * np.sin(gn), np.sin(gl)])
    k = min(10, len(vals))
    dist, idx = tree.query(gxyz, k=k)
    km = dist * 6371
    mask = km[:, 0] < max_km
    w = 1 / np.maximum(km[mask], 5) ** 2
    est = (w * vals[idx[mask]]).sum(1) / w.sum(1)
    if metric != "uncertainty":
        est = np.expm1(est)
    return {"res": res, "cells": np.column_stack([glat.ravel()[mask], glon.ravel()[mask], est.round(3)]).tolist(),
            "metric": metric, "depth": depth}


@app.get("/api/map/surface")
def surface(depth: str = "Topsoil 0-30 cm", metric: str = "observed"):
    if metric not in ("observed", "predicted", "uncertainty"):
        raise HTTPException(400, "metric must be observed|predicted|uncertainty")
    return J(_surface(depth, metric))


# ------------------------------------------------------------------ spectral lab
@app.get("/api/spectral")
def spectral():
    sig = gold("spectral_signatures")
    order = ["Low <1%", "Moderate 1-2%", "High 2-4%", "Very high >4%"]
    sig = sig.set_index("soc_class").loc[[o for o in order if o in set(sig.soc_class)]]
    mr = report("model_report.json")
    band = gold("band_correlations")
    return J({
        "wavelengths": WAVELENGTHS.tolist(),
        "signatures": [{"class": c, "n": int(sig.loc[c, "n"]), "mean": sig.loc[c, SPECTRAL_COLS].astype(float).round(5).tolist()}
                       for c in sig.index],
        "vip": mr["vip"]["vip"], "band_r": band.r.round(4).tolist(),
        "absorption_features": [
            {"nm": 1414, "label": "O-H (clay lattice / water)"}, {"nm": 1730, "label": "C-H organic (1st overtone)"},
            {"nm": 1915, "label": "H-O-H water"}, {"nm": 2206, "label": "Al-OH (clay minerals)"},
            {"nm": 2310, "label": "C-H organic / carbonate"}, {"nm": 2345, "label": "Carbonate C-O"},
        ],
    })


def _normalize_spectral_columns(df):
    """Accept '1350', '1350.0', 'nm_1350', 'X1350' ... and resample other grids onto 1350-2550/2nm."""
    found = {}
    for c in df.columns:
        m = re.fullmatch(r"[A-Za-z_]*?(\d{3,4}(?:\.\d+)?)(?:nm)?", str(c).strip())
        if m:
            wl = float(m.group(1))
            if 300 <= wl <= 3000:
                found[c] = wl
    if not found:
        raise HTTPException(400, "No wavelength columns found (expected headers like 1350, 1352, ..., 2550).")
    cols = sorted(found, key=found.get)
    wls = np.array([found[c] for c in cols])
    if wls.min() > WAVELENGTHS.min() + 4 or wls.max() < WAVELENGTHS.max() - 4:
        raise HTTPException(400, f"Spectra must cover 1350-2550 nm (got {wls.min():.0f}-{wls.max():.0f} nm).")
    X = df[cols].apply(pd.to_numeric, errors="coerce").to_numpy(float)
    if len(wls) == len(WAVELENGTHS) and np.allclose(wls, WAVELENGTHS):
        Xg = X
    else:
        Xg = np.vstack([np.interp(WAVELENGTHS, wls, row) for row in X])
    rest = df.drop(columns=cols)
    spec = pd.DataFrame(Xg, columns=SPECTRAL_COLS, index=df.index)
    return pd.concat([rest, spec], axis=1), len(wls) != len(WAVELENGTHS)


def _read_csv(upload: UploadFile):
    raw = upload.file.read()
    if len(raw) > 50_000_000:
        raise HTTPException(413, "File too large (50 MB max)")
    try:
        return pd.read_csv(io.BytesIO(raw))
    except Exception as e:
        raise HTTPException(400, f"Could not parse CSV: {e}")


@app.post("/api/predict")
def predict(file: UploadFile = File(...)):
    df = _read_csv(file)
    df, resampled = _normalize_spectral_columns(df)
    if len(df) > 20000:
        raise HTTPException(400, "Max 20,000 spectra per request - use the Spark batch scorer for more.")
    defaults = {"depth_upper": 0, "depth_lower": 30, "lat": 39.0, "lon": -96.0, "year": 2015}
    filled = [k for k in defaults if k not in df.columns]
    for k, v in defaults.items():
        if k not in df.columns:
            df[k] = v
    if "sample_id" not in df.columns:
        df["sample_id"] = [f"S{i+1:04d}" for i in range(len(df))]
    X = df[SPECTRAL_COLS].to_numpy(float)
    ok = np.isfinite(X).all(1)
    pred = model().predict(np.nan_to_num(X), meta_matrix(df))
    lab = next((c for c in ("lab_soc_pct", "soc_pct", "reported_soc_pct") if c in df.columns), None)
    rows = []
    for i in range(len(df)):
        rows.append({"sample_id": str(df.sample_id.iloc[i]), "soc_pct": pred["soc_pct"][i],
                     "soc_lo": pred["soc_lo"][i], "soc_hi": pred["soc_hi"][i],
                     "soc_pls": pred["soc_pls"][i], "soc_gbm": pred["soc_gbm"][i],
                     "in_domain": bool(pred["in_domain"][i] and ok[i]), "valid": bool(ok[i]),
                     "t2_ratio": pred["t2_ratio"][i], "q_ratio": pred["q_ratio"][i],
                     "lab_soc_pct": None if lab is None else float(df[lab].iloc[i])})
    return J({"n": len(rows), "resampled": resampled, "defaults_used": filled, "rows": rows,
              "spectra": X[:50].round(4).tolist(), "wavelengths": WAVELENGTHS.tolist()})


# ------------------------------------------------------------------ model lab
@app.get("/api/model")
def model_info():
    mr = report("model_report.json")
    d = oof()
    return J({**mr,
              "spark_mllib": report("spark_ml.json"),
              "scatter": d[["sample_id", "y_log", "oof_log", "soc_pct", "oof_soc", "depth_class", "in_domain"]]
              .round(4).values.tolist(),
              "pca": d[["pc1", "pc2", "soc_pct", "in_domain"]].round(4).values.tolist()})


# ------------------------------------------------------------------ pipeline
@app.get("/api/pipeline")
def pipeline_info():
    inv = []
    for p in sorted(LAKE.rglob("*.parquet")):
        meta = pq.ParquetFile(p).metadata
        inv.append({"layer": p.parent.name, "table": p.stem, "rows": meta.num_rows, "columns": meta.num_columns,
                    "bytes": p.stat().st_size})
    return J({"manifest": report("pipeline_manifest.json"), "lake": inv,
              "scaling": report("scaling_benchmark.json"), "timings": report("pipeline_timings.json"),
              "spark_ml": report("spark_ml.json")})


# ------------------------------------------------------------------ registry & verification
@app.get("/api/projects")
def list_projects():
    rows = registry_rows()
    return J([{k: v for k, v in r.items() if k != "scenario_truth"} | {"has_truth": "scenario_truth" in r}
              for r in rows])


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    p = project(pid)
    rep = ledger.latest_for_project(pid)
    hist = [e for e in ledger.entries() if e["project_id"] == pid]
    return J({"project": p, "report": rep, "history": hist})


@app.post("/api/projects/{pid}/verify")
def reverify(pid: str):
    p = project(pid)
    rep = verify_project(p, submission(pid), model())
    blk = ledger.append(rep)
    rep["ledger"] = blk
    return J(rep)


@app.post("/api/verify/upload")
def upload_verification(
    file: UploadFile = File(...), name: str = Form(...), developer: str = Form("Independent developer"),
    practice: str = Form("Improved agricultural land management"), area_ha: float = Form(...),
    baseline_year: int = Form(...), monitoring_year: int = Form(...), claimed_credits_tco2e: float = Form(...),
    radius_km: float = Form(0), buffer_pct: float = Form(20), leakage_pct: float = Form(5),
):
    df = _read_csv(file)
    df, _ = _normalize_spectral_columns(df)
    df.columns = [c.strip() for c in df.columns]
    if "period" not in df.columns:
        raise HTTPException(400, "CSV needs a 'period' column with values 'baseline' / 'monitoring'.")
    if "sample_id" not in df.columns:
        df["sample_id"] = [f"U{i+1:04d}" for i in range(len(df))]
    df["sample_id"] = df["sample_id"].astype(str)
    if "year" not in df.columns:
        df["year"] = np.where(df.period.str.lower() == "baseline", baseline_year, monitoring_year)
    for c in ("lat", "lon", "depth_upper", "depth_lower"):
        if c not in df.columns:
            raise HTTPException(400, f"CSV is missing required column '{c}'.")
    center = [float(df.lat.mean()), float(df.lon.mean())]
    if radius_km <= 0:
        radius_km = float(np.ceil(haversine_km(df.lat.values, df.lon.values, *center).max() * 1.1 / 5) * 5 or 5)
    existing = json.loads(USER_PROJECTS.read_text()) if USER_PROJECTS.exists() else []
    pid = f"USR-{datetime.now(timezone.utc):%Y%m%d}-{len(existing) + 1:03d}"
    from pipeline.build_registry import region_name
    p = {"project_id": pid, "name": name, "developer": developer, "practice": practice,
         "region": region_name(*center), "methodology": "VM0042-aligned measure & re-measure",
         "center": [round(center[0], 4), round(center[1], 4)], "radius_km": radius_km, "area_ha": area_ha,
         "baseline_year": baseline_year, "monitoring_year": monitoring_year,
         "claimed_credits_tco2e": claimed_credits_tco2e, "buffer_pct": buffer_pct, "leakage_pct": leakage_pct,
         "n_samples": int(len(df)), "submitted": f"{datetime.now(timezone.utc):%Y-%m-%d}", "source": "uploaded"}
    rep = verify_project(p, df, model())
    blk = ledger.append(rep)
    keep = [c for c in REQUIRED_COLS + ["year", "reported_soc_pct", "pair_id"] if c in df.columns]
    df[keep].to_parquet(USER_SUBS / f"{pid}.parquet", index=False)
    USER_PROJECTS.write_text(json.dumps(existing + [p], indent=2))
    rep["ledger"] = blk
    return J(rep)


@app.get("/api/templates/{name}")
def template(name: str):
    if name == "prediction.csv":
        d = curated().sample(15, random_state=11)
        out = d[["sample_id", "depth_upper", "depth_lower", "lat", "lon", "year"]].copy()
        out["lab_soc_pct"] = d.soc_pct.round(3)
        out = pd.concat([out, d[SPECTRAL_COLS]], axis=1)
    elif name in ("demo-honest-project.csv", "demo-suspicious-project.csv"):
        pid = "CV-2024-011" if "honest" in name else "CV-2024-007"
        out = submission(pid).drop(columns=["project_id", "source_sample_id"], errors="ignore")
    else:
        raise HTTPException(404, "Unknown template")
    buf = io.StringIO()
    out.to_csv(buf, index=False)
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ------------------------------------------------------------------ ledger
@app.get("/api/ledger")
def get_ledger():
    return J({"entries": ledger.entries(), "integrity": ledger.verify_chain()})


@app.get("/api/ledger/{idx}")
def get_block(idx: int):
    rep = ledger.get_report(idx)
    if not rep:
        raise HTTPException(404, "Unknown block")
    return J(rep)


@app.post("/api/ledger/tamper-demo")
def tamper_demo():
    """Prove tamper-evidence without touching the real ledger: copy it, edit one record, re-check."""
    import shutil
    import tempfile
    from pathlib import Path
    from carbonverify import config
    tmp = Path(tempfile.mkdtemp()) / "ledger_copy.db"
    shutil.copy(config.LEDGER_DB, tmp)
    import sqlite3
    with sqlite3.connect(tmp) as c:
        row = c.execute("SELECT idx, report_json FROM ledger ORDER BY idx LIMIT 1 OFFSET 2").fetchone()
        if not row:
            raise HTTPException(400, "Need at least 3 blocks")
        rep = json.loads(row[1])
        before = rep["issuable_tco2e"]
        rep["issuable_tco2e"] = before + 50000
        c.execute("UPDATE ledger SET report_json=? WHERE idx=?", (json.dumps(rep), row[0]))
    result = ledger.verify_chain(tmp)
    return J({"tampered_block": row[0], "change": f"issuable_tco2e {before:,.0f} -> {before + 50000:,.0f}",
              "result": result, "real_ledger": ledger.verify_chain()})
