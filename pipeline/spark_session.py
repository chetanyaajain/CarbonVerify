"""Shared SparkSession factory + small helpers for the lakehouse layers.

On Windows, Spark's native Parquet writer needs Hadoop's winutils.exe. To keep the project
zero-setup we let Spark do all distributed compute and hand the (small) result frames to
PyArrow for the Parquet write - the on-disk format is identical.
"""
import os
import sys
import time
from contextlib import contextmanager

import pyarrow as pa
import pyarrow.parquet as pq

from carbonverify.config import ROOT

os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)
os.environ["PYTHONPATH"] = str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")


def get_spark(app="CarbonVerify"):
    from pyspark.sql import SparkSession
    spark = (SparkSession.builder.master("local[*]").appName(app)
             .config("spark.ui.enabled", "false")
             .config("spark.driver.memory", "3g")
             .config("spark.sql.shuffle.partitions", "8")
             .config("spark.sql.execution.arrow.pyspark.enabled", "true")
             .config("spark.sql.debug.maxToStringFields", "1000")
             .getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def write_table(sdf_or_pdf, path):
    """Persist a Spark or pandas DataFrame as a Parquet table; returns (rows, bytes)."""
    pdf = sdf_or_pdf.toPandas() if hasattr(sdf_or_pdf, "toPandas") else sdf_or_pdf
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(pdf, preserve_index=False), path, compression="snappy")
    return len(pdf), path.stat().st_size


class StageLog:
    """Records timing and row counts for each pipeline stage (shown on the Pipeline page)."""

    def __init__(self):
        self.stages = []

    @contextmanager
    def stage(self, name, layer, description):
        rec = {"name": name, "layer": layer, "description": description}
        t0 = time.perf_counter()
        yield rec
        rec["seconds"] = round(time.perf_counter() - t0, 2)
        self.stages.append(rec)
        print(f"  [{layer:>6}] {name:<38} {rec['seconds']:>6.2f}s  {rec.get('rows', '')}")
