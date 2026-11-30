"""Soil Organic Carbon model: PLSR + LightGBM ensemble with conformal intervals and
an applicability-domain (AD) guard.

* PLSR on SNV spectra is the classical chemometrics baseline (linear, robust).
* LightGBM on SG-derivative bands + site meta captures non-linear spectral response.
* The ensemble weight and the conformal residual quantiles are calibrated on
  out-of-fold predictions, so intervals are honest rather than in-sample.
* The AD guard (PCA Hotelling T^2 + Q residuals) flags spectra the model has
  never seen anything like - those predictions must not be used for credits.
"""
import joblib
import numpy as np
import lightgbm as lgb
from sklearn.cross_decomposition import PLSRegression
from sklearn.decomposition import PCA

from .config import MODELS, PI_COVERAGE
from .features import snv, tree_features

LGBM_PARAMS = dict(
    n_estimators=700, learning_rate=0.03, num_leaves=31, min_child_samples=12,
    subsample=0.8, subsample_freq=1, colsample_bytree=0.5, reg_lambda=1.0,
    random_state=42, verbose=-1,
)
N_PLS = 15


class ApplicabilityDomain:
    """PCA-based outlier detector in spectral space (Hotelling T^2 and Q residual)."""

    def __init__(self, n_components=10, quantile=0.99):
        self.n_components = n_components
        self.quantile = quantile

    def fit(self, Xs):
        self.pca = PCA(self.n_components).fit(Xs)
        t2, q = self._stats(Xs)
        self.t2_lim = float(np.quantile(t2, self.quantile))
        self.q_lim = float(np.quantile(q, self.quantile))
        return self

    def _stats(self, Xs):
        scores = self.pca.transform(Xs)
        t2 = (scores ** 2 / self.pca.explained_variance_).sum(axis=1)
        recon = self.pca.inverse_transform(scores)
        q = ((Xs - recon) ** 2).sum(axis=1)
        return t2, q

    def score(self, Xs):
        t2, q = self._stats(Xs)
        return {
            "t2": t2, "q": q,
            "t2_ratio": t2 / self.t2_lim, "q_ratio": q / self.q_lim,
            "in_domain": (t2 <= self.t2_lim * 1.5) & (q <= self.q_lim * 1.5),
        }

    def scores_2d(self, Xs):
        return self.pca.transform(Xs)[:, :2]


class SOCModel:
    def __init__(self, n_pls=N_PLS, lgbm_params=None):
        self.n_pls = n_pls
        self.lgbm_params = dict(LGBM_PARAMS, **(lgbm_params or {}))
        self.weight = 0.5          # weight of LightGBM in the blend
        self.bin_edges = None      # Mondrian conformal bins (on predicted log-SOC)
        self.bin_q = None          # conformal half-widths per bin
        self.metrics = {}

    # ---- training -----------------------------------------------------------------
    def fit(self, X, meta, y):
        Xs = snv(X)
        self.pls = PLSRegression(self.n_pls, scale=False).fit(Xs, y)
        self.lgbm = lgb.LGBMRegressor(**self.lgbm_params).fit(tree_features(X, meta), y)
        self.ad = ApplicabilityDomain().fit(Xs)
        return self

    def component_predictions(self, X, meta):
        p_pls = self.pls.predict(snv(X)).ravel()
        p_gbm = self.lgbm.predict(tree_features(X, meta))
        return p_pls, p_gbm

    def blend(self, p_pls, p_gbm):
        return self.weight * p_gbm + (1 - self.weight) * p_pls

    def calibrate(self, oof_pred, y, weight, n_bins=3, coverage=PI_COVERAGE):
        """Set ensemble weight and Mondrian split-conformal quantiles from OOF predictions."""
        self.weight = float(weight)
        edges = np.quantile(oof_pred, np.linspace(0, 1, n_bins + 1))
        edges[0], edges[-1] = -np.inf, np.inf
        res = np.abs(y - oof_pred)
        qs = []
        for i in range(n_bins):
            m = (oof_pred > edges[i]) & (oof_pred <= edges[i + 1])
            n = m.sum()
            level = min(1.0, np.ceil((n + 1) * coverage) / n)
            qs.append(float(np.quantile(res[m], level)))
        self.bin_edges, self.bin_q = edges, np.array(qs)
        return self

    def half_width(self, pred_log):
        idx = np.clip(np.searchsorted(self.bin_edges, pred_log, side="left") - 1, 0, len(self.bin_q) - 1)
        return self.bin_q[idx]

    # ---- inference ------------------------------------------------------------------
    def predict(self, X, meta):
        X = np.asarray(X, dtype=float)
        p_pls, p_gbm = self.component_predictions(X, meta)
        p = self.blend(p_pls, p_gbm)
        hw = self.half_width(p)
        ad = self.ad.score(snv(X))
        return {
            "log_pred": p,
            "soc_pct": np.clip(np.expm1(p), 0, None),
            "soc_lo": np.clip(np.expm1(p - hw), 0, None),
            "soc_hi": np.expm1(p + hw),
            "soc_pls": np.clip(np.expm1(p_pls), 0, None),
            "soc_gbm": np.clip(np.expm1(p_gbm), 0, None),
            "t2_ratio": ad["t2_ratio"],
            "q_ratio": ad["q_ratio"],
            "in_domain": ad["in_domain"],
        }

    # ---- persistence ------------------------------------------------------------------
    def save(self, path=None):
        joblib.dump(self, path or MODELS / "soc_model.joblib")

    @staticmethod
    def load(path=None):
        return joblib.load(path or MODELS / "soc_model.joblib")


def vip_scores(pls):
    """Variable Importance in Projection for a fitted PLSRegression."""
    t, w, q = pls.x_scores_, pls.x_weights_, pls.y_loadings_
    p = w.shape[0]
    ss = np.diag(t.T @ t @ q.T @ q).reshape(-1)
    wn = w / np.linalg.norm(w, axis=0, keepdims=True)
    return np.sqrt(p * (wn ** 2 @ ss) / ss.sum())
