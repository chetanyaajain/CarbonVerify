"""Verification engine: the 11 registry scenarios, edge cases and invariants."""
import numpy as np
import pytest

from carbonverify.features import SPECTRAL_COLS
from carbonverify.verify import verify_project
from conftest import EXPECTED_VERDICTS


def run(projects, submission, model, pid, df=None, **overrides):
    p = {**projects[pid], **overrides}
    return verify_project(p, submission(pid) if df is None else df, model)


def status(rep, cid):
    return next(c["status"] for c in rep["checks"] if c["id"] == cid)


# ------------------------------------------------------------------ scenario regression
@pytest.mark.parametrize("pid,expected", sorted(EXPECTED_VERDICTS.items()))
def test_scenario_verdicts_match_ground_truth(projects, submission, model, pid, expected):
    rep = run(projects, submission, model, pid)
    assert rep["verdict"] == expected, (pid, rep["verdict"], rep["reasons"])


def test_honest_projects_use_audited_lab_basis(projects, submission, model):
    for pid in ("CV-2024-001", "CV-2024-002", "CV-2024-003", "CV-2024-011"):
        rep = run(projects, submission, model, pid)
        a = rep["accounting"]
        assert a["basis"].startswith("lab") and a["design"] == "paired" and a["n_pairs"] == 20
        assert rep["issuable_tco2e"] == pytest.approx(projects[pid]["claimed_credits_tco2e"])
        assert all(c["status"] == "pass" for c in rep["checks"])


def test_each_fraud_is_caught_by_the_right_check(projects, submission, model):
    rep = run(projects, submission, model, "CV-2024-006")            # recycled spectra
    assert status(rep, "C03") == "fail"
    rep = run(projects, submission, model, "CV-2024-007")            # tampered lab values
    assert status(rep, "C08") == "fail" and rep["accounting"]["basis"].startswith("spectral")
    rep = run(projects, submission, model, "CV-2024-010")            # foreign instrument
    assert status(rep, "C06") == "fail"
    rep = run(projects, submission, model, "CV-2024-005")            # 3x over-claim + outside samples
    assert status(rep, "C11") == "fail" and status(rep, "C04") in ("warn", "fail")
    rep = run(projects, submission, model, "CV-2024-008")            # no real change
    assert rep["accounting"]["verifiable_tco2e"] == 0
    rep = run(projects, submission, model, "CV-2024-009")            # too few samples, short period
    assert status(rep, "C07") != "pass" and status(rep, "C05") == "warn"


def test_adjusted_project_is_capped_at_verifiable(projects, submission, model):
    rep = run(projects, submission, model, "CV-2024-004")
    a = rep["accounting"]
    assert rep["issuable_tco2e"] == pytest.approx(a["verifiable_tco2e"])
    assert rep["issuable_tco2e"] < projects["CV-2024-004"]["claimed_credits_tco2e"]


# ------------------------------------------------------------------ invariants
@pytest.mark.parametrize("pid", sorted(EXPECTED_VERDICTS))
def test_conservativeness_invariants(projects, submission, model, pid):
    rep = run(projects, submission, model, pid)
    a = rep["accounting"]
    claimed = projects[pid]["claimed_credits_tco2e"]
    assert 0 <= rep["issuable_tco2e"] <= claimed + 1e-6
    assert 0 <= rep["risk_score"] <= 100
    assert len(rep["checks"]) == 11 and len(rep["report_hash"]) == 64
    if a and a["verifiable_tco2e"] > 0:
        assert rep["issuable_tco2e"] <= a["verifiable_tco2e"] + 1e-6
        assert a["lcb_tc_ha"] <= a["delta_tc_ha"]
        assert a["verifiable_tco2e"] <= a["potential_tco2e"]


def test_larger_buffer_never_increases_credits(projects, submission, model):
    lo = run(projects, submission, model, "CV-2024-003", buffer_pct=10)["accounting"]["verifiable_tco2e"]
    hi = run(projects, submission, model, "CV-2024-003", buffer_pct=40)["accounting"]["verifiable_tco2e"]
    assert hi < lo and hi == pytest.approx(lo * 0.6 / 0.9)


def test_verification_is_deterministic(projects, submission, model):
    a = run(projects, submission, model, "CV-2024-002")
    b = run(projects, submission, model, "CV-2024-002")
    assert a["accounting"] == b["accounting"] and a["verdict"] == b["verdict"]


# ------------------------------------------------------------------ edge cases
def test_missing_columns_rejected(projects, submission, model):
    df = submission("CV-2024-001").drop(columns=SPECTRAL_COLS[:10])
    rep = run(projects, submission, model, "CV-2024-001", df=df)
    assert rep["verdict"] == "REJECTED" and status(rep, "C01") == "fail" and rep["accounting"] is None


def test_single_period_rejected(projects, submission, model):
    df = submission("CV-2024-001")
    rep = run(projects, submission, model, "CV-2024-001", df=df[df.period == "baseline"])
    assert rep["verdict"] == "REJECTED"


def test_monitoring_before_baseline_rejected(projects, submission, model):
    rep = run(projects, submission, model, "CV-2024-001", baseline_year=2021, monitoring_year=2019)
    assert rep["verdict"] == "REJECTED" and status(rep, "C05") == "fail"


def test_unpaired_design_supported(projects, submission, model):
    df = submission("CV-2024-003").drop(columns=["pair_id"])
    rep = run(projects, submission, model, "CV-2024-003", df=df)
    assert rep["accounting"]["design"] == "unpaired" and rep["verdict"] in EXPECTED_VERDICTS.values()


def test_without_lab_values_engine_uses_spectral_estimate(projects, submission, model):
    df = submission("CV-2024-001").drop(columns=["reported_soc_pct"])
    rep = run(projects, submission, model, "CV-2024-001", df=df)
    assert status(rep, "C08") == "warn" and rep["accounting"]["basis"].startswith("spectral")


def test_corrupt_spectra_are_excluded_not_fatal(projects, submission, model):
    df = submission("CV-2024-001")
    df.loc[[0, 25], SPECTRAL_COLS[100:110]] = np.nan
    rep = run(projects, submission, model, "CV-2024-001", df=df)
    assert status(rep, "C02") == "warn"
    used = {s["sample_id"]: s["used"] for s in rep["samples"]}
    assert not used[df.sample_id[0]] and not used[df.sample_id[25]]
    assert rep["verdict"] != "REJECTED"


def test_inflating_the_claim_changes_the_verdict(projects, submission, model):
    p = projects["CV-2024-001"]
    rep = run(projects, submission, model, "CV-2024-001", claimed_credits_tco2e=p["claimed_credits_tco2e"] * 10)
    assert rep["verdict"] == "FLAGGED" and rep["issuable_tco2e"] == 0
