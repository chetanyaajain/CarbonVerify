"""Unit tests: spectral features, carbon accounting, the model, fraud detection and the ledger."""
import json
import sqlite3

import numpy as np
import pytest

from carbonverify import ledger
from carbonverify.carbon import bulk_density, net_credits, soc_stock, to_co2e
from carbonverify.features import (N_BANDS, SPECTRAL_COLS, WAVELENGTHS, meta_matrix, sg_derivative, snv,
                                   spectral_quality, tree_features)
from carbonverify.verify import find_duplicates, report_hash
from pipeline.build_registry import foreign_instrument


# ------------------------------------------------------------------ features
def test_wavelength_grid():
    assert N_BANDS == 601 and WAVELENGTHS[0] == 1350 and WAVELENGTHS[-1] == 2550
    assert SPECTRAL_COLS[:2] == ["1350", "1352"]


def test_snv_normalises_rows_and_survives_flat_spectra():
    X = np.vstack([np.linspace(0.2, 0.6, N_BANDS), np.full(N_BANDS, 0.3)])
    Z = snv(X)
    assert np.allclose(Z[0].mean(), 0) and np.allclose(Z[0].std(), 1)
    assert np.isfinite(Z[1]).all()                       # constant row must not divide by zero


def test_snv_removes_scatter_effects(curated):
    X = curated[SPECTRAL_COLS].to_numpy()[:5]
    assert np.allclose(snv(X), snv(X * 1.3 + 0.05))        # multiplicative + additive invariance


def test_derivative_and_tree_features_shapes(curated):
    X = curated[SPECTRAL_COLS].to_numpy()[:4]
    assert sg_derivative(X).shape == X.shape
    T = tree_features(X, meta_matrix(curated.iloc[:4]))
    assert T.shape == (4, len(range(0, N_BANDS, 4)) + 2)


def test_spectral_quality_flags_bad_rows(curated):
    X = curated[SPECTRAL_COLS].to_numpy()[:3].copy()
    X[1, 10] = np.nan
    X[2] = 0.4
    q = spectral_quality(X)
    assert q["finite"].tolist() == [True, False, True]
    assert q["flat"].tolist() == [False, False, True]


# ------------------------------------------------------------------ carbon accounting
def test_bulk_density_is_physical_and_decreases_with_soc():
    bd = bulk_density([0, 1, 2, 5, 10])
    assert bd[0] == pytest.approx(1.64)
    assert np.all(np.diff(bd) < 0) and bd.min() > 0.8


def test_soc_stock_formula():
    # 2 % SOC x BD x 30 cm  (t C / ha)
    assert soc_stock(2.0, 30, bd=1.4) == pytest.approx(84.0)
    assert soc_stock(2.0, 30, bd=1.4, coarse_frac=0.25) == pytest.approx(63.0)
    assert to_co2e(12) == pytest.approx(44)


def test_net_credits_waterfall():
    c = net_credits(5.0, 1000, buffer_pct=20, leakage_pct=5)
    gross = 5 * 1000 * 44 / 12
    assert c["gross_tco2e"] == pytest.approx(gross)
    assert c["net_tco2e"] == pytest.approx(gross * 0.95 * 0.80)
    assert c["gross_tco2e"] == pytest.approx(c["net_tco2e"] + c["buffer_tco2e"] + c["leakage_tco2e"])
    assert net_credits(-3.0, 1000, 20, 5)["net_tco2e"] == 0     # a loss never yields credits


# ------------------------------------------------------------------ model
def test_model_predictions_are_ordered_and_finite(model, curated):
    d = curated.sample(50, random_state=1)
    p = model.predict(d[SPECTRAL_COLS].to_numpy(), meta_matrix(d))
    for k in ("soc_pct", "soc_lo", "soc_hi"):
        assert np.isfinite(p[k]).all() and (p[k] >= 0).all()
    assert np.all(p["soc_lo"] <= p["soc_pct"]) and np.all(p["soc_pct"] <= p["soc_hi"])
    assert 0 <= model.weight <= 1


def test_model_accuracy_on_heldout_registry_samples(model, curated):
    """Holdout samples were never used in the final fit - accuracy there is an honest check."""
    hold = json.loads((__import__("carbonverify.config", fromlist=["x"]).REGISTRY / "holdout_ids.json").read_text())
    d = curated[curated.sample_id.isin(hold)]
    p = model.predict(d[SPECTRAL_COLS].to_numpy(), meta_matrix(d))
    y, yhat = np.log1p(d.soc_pct.to_numpy()), np.log1p(p["soc_pct"])
    r2 = 1 - ((y - yhat) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    coverage = np.mean((d.soc_pct.to_numpy() >= p["soc_lo"]) & (d.soc_pct.to_numpy() <= p["soc_hi"]))
    assert r2 > 0.6, r2
    assert 0.80 <= coverage <= 0.98, coverage


def test_applicability_domain(model, curated):
    X = curated[SPECTRAL_COLS].to_numpy()
    assert model.ad.score(snv(X))["in_domain"].mean() > 0.97
    assert model.ad.score(snv(foreign_instrument(X[:40])))["in_domain"].mean() < 0.2


# ------------------------------------------------------------------ fraud detection
def test_duplicate_detector_has_no_false_positives_on_library(curated):
    assert find_duplicates(curated[SPECTRAL_COLS].to_numpy(), curated.sample_id.tolist()) == []


def test_duplicate_detector_catches_disguised_copies(curated):
    rng = np.random.default_rng(0)
    X = curated[SPECTRAL_COLS].to_numpy()[:30]
    copies = X * rng.uniform(0.97, 1.03, (30, 1)) + rng.uniform(-0.02, 0.02, (30, 1)) + rng.normal(0, 3e-4, X.shape)
    pairs = find_duplicates(np.vstack([X, copies]), list(range(60)))
    caught = {i for i, j, _ in pairs if j == i + 30}
    assert len(caught) >= 27


# ------------------------------------------------------------------ ledger
def _fake_report(pid, issuable=100.0):
    rep = {"project": {"project_id": pid, "name": pid, "claimed_credits_tco2e": 200.0}, "verdict": "ADJUSTED",
           "issuable_tco2e": issuable, "risk_score": 10, "checks": [], "accounting": None, "samples": []}
    rep["report_hash"] = report_hash(rep)
    return rep


@pytest.fixture
def fresh_ledger(monkeypatch, tmp_path):
    monkeypatch.setattr(ledger, "LEDGER_DB", tmp_path / "l.db")
    for i in range(4):
        ledger.append(_fake_report(f"P{i}", 100.0 + i))
    return tmp_path / "l.db"


def test_ledger_chain_valid_and_linked(fresh_ledger):
    st = ledger.verify_chain()
    assert st["valid"] and st["blocks"] == 4
    e = sorted(ledger.entries(), key=lambda x: x["idx"])
    assert e[0]["prev_hash"] == ledger.GENESIS
    assert all(e[i]["prev_hash"] == e[i - 1]["block_hash"] for i in range(1, 4))


@pytest.mark.parametrize("attack,reason", [
    ("UPDATE ledger SET report_json = replace(report_json, '101.0', '999.0') WHERE idx = 1", "report content altered"),
    ("UPDATE ledger SET issuable_tco2e = 5000 WHERE idx = 2", "block hash mismatch"),
    ("DELETE FROM ledger WHERE idx = 1", "chain link broken"),
])
def test_ledger_detects_tampering(fresh_ledger, attack, reason):
    with sqlite3.connect(fresh_ledger) as c:
        c.execute(attack)
    st = ledger.verify_chain()
    assert not st["valid"] and st["reason"] == reason


def test_report_hash_is_deterministic_and_content_sensitive():
    a, b = _fake_report("X"), _fake_report("X")
    assert a["report_hash"] == b["report_hash"]
    assert _fake_report("X", 100.01)["report_hash"] != a["report_hash"]
