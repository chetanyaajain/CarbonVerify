"""Stage 5 - Run the automated verification engine on every registered project and
record each outcome as a block in the tamper-evident audit ledger."""
import json

import pandas as pd

from carbonverify import ledger
from carbonverify.config import REGISTRY
from carbonverify.model import SOCModel
from carbonverify.verify import verify_project


def run(reset=True):
    model = SOCModel.load()
    projects = json.loads((REGISTRY / "projects.json").read_text())
    subs = pd.read_parquet(REGISTRY / "submissions.parquet")
    if reset:
        ledger.reset()
    rows = []
    for p in projects:
        rep = verify_project(p, subs[subs.project_id == p["project_id"]].reset_index(drop=True), model)
        blk = ledger.append(rep)
        a = rep["accounting"] or {}
        rows.append((p["project_id"], rep["verdict"], rep["risk_score"], p["claimed_credits_tco2e"],
                     a.get("verifiable_tco2e", 0), rep["issuable_tco2e"], p["scenario_truth"]))
        fails = [c["id"] for c in rep["checks"] if c["status"] == "fail"]
        warns = [c["id"] for c in rep["checks"] if c["status"] == "warn"]
        print(f"  {p['project_id']} {rep['verdict']:<9} risk {rep['risk_score']:>3}  claim {p['claimed_credits_tco2e']:>9,.0f}"
              f"  verifiable {a.get('verifiable_tco2e', 0):>9,.0f}  fail={fails} warn={warns}  block #{blk['idx']}")
    print("  ledger:", ledger.verify_chain())
    return rows


if __name__ == "__main__":
    run()
