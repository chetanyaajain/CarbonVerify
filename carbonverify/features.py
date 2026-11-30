"""Spectral preprocessing and feature construction shared by training and inference.

Keeping this in one place guarantees that a spectrum submitted for verification is
transformed exactly like the spectra the model was trained on.
"""
import numpy as np
from scipy.signal import savgol_filter

from .config import WL_START, WL_END, WL_STEP

WAVELENGTHS = np.arange(WL_START, WL_END + 1, WL_STEP)
N_BANDS = len(WAVELENGTHS)
SPECTRAL_COLS = [str(w) for w in WAVELENGTHS]
# Production model uses spectra + sampling depth only. Location and year are deliberately excluded:
# a monitoring sample is re-taken at the *same* plot as its baseline, so a location-aware model would
# anchor on its spatial prior and under-report genuine change - exactly what MRV must detect.
META_FEATURES = ["depth_mid", "depth_thickness"]
LOCATION_FEATURES = ["lon", "lat", "year"]
DERIV_STEP = 4  # keep every 4th band (8 nm) of the derivative for the tree model


def snv(X):
    """Standard Normal Variate: removes multiplicative scatter / particle-size effects."""
    X = np.asarray(X, dtype=float)
    sd = X.std(axis=1, keepdims=True)
    sd[sd == 0] = 1.0
    return (X - X.mean(axis=1, keepdims=True)) / sd


def sg_derivative(X, window=11, poly=2, deriv=1):
    """Savitzky-Golay smoothed first derivative: removes baseline offsets, sharpens bands."""
    return savgol_filter(np.asarray(X, dtype=float), window, poly, deriv=deriv, axis=1)


def tree_features(X, meta):
    """Feature matrix for the gradient-boosting model: SNV->SG1 derivative bands + site meta."""
    d = sg_derivative(snv(X))[:, ::DERIV_STEP]
    return np.hstack([d, np.asarray(meta, dtype=float)])


def tree_feature_names():
    return [f"d1_{w}nm" for w in WAVELENGTHS[::DERIV_STEP]] + META_FEATURES


def meta_matrix(df):
    """Site-meta block (sampling depth) from a frame with depth_upper/depth_lower columns."""
    upper = df["depth_upper"].astype(float).values
    lower = df["depth_lower"].astype(float).values
    return np.column_stack([(upper + lower) / 2.0, lower - upper])


def location_matrix(df):
    return df[LOCATION_FEATURES].astype(float).to_numpy()


def spectral_quality(X):
    """Per-spectrum quality diagnostics used by the verification engine."""
    X = np.asarray(X, dtype=float)
    finite = np.isfinite(X).all(axis=1)
    in_range = (np.nanmin(X, axis=1) > -0.05) & (np.nanmax(X, axis=1) < 3.0)
    flat = np.nanstd(X, axis=1) < 1e-3
    # high-frequency noise: residual of the smoothed curve
    smooth = savgol_filter(np.nan_to_num(X), 11, 2, axis=1)
    noise = np.nanstd(np.nan_to_num(X) - smooth, axis=1)
    return {"finite": finite, "in_range": in_range, "flat": flat, "noise": noise}
