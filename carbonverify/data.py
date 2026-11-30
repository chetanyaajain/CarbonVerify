"""Loading helpers: read the curated (silver) layer if the pipeline has run, else the raw CSVs."""
from functools import lru_cache

import numpy as np
import pandas as pd

from .config import RAW_GEO, RAW_SPECTRA, SILVER, TARGET, GEO_RENAME
from .features import SPECTRAL_COLS


def load_raw():
    spectra = pd.read_csv(RAW_SPECTRA)
    geo = pd.read_csv(RAW_GEO)
    return spectra, geo


def build_curated(spectra, geo):
    """Join spectra and covariates into one analysis-ready frame (pandas twin of the Spark job)."""
    geo = geo.rename(columns=GEO_RENAME)
    df = spectra.merge(geo, on="sample_id", how="inner")
    df["soc_pct"] = np.expm1(df[TARGET]).clip(lower=0)
    df["depth_mid"] = (df["depth_upper"] + df["depth_lower"]) / 2
    return df


@lru_cache(maxsize=1)
def load_curated():
    path = SILVER / "soil_samples.parquet"
    if path.exists():
        return pd.read_parquet(path)
    return build_curated(*load_raw())


def spectra_matrix(df):
    return df[SPECTRAL_COLS].to_numpy(dtype=float)


def depth_class(upper, lower):
    mid = (upper + lower) / 2
    return np.select([mid <= 30, mid <= 100], ["Topsoil 0-30 cm", "Subsoil 30-100 cm"], "Deep >100 cm")
