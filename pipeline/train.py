"""Stage 2 - Model training, benchmarking and calibration.

Benchmarks six model families under two validation schemes:
  * random 5-fold CV          - standard soil-spectroscopy protocol
  * spatial-block 5-fold CV   - whole geographic clusters held out (stricter, avoids
                                optimistic bias from spatial autocorrelation)
Then calibrates the production ensemble (weight + conformal intervals) on
out-of-fold predictions, fits it on all data and writes the model + report.
"""
import json
import time
import warnings

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.cross_decomposition import PLSRegression
from sklearn.decomposition import PCA
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold, KFold, train_test_split

from carbonverify.config import GOLD, REGISTRY, REPORTS, TARGET
from carbonverify.data import load_curated, spectra_matrix
from carbonverify.features import (META_FEATURES, SPECTRAL_COLS, WAVELENGTHS, location_matrix, meta_matrix, snv,
                                   tree_feature_names, tree_features)
from carbonverify.model import LGBM_PARAMS, N_PLS, SOCModel, vip_scores

warnings.filterwarnings("ignore")
SEED = 42


def metrics(y, p):
    """Standard soil-spectroscopy metrics (log1p space unless noted)."""
    q1, q3 = np.percentile(y, [25, 75])
    rmse = mean_squared_error(y, p) ** 0.5
    sy, sp = np.expm1(y), np.expm1(p)
    ccc = 2 * np.cov(y, p)[0, 1] / (y.var() + p.var() + (y.mean() - p.mean()) ** 2)
    return {
        "r2": float(r2_score(y, p)), "rmse": float(rmse), "bias": float(np.mean(p - y)),
        "rpiq": float((q3 - q1) / rmse), "ccc": float(ccc),
        "rmse_pct": float(mean_squared_error(sy, sp) ** 0.5), "mae_pct": float(mean_absolute_error(sy, sp)),
    }


def oof(make, X, y, splits):
    p = np.zeros(len(y))
    for tr, te in splits:
        m = make().fit(X[tr], y[tr])
        p[te] = np.ravel(m.predict(X[te]))
    return p


class PCARF:
    """Random forest on PCA scores of SNV spectra + meta (classic dimension-reduction baseline)."""

    def __init__(self, n_spec):
        self.n_spec = n_spec

    def fit(self, X, y):
        self.pca = PCA(30, random_state=SEED).fit(X[:, :self.n_spec])
        Z = np.hstack([self.pca.transform(X[:, :self.n_spec]), X[:, self.n_spec:]])
        self.rf = RandomForestRegressor(400, max_features=0.33, min_samples_leaf=2, n_jobs=-1,
                                        random_state=SEED).fit(Z, y)
        return self

    def predict(self, X):
        return self.rf.predict(np.hstack([self.pca.transform(X[:, :self.n_spec]), X[:, self.n_spec:]]))


def run():
    t0 = time.time()
    df = load_curated().reset_index(drop=True)
    y = df[TARGET].to_numpy(float)
    X = spectra_matrix(df)
    meta = meta_matrix(df)
    cov_cols = [c for c in df.columns if c not in SPECTRAL_COLS and c not in
                ("sample_id", TARGET, "soc_pct", "depth_mid", "depth_class", "cell_lat", "cell_lon", "soc_class")]
    G = df[cov_cols].to_numpy(float)

    Xs = snv(X)
    T = tree_features(X, meta)
    lg = lambda: lgb.LGBMRegressor(**LGBM_PARAMS)
    pls = lambda: PLSRegression(N_PLS, scale=False)

    groups = KMeans(10, n_init=10, random_state=SEED).fit_predict(df[["lat", "lon"]])
    schemes = {
        "random": list(KFold(5, shuffle=True, random_state=SEED).split(X)),
        "spatial": list(GroupKFold(5).split(X, groups=groups)),
    }
    L = location_matrix(df)
    candidates = {
        "PLSR (SNV spectra)": (pls, Xs, "Chemometric baseline - linear latent variables"),
        "LightGBM (geo-covariates only)": (lg, np.hstack([G, meta]), "Remote-sensing / climate only, no spectra"),
        "Random Forest (PCA spectra + depth)": (lambda: PCARF(X.shape[1]), np.hstack([Xs, meta]), "Dimension reduction + bagging"),
        "LightGBM (spectra + depth)": (lg, T, "SG-derivative bands + sampling depth (production component)"),
        "LightGBM (spectra + depth + location/year)": (lg, np.hstack([T, L]), "Adds lat/lon/year - excluded from MRV by design"),
        "LightGBM fusion (spectra + 214 covariates)": (lg, np.hstack([T, G]), "Research upper bound - needs covariate rasters"),
    }

    leaderboard, oofs = [], {}
    for scheme, splits in schemes.items():
        print(f"\n== {scheme} CV ==")
        for name, (make, XX, desc) in candidates.items():
            s = time.time()
            p = oof(make, XX, y, splits)
            oofs[(scheme, name)] = p
            m = metrics(y, p)
            leaderboard.append({"model": name, "scheme": scheme, "description": desc, **m, "seconds": round(time.time() - s, 1)})
            print(f"  {name:<52} R2={m['r2']:.3f} RMSE={m['rmse']:.3f} RPIQ={m['rpiq']:.2f}")

        # production ensemble = blend of PLSR + LightGBM(spectra + site)
        pp, pg = oofs[(scheme, "PLSR (SNV spectra)")], oofs[(scheme, "LightGBM (spectra + depth)")]
        if scheme == "random":
            grid = np.linspace(0, 1, 21)
            weight = float(grid[np.argmin([mean_squared_error(y, w * pg + (1 - w) * pp) for w in grid])])
        pe = weight * pg + (1 - weight) * pp
        oofs[(scheme, "ensemble")] = pe
        m = metrics(y, pe)
        leaderboard.append({"model": "CarbonVerify Ensemble (PLSR + LightGBM)", "scheme": scheme, "production": True,
                            "description": f"Blend w={weight:.2f} LightGBM / {1-weight:.2f} PLSR", **m})
        print(f"  {'Ensemble':<52} R2={m['r2']:.3f} RMSE={m['rmse']:.3f} (w={weight:.2f})")

    # ---- conformal calibration ----------------------------------------------------------------
    pe_r, pe_s = oofs[("random", "ensemble")], oofs[("spatial", "ensemble")]
    model = SOCModel()
    idx_cal, idx_test = train_test_split(np.arange(len(y)), test_size=0.5, random_state=SEED)
    model.calibrate(pe_r[idx_cal], y[idx_cal], weight)
    hw_test = model.half_width(pe_r[idx_test])
    cov_holdout = float(np.mean(np.abs(y[idx_test] - pe_r[idx_test]) <= hw_test))
    model.calibrate(pe_r, y, weight)  # final quantiles use all OOF residuals
    cov_spatial = float(np.mean(np.abs(y - pe_s) <= model.half_width(pe_s)))
    hw = model.half_width(pe_r)
    print(f"\nConformal 90% PI coverage: held-out {cov_holdout:.3f}, spatial {cov_spatial:.3f}")

    # ---- learning curve (data volume vs accuracy) ------------------------------------------------
    print("Learning curve ...")
    tr_all, te = train_test_split(np.arange(len(y)), test_size=0.2, random_state=SEED)
    curve = []
    for frac in (0.1, 0.2, 0.35, 0.5, 0.75, 1.0):
        rng = np.random.default_rng(SEED)
        tr = rng.choice(tr_all, int(len(tr_all) * frac), replace=False)
        m_p = PLSRegression(min(N_PLS, len(tr) // 10), scale=False).fit(Xs[tr], y[tr])
        m_g = lgb.LGBMRegressor(**{**LGBM_PARAMS, "n_estimators": 400}).fit(T[tr], y[tr])
        p = weight * m_g.predict(T[te]) + (1 - weight) * m_p.predict(Xs[te]).ravel()
        curve.append({"n_train": int(len(tr)), "r2": float(r2_score(y[te], p)),
                      "rmse": float(mean_squared_error(y[te], p) ** 0.5)})

    # ---- final fit ---------------------------------------------------------------------------------
    holdout_path = REGISTRY / "holdout_ids.json"
    holdout = set(json.loads(holdout_path.read_text())) if holdout_path.exists() else set()
    fit_mask = ~df.sample_id.isin(holdout).to_numpy()
    print(f"Fitting final model on {fit_mask.sum()} samples ({len(holdout)} held out for MRV verification) ...")
    model.fit(X[fit_mask], meta[fit_mask], y[fit_mask])
    model.metrics = {r["scheme"]: r for r in leaderboard if r.get("production")}
    model.save()

    vip = vip_scores(model.pls)
    imp = pd.DataFrame({"feature": tree_feature_names(), "gain": model.lgbm.booster_.feature_importance("gain")})
    imp["share"] = imp["gain"] / imp["gain"].sum()

    # in-sample AD + PCA projections for the spectral-space explorer
    ad = model.ad.score(Xs)
    pcs = model.ad.scores_2d(Xs)
    preds = df[["sample_id", "lat", "lon", "year", "depth_upper", "depth_lower", "depth_class", "soc_pct"]].copy()
    preds["oof_soc"] = np.clip(np.expm1(pe_r), 0, None)
    preds["oof_lo"] = np.clip(np.expm1(pe_r - hw), 0, None)
    preds["oof_hi"] = np.expm1(pe_r + hw)
    preds["oof_soc_spatial"] = np.clip(np.expm1(pe_s), 0, None)
    preds["y_log"], preds["oof_log"] = y, pe_r
    preds["pc1"], preds["pc2"] = pcs[:, 0], pcs[:, 1]
    preds["t2_ratio"], preds["q_ratio"], preds["in_domain"] = ad["t2_ratio"], ad["q_ratio"], ad["in_domain"]
    preds["cv_group"] = groups
    preds.to_parquet(GOLD / "predictions_oof.parquet", index=False)

    spark_ml = REPORTS / "spark_ml.json"
    report = {
        "trained_at": pd.Timestamp.utcnow().isoformat(timespec="seconds"),
        "n_samples": int(len(y)), "n_final_fit": int(fit_mask.sum()), "n_holdout_mrv": int(len(holdout)), "n_bands": int(X.shape[1]), "n_covariates": int(G.shape[1]),
        "target": "SOC % (modelled as log1p)",
        "ensemble_weight_lgbm": weight, "n_pls_components": N_PLS,
        "lgbm_params": LGBM_PARAMS,
        "leaderboard": leaderboard,
        "conformal": {"coverage_target": 0.9, "coverage_holdout": cov_holdout, "coverage_spatial": cov_spatial,
                      "bin_edges_log": [None if not np.isfinite(e) else float(e) for e in model.bin_edges],
                      "half_widths_log": model.bin_q.tolist()},
        "learning_curve": curve,
        "vip": {"wavelength": WAVELENGTHS.tolist(), "vip": vip.round(4).tolist(),
                "pls_coef": np.ravel(model.pls.coef_).round(5).tolist()},
        "lgbm_importance": imp.sort_values("gain", ascending=False).head(30).to_dict("records"),
        "meta_importance_share": float(imp[imp.feature.isin(META_FEATURES)]["share"].sum()),
        "ad": {"t2_limit": model.ad.t2_lim, "q_limit": model.ad.q_lim, "n_components": model.ad.n_components,
               "explained_variance": model.ad.pca.explained_variance_ratio_.round(4).tolist(),
               "in_domain_pct": float(ad["in_domain"].mean() * 100)},
        "spatial_groups": int(len(set(groups))),
        "seconds": round(time.time() - t0, 1),
    }
    if spark_ml.exists():
        report["spark_mllib"] = json.loads(spark_ml.read_text())
    (REPORTS / "model_report.json").write_text(json.dumps(report, indent=2))
    print(f"Done in {report['seconds']}s")
    return report


if __name__ == "__main__":
    run()
