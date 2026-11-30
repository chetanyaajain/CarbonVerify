"""Tamper-evident audit ledger: an append-only SHA-256 hash chain stored in SQLite.

Each verification is a block whose hash commits to the report hash and the previous
block's hash, so editing any historical record breaks every later link - the same
integrity idea used by blockchain-based carbon registries, without the overhead.
"""
import hashlib
import json
import sqlite3
from datetime import datetime, timezone

from .config import LEDGER_DB
from .verify import _jsonable

GENESIS = "0" * 64
SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger (
    idx INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    project_id TEXT NOT NULL,
    project_name TEXT,
    verdict TEXT NOT NULL,
    claimed_tco2e REAL,
    issuable_tco2e REAL,
    risk_score INTEGER,
    report_hash TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    block_hash TEXT NOT NULL,
    report_json TEXT NOT NULL
)"""


def _conn(db=None):
    c = sqlite3.connect(db or LEDGER_DB)
    c.row_factory = sqlite3.Row
    c.execute(SCHEMA)
    return c


def block_hash(idx, ts, project_id, verdict, issuable, report_hash, prev_hash):
    payload = f"{idx}|{ts}|{project_id}|{verdict}|{issuable:.4f}|{report_hash}|{prev_hash}"
    return hashlib.sha256(payload.encode()).hexdigest()


def append(report):
    with _conn() as c:
        last = c.execute("SELECT idx, block_hash FROM ledger ORDER BY idx DESC LIMIT 1").fetchone()
        idx = (last["idx"] + 1) if last else 0
        prev = last["block_hash"] if last else GENESIS
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        p = report["project"]
        issuable = float(report["issuable_tco2e"])
        bh = block_hash(idx, ts, p["project_id"], report["verdict"], issuable, report["report_hash"], prev)
        c.execute(
            "INSERT INTO ledger VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (idx, ts, p["project_id"], p.get("name"), report["verdict"], float(p["claimed_credits_tco2e"]),
             issuable, int(report["risk_score"]), report["report_hash"], prev, bh, json.dumps(report, default=_jsonable)),
        )
    return {"idx": idx, "ts": ts, "block_hash": bh, "prev_hash": prev}


def entries(limit=500):
    with _conn() as c:
        rows = c.execute(
            "SELECT idx, ts, project_id, project_name, verdict, claimed_tco2e, issuable_tco2e, risk_score, "
            "report_hash, prev_hash, block_hash FROM ledger ORDER BY idx DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_report(idx):
    with _conn() as c:
        row = c.execute("SELECT report_json, block_hash, idx, ts FROM ledger WHERE idx=?", (idx,)).fetchone()
    if not row:
        return None
    rep = json.loads(row["report_json"])
    rep["ledger"] = {"idx": row["idx"], "block_hash": row["block_hash"], "ts": row["ts"]}
    return rep


def latest_for_project(project_id):
    with _conn() as c:
        row = c.execute("SELECT idx FROM ledger WHERE project_id=? ORDER BY idx DESC LIMIT 1",
                        (project_id,)).fetchone()
    return get_report(row["idx"]) if row else None


def verify_chain(db=None):
    """Recompute every link; report the first broken block if the chain was tampered with."""
    from .verify import report_hash
    with _conn(db) as c:
        rows = c.execute("SELECT * FROM ledger ORDER BY idx").fetchall()
    prev = GENESIS
    for r in rows:
        rep = json.loads(r["report_json"])
        if report_hash(rep) != r["report_hash"]:
            return {"valid": False, "blocks": len(rows), "broken_at": r["idx"], "reason": "report content altered"}
        if r["prev_hash"] != prev:
            return {"valid": False, "blocks": len(rows), "broken_at": r["idx"], "reason": "chain link broken"}
        bh = block_hash(r["idx"], r["ts"], r["project_id"], r["verdict"], r["issuable_tco2e"], r["report_hash"], prev)
        if bh != r["block_hash"]:
            return {"valid": False, "blocks": len(rows), "broken_at": r["idx"], "reason": "block hash mismatch"}
        prev = bh
    return {"valid": True, "blocks": len(rows), "head": prev}


def reset():
    with _conn() as c:
        c.execute("DELETE FROM ledger")
