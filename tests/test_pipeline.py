"""Pipeline outputs: lakehouse tables, data quality, model report, Spark benchmarks, ledger state."""
import json

import pandas as pd
import pyarrow.parquet as pq
import pytest

from carbonverify import config, ledger
from conftest import EXPECTED_VERDICTS

GOLD_TABLES = {"soc_by_depth", "soc_by_year", "soc_grid", "spectral_signatures", "covariate_correlations",
               "band_correlations", "cell_hotspots", "predictions_oof", "spark_predictions"}


def report(name):
    return json.loads((config.REPORTS / name).read_text())


def test_lakehouse_layers_exist():
    assert {p.stem for p in config.BRONZE.glob("*.parquet")} == {"nir_spectra", "geo_covariates"}
    assert {p.stem for p in config.SILVER.glob("*.parquet")} == {"soil_samples"}
    assert GOLD_TABLES <= {p.stem for p in config.GOLD.glob("*.parquet")}


def test_bronze_preserves_raw_rows_and_adds_lineage():
    raw = pd.read_csv(config.RAW_SPECTRA, usecols=["sample_id"])
    b = pq.read_table(config.BRONZE / "nir_spectra.parquet").to_pandas()
    assert len(b) == len(raw) and {"_source", "_ingested_at"} <= set(b.columns)


def test_silver_is_clean_and_complete(curated):
    assert len(curated) == 1202 and curated.sample_id.is_unique
    assert curated[["soc_pct", "lat", "lon", "depth_upper", "depth_lower"]].notna().all().all()
    assert (curated.depth_upper < curated.depth_lower).all()
    assert set(curated.depth_class) == {"Topsoil 0-30 cm", "Subsoil 30-100 cm", "Deep >100 cm"}


def test_gold_aggregates_are_consistent(curated):
    by_depth = pd.read_parquet(config.GOLD / "soc_by_depth.parquet")
    assert by_depth.n.sum() == len(curated)
    by_year = pd.read_parquet(config.GOLD / "soc_by_year.parquet")
    assert by_year.n.sum() == len(curated)
    grid = pd.read_parquet(config.GOLD / "soc_grid.parquet")
    assert grid.n.sum() == len(curated)
    top = curated[curated.depth_class == "Topsoil 0-30 cm"].soc_pct.mean()
    assert by_depth.set_index("depth_class").loc["Topsoil 0-30 cm", "mean_soc"] == pytest.approx(top)
    sig = pd.read_parquet(config.GOLD / "spectral_signatures.parquet")
    assert sig.n.sum() == len(curated)


def test_data_quality_gate_passed():
    dq = report("pipeline_manifest.json")["data_quality"]
    assert len(dq) == 12 and all(r["failed"] == 0 for r in dq)


def test_model_report_metrics():
    m = report("model_report.json")
    prod = {r["scheme"]: r for r in m["leaderboard"] if r.get("production")}
    assert prod["random"]["r2"] > 0.75 and prod["spatial"]["r2"] > 0.6
    assert prod["random"]["rpiq"] > 2.5 and abs(prod["random"]["bias"]) < 0.02
    assert 0.85 <= m["conformal"]["coverage_holdout"] <= 0.95
    geo = next(r for r in m["leaderboard"] if r["model"].startswith("LightGBM (geo") and r["scheme"] == "random")
    assert prod["random"]["r2"] > geo["r2"] + 0.15          # spectra must clearly beat remote sensing


def test_holdout_samples_excluded_from_final_fit():
    m = report("model_report.json")
    hold = json.loads((config.REGISTRY / "holdout_ids.json").read_text())
    assert m["n_holdout_mrv"] == len(hold) and m["n_final_fit"] == m["n_samples"] - len(hold)
    subs = pd.read_parquet(config.REGISTRY / "submissions.parquet")
    assert set(subs.source_sample_id) == set(hold)


def test_spark_mllib_and_scaling_reports():
    sm = report("spark_ml.json")
    assert len(sm["results"]) == 2 and all(0.5 < r["r2"] < 0.9 for r in sm["results"])
    bench = report("scaling_benchmark.json")["benchmark"]
    assert [b["replicas"] for b in bench] == [1, 4, 16, 64]
    assert bench[-1]["rows"] == 64 * 1202
    assert bench[-1]["rows_per_sec"] > 5 * bench[0]["rows_per_sec"]   # distributed throughput scales


def test_spark_and_local_scoring_agree():
    sp = pd.read_parquet(config.GOLD / "spark_predictions.parquet").set_index("sample_id")
    assert len(sp) == 1202
    from carbonverify.features import SPECTRAL_COLS, meta_matrix
    from carbonverify.model import SOCModel
    from carbonverify.data import load_curated
    d = load_curated().sample(40, random_state=3)
    p = SOCModel.load().predict(d[SPECTRAL_COLS].to_numpy(), meta_matrix(d))["soc_pct"]
    assert sp.loc[d.sample_id, "soc_pred"].to_numpy() == pytest.approx(p, rel=1e-6)


def test_ledger_contains_one_valid_block_per_project():
    st = ledger.verify_chain()
    assert st["valid"]
    latest = {}
    for e in sorted(ledger.entries(), key=lambda e: e["idx"]):
        latest[e["project_id"]] = e["verdict"]
    for pid, v in EXPECTED_VERDICTS.items():
        assert latest[pid] == v
