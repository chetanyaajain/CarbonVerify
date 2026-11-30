"""Start the CarbonVerify web app:  python serve.py  ->  http://127.0.0.1:8000"""
import argparse
import threading
import webbrowser

import uvicorn

from carbonverify.config import GOLD, MODELS

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    if not (MODELS / "soc_model.joblib").exists() or not (GOLD / "predictions_oof.parquet").exists():
        raise SystemExit("Model artefacts not found - run `python run_pipeline.py` first.")
    url = f"http://{args.host}:{args.port}"
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"CarbonVerify running at {url}  (API docs: {url}/docs)")
    uvicorn.run("app.main:app", host=args.host, port=args.port, log_level="warning")
