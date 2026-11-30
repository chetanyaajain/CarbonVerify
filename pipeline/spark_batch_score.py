"""Stage 4 - Distributed batch inference + scalability benchmark.

The trained ensemble is broadcast once to every executor and applied partition-by-partition
with `mapInPandas` (Arrow-vectorised). The library is replicated x1 ... x64 to measure
throughput as data volume grows - the scaling evidence for a national-scale MRV registry.
"""
import json
import time

import pandas as pd
from pyspark.sql import functions as F

from carbonverify.config import GOLD, REPORTS, SILVER
from carbonverify.features import SPECTRAL_COLS
from carbonverify.model import SOCModel
from pipeline.spark_session import get_spark, write_table

SCHEMA = ("sample_id string, replica long, soc_pred double, soc_lo double, soc_hi double, "
          "t2_ratio double, q_ratio double, in_domain boolean")
REPLICAS = (1, 4, 16, 64)


def run():
    spark = get_spark("CarbonVerify-BatchScoring")
    model = SOCModel.load()
    bc = spark.sparkContext.broadcast(model)

    def score(batches):
        from carbonverify.features import meta_matrix, SPECTRAL_COLS as COLS
        m = bc.value
        for pdf in batches:
            r = m.predict(pdf[COLS].to_numpy(float), meta_matrix(pdf))
            yield pd.DataFrame({"sample_id": pdf["sample_id"], "replica": pdf["replica"],
                                "soc_pred": r["soc_pct"], "soc_lo": r["soc_lo"], "soc_hi": r["soc_hi"],
                                "t2_ratio": r["t2_ratio"], "q_ratio": r["q_ratio"], "in_domain": r["in_domain"]})

    cols = ["sample_id", "depth_upper", "depth_lower", "lon", "lat", "year"] + SPECTRAL_COLS
    base = spark.createDataFrame(pd.read_parquet(SILVER / "soil_samples.parquet", columns=cols)).cache()
    base.count()
    bench = []
    for k in REPLICAS:
        df = base.crossJoin(spark.range(k).withColumnRenamed("id", "replica")).repartition(spark.sparkContext.defaultParallelism)
        t = time.perf_counter()
        scored = df.mapInPandas(score, SCHEMA)
        if k == 1:
            out = scored.toPandas()
            n = len(out)
        else:
            n = scored.agg(F.count("*")).first()[0]
        sec = time.perf_counter() - t
        bench.append({"replicas": k, "rows": int(n), "seconds": round(sec, 2), "rows_per_sec": round(n / sec, 1),
                      "spectral_values": int(n * len(SPECTRAL_COLS))})
        print(f"  x{k:<3} {n:>7,} spectra  {sec:6.2f}s  {n/sec:8.0f} spectra/s")
    write_table(out.drop(columns="replica"), GOLD / "spark_predictions.parquet")
    report = {"engine": f"Spark {spark.version} mapInPandas + broadcast model",
              "cores": spark.sparkContext.defaultParallelism, "benchmark": bench}
    (REPORTS / "scaling_benchmark.json").write_text(json.dumps(report, indent=2))
    spark.stop()
    return report


if __name__ == "__main__":
    run()
