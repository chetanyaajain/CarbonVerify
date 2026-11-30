"""Shared fixtures. Every test that writes (ledger blocks, uploaded projects) works on temporary
copies, so running the suite never alters the real registry or audit ledger."""
import json
import shutil
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from carbonverify import config, ledger  # noqa: E402
from carbonverify.data import load_curated  # noqa: E402
from carbonverify.model import SOCModel  # noqa: E402

EXPECTED_VERDICTS = {
    "CV-2024-001": "VERIFIED", "CV-2024-002": "VERIFIED", "CV-2024-003": "VERIFIED",
    "CV-2024-004": "ADJUSTED", "CV-2024-005": "FLAGGED", "CV-2024-006": "REJECTED",
    "CV-2024-007": "FLAGGED", "CV-2024-008": "REJECTED", "CV-2024-009": "FLAGGED",
    "CV-2024-010": "FLAGGED", "CV-2024-011": "VERIFIED",
}


def pytest_configure(config):
    config.addinivalue_line("markers", "e2e: browser end-to-end tests (needs Microsoft Edge)")


@pytest.fixture(scope="session")
def model():
    return SOCModel.load()


@pytest.fixture(scope="session")
def curated():
    return load_curated()


@pytest.fixture(scope="session")
def projects():
    return {p["project_id"]: p for p in json.loads((config.REGISTRY / "projects.json").read_text())}


@pytest.fixture(scope="session")
def submissions():
    return pd.read_parquet(config.REGISTRY / "submissions.parquet")


@pytest.fixture
def submission(submissions):
    return lambda pid: submissions[submissions.project_id == pid].reset_index(drop=True).copy()


def _isolate(mp, tmp: Path):
    """Point the ledger and user-upload storage at a temp dir seeded with a copy of the real ledger."""
    import app.main as main
    tmp.mkdir(parents=True, exist_ok=True)
    db = tmp / "ledger.db"
    shutil.copy(config.LEDGER_DB, db)
    (tmp / "subs").mkdir(exist_ok=True)
    mp.setattr(ledger, "LEDGER_DB", db)
    mp.setattr(main, "USER_PROJECTS", tmp / "user_projects.json")
    mp.setattr(main, "USER_SUBS", tmp / "subs")
    return db


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    return _isolate(monkeypatch, tmp_path)


@pytest.fixture
def client(isolated):
    from fastapi.testclient import TestClient
    import app.main as main
    return TestClient(main.app)
