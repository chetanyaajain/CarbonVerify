"""Stage 1 - Spark ETL: raw CSV -> Bronze -> data-quality gate -> Silver -> Gold aggregates.

Medallion architecture:
  bronze/  raw sources as-ingested + lineage columns
  silver/  validated, joined, typed analysis-ready soil samples
  gold/    business aggregates for mapping and dashboards
"""
import json
from datetime import datetime, timezone

from pyspark.sql import functions as F
from pyspark.sql.window import Window

from carbonverify.config import BRONZE, GOLD, RAW_GEO, RAW_SPECTRA, REPORTS, SILVER, TARGET, GEO_RENAME
from carbonverify.features import SPECTRAL_COLS
from pipeline.spark_session import StageLog, get_spark, write_table


def run():
    spark = get_spark("CarbonVerify-ETL")
    log = StageLog()
    dq = []
    run_ts = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # ------------------------------------------------------------------ BRONZE
    with log.stage("Ingest NIR spectra CSV", "bronze", "Read 603-column spectral library with schema inference") as r:
        spec = (spark.read.option("header", True).option("inferSchema", True).csv(str(RAW_SPECTRA))
                .withColumn("_source", F.lit(RAW_SPECTRA.name)).withColumn("_ingested_at", F.lit(run_ts)))
        r["rows"], r["cols"] = spec.count(), len(spec.columns)
        r["bytes"] = write_table(spec, BRONZE / "nir_spectra.parquet")[1]
        r["source_bytes"] = RAW_SPECTRA.stat().st_size
    with log.stage("Ingest geo-covariates CSV", "bronze", "Read 220-column climate/terrain/remote-sensing covariates") as r:
        geo = (spark.read.option("header", True).option("inferSchema", True).csv(str(RAW_GEO))
               .withColumn("_source", F.lit(RAW_GEO.name)).withColumn("_ingested_at", F.lit(run_ts)))
        r["rows"], r["cols"] = geo.count(), len(geo.columns)
        r["bytes"] = write_table(geo, BRONZE / "geo_covariates.parquet")[1]
        r["source_bytes"] = RAW_GEO.stat().st_size

    # ------------------------------------------------------------------ DATA QUALITY GATE
    with log.stage("Data-quality validation", "dq", "Rule-based checks computed in a single distributed pass") as r:
        for old, new in GEO_RENAME.items():
            geo = geo.withColumnRenamed(old, new)
        n = spec.count()

        def rule(name, table, failed, total=n, severity="error"):
            dq.append({"rule": name, "table": table, "failed": int(failed), "total": int(total),
                       "pass_rate": round(100 * (1 - failed / total), 2), "severity": severity})

        rule("sample_id unique", "nir_spectra", n - spec.select("sample_id").distinct().count())
        rule("sample_id unique", "geo_covariates", n - geo.select("sample_id").distinct().count())
        band_array = F.array(*[F.col(f"`{c}`") for c in SPECTRAL_COLS])
        spec_null = spec.filter(F.exists(band_array, lambda x: x.isNull())).count()
        rule("spectrum complete (601 bands)", "nir_spectra", spec_null)
        absb = spec.select(F.least(*[F.col(f"`{c}`") for c in SPECTRAL_COLS]).alias("mn"),
                           F.greatest(*[F.col(f"`{c}`") for c in SPECTRAL_COLS]).alias("mx"))
        rule("absorbance in [0, 3]", "nir_spectra", absb.filter((F.col("mn") < 0) | (F.col("mx") > 3)).count())
        rule("target present", "nir_spectra", spec.filter(F.col(TARGET).isNull()).count())
        rule("SOC% physically valid (0-60%)", "nir_spectra",
             spec.filter((F.expm1(TARGET) < -0.01) | (F.expm1(TARGET) > 60)).count())
        rule("latitude valid", "geo_covariates", geo.filter(~F.col("lat").between(-90, 90)).count())
        rule("longitude valid", "geo_covariates", geo.filter(~F.col("lon").between(-180, 180)).count())
        rule("depth upper < lower", "geo_covariates", geo.filter(F.col("depth_upper") >= F.col("depth_lower")).count())
        rule("observation year 1990-2025", "geo_covariates", geo.filter(~F.col("year").between(1990, 2025)).count())
        cov_cols = [c for c in geo.columns if c not in ("sample_id", "_source", "_ingested_at")]
        nulls = geo.select([F.sum(F.col(f"`{c}`").isNull().cast("int")).alias(str(i)) for i, c in enumerate(cov_cols)]).first()
        rule("covariates complete", "geo_covariates", sum(1 for v in nulls if v), total=len(cov_cols), severity="warn")
        orphans = spec.join(geo, "sample_id", "left_anti").count()
        rule("every spectrum has covariates", "join", orphans)
        r["rows"] = f"{len(dq)} rules"
        r["passed"] = sum(1 for d in dq if d["failed"] == 0)

    # ------------------------------------------------------------------ SILVER
    with log.stage("Join + enrich soil samples", "silver", "Join on sample_id, derive SOC%, depth class, grid cell") as r:
        silver = (spec.drop("_source", "_ingested_at")
                  .join(geo.drop("_source", "_ingested_at"), "sample_id", "inner")
                  .withColumn("soc_pct", F.greatest(F.expm1(F.col(TARGET)), F.lit(0.0)))
                  .withColumn("depth_mid", (F.col("depth_upper") + F.col("depth_lower")) / 2)
                  .withColumn("depth_class", F.when(F.col("depth_mid") <= 30, "Topsoil 0-30 cm")
                              .when(F.col("depth_mid") <= 100, "Subsoil 30-100 cm").otherwise("Deep >100 cm"))
                  .withColumn("cell_lat", F.floor(F.col("lat")) + 0.5)
                  .withColumn("cell_lon", F.floor(F.col("lon")) + 0.5)
                  .withColumn("soc_class", F.when(F.col("soc_pct") < 1, "Low <1%")
                              .when(F.col("soc_pct") < 2, "Moderate 1-2%")
                              .when(F.col("soc_pct") < 4, "High 2-4%").otherwise("Very high >4%")))
        silver = silver.cache()
        r["rows"], r["cols"] = silver.count(), len(silver.columns)
        r["bytes"] = write_table(silver, SILVER / "soil_samples.parquet")[1]

    # ------------------------------------------------------------------ GOLD
    with log.stage("SOC by depth class", "gold", "Distribution statistics per depth stratum") as r:
        t = silver.groupBy("depth_class").agg(
            F.count("*").alias("n"), F.mean("soc_pct").alias("mean_soc"),
            F.expr("percentile_approx(soc_pct, 0.5)").alias("median_soc"),
            F.expr("percentile_approx(soc_pct, 0.25)").alias("q1"),
            F.expr("percentile_approx(soc_pct, 0.75)").alias("q3"),
            F.stddev("soc_pct").alias("sd_soc"))
        r["rows"] = write_table(t, GOLD / "soc_by_depth.parquet")[0]
    with log.stage("SOC by observation year", "gold", "Temporal profile of sampling and SOC") as r:
        t = silver.groupBy("year").agg(F.count("*").alias("n"), F.mean("soc_pct").alias("mean_soc"),
                                       F.expr("percentile_approx(soc_pct, 0.5)").alias("median_soc")).orderBy("year")
        r["rows"] = write_table(t, GOLD / "soc_by_year.parquet")[0]
    with log.stage("1-degree spatial grid aggregation", "gold", "Mean SOC per 1x1 degree cell for the map") as r:
        t = silver.groupBy("cell_lat", "cell_lon", "depth_class").agg(
            F.count("*").alias("n"), F.mean("soc_pct").alias("mean_soc"), F.max("soc_pct").alias("max_soc"))
        r["rows"] = write_table(t, GOLD / "soc_grid.parquet")[0]
    with log.stage("Spectral signatures by SOC class", "gold", "Mean NIR spectrum per SOC class (601-band vector)") as r:
        t = silver.groupBy("soc_class").agg(F.count("*").alias("n"),
                                            *[F.mean(F.col(f"`{c}`")).alias(c) for c in SPECTRAL_COLS])
        r["rows"] = write_table(t, GOLD / "spectral_signatures.parquet")[0]
    with log.stage("Covariate-SOC correlation scan", "gold", "Pearson r of 214 covariates vs log-SOC in one pass") as r:
        covs = [c for c in geo.columns if c not in ("sample_id", "_source", "_ingested_at", "lat", "lon")]
        row = silver.select([F.corr(F.col(f"`{c}`"), F.col(TARGET)).alias(str(i)) for i, c in enumerate(covs)]).first()
        import pandas as pd
        corr = pd.DataFrame({"covariate": covs, "r": [row[str(i)] for i in range(len(covs))]}).dropna()
        corr["abs_r"] = corr["r"].abs()
        corr = corr.sort_values("abs_r", ascending=False)
        r["rows"] = write_table(corr, GOLD / "covariate_correlations.parquet")[0]
    with log.stage("Spectral band-SOC correlation", "gold", "Correlation of each wavelength with log-SOC") as r:
        row = silver.select([F.corr(F.col(f"`{c}`"), F.col(TARGET)).alias(c) for c in SPECTRAL_COLS]).first()
        band = pd.DataFrame({"wavelength": [int(c) for c in SPECTRAL_COLS], "r": [row[c] for c in SPECTRAL_COLS]})
        r["rows"] = write_table(band, GOLD / "band_correlations.parquet")[0]
    with log.stage("Top-ranked samples per grid cell", "gold", "Window function: richest sample per cell") as r:
        w = Window.partitionBy("cell_lat", "cell_lon").orderBy(F.desc("soc_pct"))
        t = silver.withColumn("rank", F.row_number().over(w)).filter("rank = 1") \
            .select("sample_id", "cell_lat", "cell_lon", "lat", "lon", "soc_pct", "depth_class")
        r["rows"] = write_table(t, GOLD / "cell_hotspots.parquet")[0]

    manifest = {
        "run_at": run_ts, "engine": f"Apache Spark {spark.version} (local[*], {spark.sparkContext.defaultParallelism} cores)",
        "stages": log.stages, "data_quality": dq,
    }
    (REPORTS / "pipeline_manifest.json").write_text(json.dumps(manifest, indent=2, default=str))
    spark.stop()
    return manifest


if __name__ == "__main__":
    run()
