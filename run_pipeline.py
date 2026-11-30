"""One command to rebuild everything: lake, models, benchmarks, registry and ledger.

    python run_pipeline.py            # full run (Spark stages included)
    python run_pipeline.py --no-spark # skip the Spark MLlib + scaling benchmark stages
"""
import argparse
import json
import time

from carbonverify.config import REPORTS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-spark", action="store_true", help="skip Spark MLlib baseline and scaling benchmark")
    args = ap.parse_args()
    t0 = time.time()
    timings = {}

    def step(label, fn):
        print(f"\n=== {label} ===")
        s = time.time()
        fn()
        timings[label] = round(time.time() - s, 1)

    from pipeline import build_registry, spark_etl, train, verify_registry
    step("1. Spark ETL -> bronze / silver / gold lake", spark_etl.run)
    step("2. Build simulated MRV project registry", build_registry.run)
    if not args.no_spark:
        from pipeline import spark_ml
        step("3. Spark MLlib distributed baseline", spark_ml.run)
    step("4. Train + benchmark SOC models", train.run)
    if not args.no_spark:
        from pipeline import spark_batch_score
        step("5. Spark distributed batch scoring benchmark", spark_batch_score.run)
    step("6. Verify registry + write audit ledger", verify_registry.run)

    (REPORTS / "pipeline_timings.json").write_text(json.dumps(timings, indent=2))
    print(f"\nPipeline complete in {time.time() - t0:.0f}s. Start the app with:  python serve.py")


if __name__ == "__main__":
    main()
