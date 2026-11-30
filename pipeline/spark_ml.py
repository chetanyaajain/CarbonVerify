"""Stage 3 - Distributed baseline with Spark MLlib.

VectorAssembler(601 bands) -> StandardScaler -> PCA(30) -> + site meta -> GBT / RandomForest,
with a CrossValidator grid search executed in parallel. Shows the modelling step can run
entirely on a Spark cluster when the spectral library grows beyond one machine's memory.
"""
import json
import time

from pyspark.ml import Pipeline
from pyspark.ml.evaluation import RegressionEvaluator
from pyspark.ml.feature import PCA, StandardScaler, VectorAssembler
from pyspark.ml.regression import GBTRegressor, RandomForestRegressor
from pyspark.ml.tuning import CrossValidator, ParamGridBuilder

from carbonverify.config import REPORTS, SILVER, TARGET
from carbonverify.features import SPECTRAL_COLS
from pipeline.spark_session import get_spark


def load_silver(spark):
    try:
        return spark.read.parquet(str(SILVER / "soil_samples.parquet"))
    except Exception:  # Windows without winutils: fall back to Arrow -> Spark
        import pandas as pd
        return spark.createDataFrame(pd.read_parquet(SILVER / "soil_samples.parquet"))


def run():
    spark = get_spark("CarbonVerify-MLlib")
    cols = SPECTRAL_COLS + ["depth_mid", "lat", "lon", "year", TARGET]
    df = load_silver(spark).select(*[f"`{c}`" for c in cols]).withColumnRenamed(TARGET, "label")
    renamed = [f"b{c}" for c in SPECTRAL_COLS]
    for c, r in zip(SPECTRAL_COLS, renamed):
        df = df.withColumnRenamed(c, r)
    df = df.repartition(8).cache()
    train, test = df.randomSplit([0.8, 0.2], seed=42)

    def stages(reg):
        return [VectorAssembler(inputCols=renamed, outputCol="spec"),
                StandardScaler(inputCol="spec", outputCol="spec_s", withMean=True, withStd=False),
                PCA(k=30, inputCol="spec_s", outputCol="pcs"),
                VectorAssembler(inputCols=["pcs", "depth_mid", "lat", "lon", "year"], outputCol="features"),
                reg]

    ev_r2 = RegressionEvaluator(metricName="r2")
    ev_rmse = RegressionEvaluator(metricName="rmse")
    results = []

    rf = RandomForestRegressor(numTrees=150, featureSubsetStrategy="onethird", seed=42)
    grid = ParamGridBuilder().addGrid(rf.maxDepth, [8, 12]).build()
    t = time.time()
    cv = CrossValidator(estimator=Pipeline(stages=stages(rf)), estimatorParamMaps=grid,
                        evaluator=ev_rmse, numFolds=3, parallelism=2, seed=42).fit(train)
    pred = cv.bestModel.transform(test)
    best_depth = cv.bestModel.stages[-1].getMaxDepth()
    results.append({"model": "Spark MLlib Random Forest (PCA-30 + site)", "r2": ev_r2.evaluate(pred),
                    "rmse": ev_rmse.evaluate(pred), "seconds": round(time.time() - t, 1),
                    "notes": f"150 trees; 3-fold CrossValidator over maxDepth in {{8,12}} -> best {best_depth}"})

    gbt = GBTRegressor(maxIter=60, maxDepth=5, stepSize=0.1, subsamplingRate=0.8, seed=42)
    t = time.time()
    pred = Pipeline(stages=stages(gbt)).fit(train).transform(test)
    results.append({"model": "Spark MLlib GBT (PCA-30 + site)", "r2": ev_r2.evaluate(pred),
                    "rmse": ev_rmse.evaluate(pred), "seconds": round(time.time() - t, 1),
                    "notes": "60 boosting rounds, depth 5"})

    out = {"engine": f"Spark {spark.version} MLlib", "split": "80/20 random hold-out (seed 42)",
           "n_train": train.count(), "n_test": test.count(), "results": results}
    for r in results:
        print(f"  {r['model']:<45} R2={r['r2']:.3f} RMSE={r['rmse']:.3f} ({r['seconds']}s)")
    (REPORTS / "spark_ml.json").write_text(json.dumps(out, indent=2))
    spark.stop()
    return out


if __name__ == "__main__":
    run()
