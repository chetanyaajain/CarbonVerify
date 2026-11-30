"""REST API tests (FastAPI TestClient) on an isolated copy of the ledger and upload storage."""
import io

import numpy as np
import pandas as pd
import pytest

from carbonverify import ledger
from carbonverify.features import SPECTRAL_COLS, WAVELENGTHS
from conftest import EXPECTED_VERDICTS


def csv_bytes(df):
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return buf.getvalue().encode()


# ------------------------------------------------------------------ read endpoints
@pytest.mark.parametrize("path", [
    "/", "/docs", "/api/overview", "/api/samples", "/api/spectral", "/api/model", "/api/pipeline",
    "/api/projects", "/api/ledger", "/api/ledger/0", "/static/js/app.js", "/static/css/app.css",
    "/static/vendor/leaflet.js", "/static/vendor/chart.umd.js",
] + [f"/static/js/pages/{p}.js" for p in ("overview", "map", "lab", "model", "verify", "verify_detail",
                                           "verify_new", "certificate", "ledger", "pipeline", "about")])
def test_get_endpoints_ok(client, path):
    assert client.get(path).status_code == 200


def test_overview_kpis(client):
    k = client.get("/api/overview").json()["kpis"]
    assert k["samples"] == 1202 and k["bands"] == 601 and k["projects"] == 11
    assert k["verdicts"] == {"VERIFIED": 4, "ADJUSTED": 1, "FLAGGED": 4, "REJECTED": 2}
    assert k["issuable_tco2e"] + k["prevented_tco2e"] == pytest.approx(k["claimed_tco2e"])


def test_samples_listing_and_detail(client):
    s = client.get("/api/samples").json()
    assert len(s["rows"]) == 1202 and s["columns"][0] == "sample_id"
    sid = s["rows"][0][0]
    d = client.get(f"/api/samples/{sid}").json()
    assert len(d["spectrum"]) == 601 and len(d["snv"]) == 601
    p = d["prediction"]
    assert p["soc_lo"] <= p["soc_pct"] <= p["soc_hi"]
    assert len(d["covariates"]) >= 5 and all(0 <= c["percentile"] <= 100 for c in d["covariates"])


@pytest.mark.parametrize("metric", ["observed", "predicted", "uncertainty"])
@pytest.mark.parametrize("depth", ["Topsoil 0-30 cm", "all"])
def test_map_surface(client, metric, depth):
    r = client.get("/api/map/surface", params={"metric": metric, "depth": depth}).json()
    cells = np.array(r["cells"])
    assert len(cells) > 500 and np.isfinite(cells).all()
    assert (cells[:, 0] > 20).all() and (cells[:, 1] < -60).all()      # stays over North America
    assert (cells[:, 2] >= 0).all()


def test_map_surface_rejects_bad_metric(client):
    assert client.get("/api/map/surface", params={"metric": "nope"}).status_code == 400


def test_model_payload(client):
    m = client.get("/api/model").json()
    assert len(m["scatter"]) == 1202 and len(m["vip"]["vip"]) == 601
    assert len(m["leaderboard"]) == 14 and m["spark_mllib"]["results"]


def test_project_detail_contains_report_and_history(client):
    for pid, verdict in EXPECTED_VERDICTS.items():
        d = client.get(f"/api/projects/{pid}").json()
        assert d["report"]["verdict"] == verdict and d["history"]
        assert d["report"]["ledger"]["block_hash"] == d["history"][0]["block_hash"]


@pytest.mark.parametrize("path", ["/api/projects/NOPE", "/api/samples/NOPE", "/api/ledger/99999", "/api/templates/x.csv"])
def test_not_found(client, path):
    assert client.get(path).status_code == 404


# ------------------------------------------------------------------ prediction upload
def test_predict_template_roundtrip(client):
    tpl = client.get("/api/templates/prediction.csv")
    assert tpl.headers["content-type"].startswith("text/csv")
    r = client.post("/api/predict", files={"file": ("p.csv", tpl.content, "text/csv")}).json()
    assert r["n"] == 15 and not r["resampled"] and r["defaults_used"] == []
    err = np.mean([abs(x["soc_pct"] - x["lab_soc_pct"]) for x in r["rows"]])
    assert err < 1.0


def test_predict_resamples_other_wavelength_grids(client, curated):
    d = curated.head(5)
    wl5 = np.arange(1350, 2551, 5)
    X = np.vstack([np.interp(wl5, WAVELENGTHS, row) for row in d[SPECTRAL_COLS].to_numpy()])
    df = pd.DataFrame(X, columns=[f"nm_{w}" for w in wl5])
    r = client.post("/api/predict", files={"file": ("p.csv", csv_bytes(df), "text/csv")}).json()
    assert r["resampled"] and set(r["defaults_used"]) == {"depth_upper", "depth_lower", "lat", "lon", "year"}
    assert all(x["in_domain"] for x in r["rows"])


@pytest.mark.parametrize("content,msg", [
    (b"a,b\n1,2\n", "No wavelength columns"),
    (b"1400,1500,1600\n0.3,0.4,0.5\n", "must cover 1350-2550"),
])
def test_predict_bad_input(client, content, msg):
    r = client.post("/api/predict", files={"file": ("p.csv", content, "text/csv")})
    assert r.status_code == 400 and msg in r.json()["detail"]


# ------------------------------------------------------------------ verification upload
FORM = dict(name="API test project", area_ha="2900", baseline_year="2010", monitoring_year="2019",
            claimed_credits_tco2e="40000")


def test_upload_honest_project_is_verified_and_persisted(client):
    csv = client.get("/api/templates/demo-honest-project.csv").content
    before = ledger.verify_chain()["blocks"]
    rep = client.post("/api/verify/upload", data=FORM, files={"file": ("h.csv", csv, "text/csv")}).json()
    assert rep["verdict"] == "VERIFIED" and rep["project"]["project_id"].startswith("USR-")
    assert rep["accounting"]["design"] == "paired"
    assert ledger.verify_chain() == {**ledger.verify_chain(), "valid": True, "blocks": before + 1}
    pid = rep["project"]["project_id"]
    assert any(p["project_id"] == pid for p in client.get("/api/projects").json())
    again = client.post(f"/api/projects/{pid}/verify").json()        # re-run from persisted upload
    assert again["verdict"] == "VERIFIED" and again["accounting"]["design"] == "paired"
    assert again["accounting"]["delta_tc_ha"] == pytest.approx(rep["accounting"]["delta_tc_ha"])


def test_upload_tampered_project_is_flagged(client):
    csv = client.get("/api/templates/demo-suspicious-project.csv").content
    form = {**FORM, "baseline_year": "2012", "monitoring_year": "2020", "area_ha": "3800", "claimed_credits_tco2e": "250000"}
    rep = client.post("/api/verify/upload", data=form, files={"file": ("s.csv", csv, "text/csv")}).json()
    assert rep["verdict"] == "FLAGGED"
    assert next(c for c in rep["checks"] if c["id"] == "C08")["status"] == "fail"


def test_upload_validation_errors(client):
    df = pd.read_csv(io.BytesIO(client.get("/api/templates/demo-honest-project.csv").content))
    r = client.post("/api/verify/upload", data=FORM, files={"file": ("x.csv", csv_bytes(df.drop(columns=["period"])), "text/csv")})
    assert r.status_code == 400 and "period" in r.json()["detail"]
    r = client.post("/api/verify/upload", data=FORM, files={"file": ("x.csv", csv_bytes(df.drop(columns=["lat"])), "text/csv")})
    assert r.status_code == 400 and "lat" in r.json()["detail"]
    r = client.post("/api/verify/upload", data={"name": "x"}, files={"file": ("x.csv", b"a\n1", "text/csv")})
    assert r.status_code == 422                                          # missing required form fields


def test_reverify_appends_block_and_keeps_chain_valid(client):
    n = ledger.verify_chain()["blocks"]
    rep = client.post("/api/projects/CV-2024-004/verify").json()
    assert rep["verdict"] == "ADJUSTED" and rep["ledger"]["idx"] == n
    assert ledger.verify_chain()["valid"] and ledger.verify_chain()["blocks"] == n + 1


def test_tamper_demo_detects_without_touching_real_ledger(client, isolated):
    before = ledger.verify_chain()
    r = client.post("/api/ledger/tamper-demo").json()
    assert r["result"]["valid"] is False and r["result"]["broken_at"] == r["tampered_block"]
    assert r["real_ledger"]["valid"] and ledger.verify_chain() == before


def test_writes_never_touch_the_real_ledger(isolated):
    from carbonverify import config
    assert ledger.LEDGER_DB == isolated != config.LEDGER_DB
