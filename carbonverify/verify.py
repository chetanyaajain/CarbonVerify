"""Automated MRV (Measurement, Reporting, Verification) engine for soil-carbon credit claims.

Given a project's baseline and monitoring soil samples (NIR spectra + location + depth,
optionally the developer's own lab SOC values) and the credits it claims, the engine
independently re-estimates SOC from the spectra, recomputes the stock change with
uncertainty, derives the conservatively creditable tonnes and reconciles them with the
claim. Eleven rule-based checks look for data-integrity problems and fraud signatures.
"""
import hashlib
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from scipy import stats
from scipy.signal import savgol_filter

from .carbon import bulk_density, net_credits, soc_stock
from .config import (CONFIDENCE, DEFAULT_BUFFER_PCT, DEFAULT_LEAKAGE_PCT, MAX_PLAUSIBLE_RATE,
                     MIN_PERIOD_YEARS, MIN_SAMPLES_PER_PERIOD, REPORTING_DEPTH_CM)
from .features import SPECTRAL_COLS, meta_matrix, snv, spectral_quality

ENGINE_VERSION = "1.0.0"
REQUIRED_COLS = ["sample_id", "period", "lat", "lon", "depth_upper", "depth_lower"] + SPECTRAL_COLS

# weight of each check in the 0-100 risk score (fail = full weight, warn = half)
CHECK_WEIGHTS = {
    "C01": 15, "C02": 8, "C03": 25, "C04": 8, "C05": 10, "C06": 12,
    "C07": 10, "C08": 20, "C09": 12, "C10": 15, "C11": 20,
}
# Spectral models attenuate genuine SOC change (regression dilution: ~35-55% detected in validation),
# so monitoring lab values of an honest project legitimately exceed the spectral estimate a little.
LAB_TOLERANCE_LOG = 0.12
CRITICAL = {"C01", "C03", "C05"}         # a fail here rejects the claim outright
MAJOR = {"C06", "C07", "C08", "C09"}     # a fail here sends the claim to manual audit


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(a))


def _check(cid, name, category, status, detail, value=None):
    return {"id": cid, "name": name, "category": category, "status": status,
            "detail": detail, "value": value, "weight": CHECK_WEIGHTS[cid]}


def find_duplicates(X, ids, dist_thresh=0.005):
    """Pairs of spectra that are (near-)identical - recycled or copy-pasted samples.

    Spectra are smoothed and SNV-normalised, which cancels the rescaling / baseline offset a
    fraudster might apply, then compared by RMS distance. Across the 1,202-sample library the
    closest pair of genuinely different soils is 0.0068 apart, so a 0.005 threshold yields zero
    false hits while catching rescaled, offset and lightly-noised copies (median ~0.004).
    """
    if len(X) < 2:
        return []
    Z = snv(savgol_filter(X, 15, 2, axis=1))
    sq = (Z ** 2).sum(1)
    D = np.sqrt(np.maximum(sq[:, None] + sq[None] - 2 * Z @ Z.T, 0) / Z.shape[1])
    i_idx, j_idx = np.where(np.triu(D < dist_thresh, 1))
    return [(ids[i], ids[j], float(D[i, j])) for i, j in zip(i_idx, j_idx)]


def period_stats(stock):
    """Mean and standard error of predicted stocks. The spread of *predicted* values already
    contains the model's random prediction error, so it is not added a second time."""
    n = len(stock)
    if n == 0:
        return {"n": 0, "mean": np.nan, "sd": np.nan, "se": np.nan}
    sd = float(np.std(stock, ddof=1)) if n > 1 else 0.0
    return {"n": int(n), "mean": float(np.mean(stock)), "sd": sd, "se": sd / np.sqrt(n)}


def stock_change(b, m, col="stock_tc_ha"):
    """Stock change with its standard error and degrees of freedom.

    Paired design (VM0042 re-measurement of the same plots, matched by `pair_id`): differences are
    taken plot by plot, which removes between-plot variability. Otherwise an unpaired Welch test.
    """
    if "pair_id" in b and "pair_id" in m and b["pair_id"].notna().any():
        j = b[["pair_id", col]].merge(m[["pair_id", col]], on="pair_id", suffixes=("_b", "_m"))
        if len(j) >= 3:
            d = j[f"{col}_m"] - j[f"{col}_b"]
            n = len(d)
            return {"design": "paired", "n_pairs": int(n), "delta": float(d.mean()),
                    "se": float(d.std(ddof=1) / np.sqrt(n)), "df": float(n - 1)}
    sb, sm = period_stats(b[col].values), period_stats(m[col].values)
    if min(sb["n"], sm["n"]) < 2:
        return {"design": "unpaired", "n_pairs": 0, "delta": sm["mean"] - sb["mean"], "se": np.nan, "df": np.nan}
    v1, v2 = sb["se"] ** 2, sm["se"] ** 2
    df = (v1 + v2) ** 2 / (v1 ** 2 / (sb["n"] - 1) + v2 ** 2 / (sm["n"] - 1)) if v1 + v2 > 0 else 1.0
    return {"design": "unpaired", "n_pairs": 0, "delta": sm["mean"] - sb["mean"],
            "se": float(np.sqrt(v1 + v2)), "df": float(df)}


def verify_project(project, samples, model):
    """Run the full verification. `samples` is a DataFrame matching REQUIRED_COLS."""
    started = datetime.now(timezone.utc)
    checks = []
    area = float(project["area_ha"])
    buffer_pct = float(project.get("buffer_pct", DEFAULT_BUFFER_PCT))
    leakage_pct = float(project.get("leakage_pct", DEFAULT_LEAKAGE_PCT))
    claimed = float(project["claimed_credits_tco2e"])
    by, my = int(project["baseline_year"]), int(project["monitoring_year"])
    years = my - by

    # ---- C01 schema / completeness -----------------------------------------------------
    missing = [c for c in REQUIRED_COLS if c not in samples.columns]
    periods = set(samples["period"].str.lower()) if "period" in samples else set()
    if missing or not {"baseline", "monitoring"} <= periods:
        detail = (f"Missing columns: {', '.join(missing[:6])}{'...' if len(missing) > 6 else ''}. "
                  if missing else "") + ("Both 'baseline' and 'monitoring' periods are required."
                                         if not {"baseline", "monitoring"} <= periods else "")
        checks.append(_check("C01", "Submission schema & completeness", "Data integrity", "fail", detail))
        return _finalise(project, samples, checks, None, started, aborted=True)
    checks.append(_check("C01", "Submission schema & completeness", "Data integrity", "pass",
                         f"{len(samples)} samples with all {len(REQUIRED_COLS)} required fields; both periods present."))

    s = samples.copy()
    s["period"] = s["period"].str.lower()
    if "year" not in s or s["year"].isna().all():
        s["year"] = np.where(s["period"] == "baseline", by, my)
    X = s[SPECTRAL_COLS].to_numpy(dtype=float)

    # ---- C02 spectral quality ----------------------------------------------------------------
    q = spectral_quality(X)
    bad = ~q["finite"] | ~q["in_range"] | q["flat"] | (q["noise"] > 0.01)
    s["qc_ok"] = ~bad
    pct_bad = bad.mean() * 100
    st = "pass" if pct_bad == 0 else ("warn" if pct_bad <= 10 else "fail")
    checks.append(_check("C02", "Spectral signal quality", "Data integrity", st,
                         f"{bad.sum()} of {len(s)} spectra fail QC (non-finite, out-of-range absorbance, flat or noisy).",
                         round(pct_bad, 1)))
    X = np.nan_to_num(X, nan=0.0)

    # ---- C03 duplicate / recycled spectra ----------------------------------------------------
    dups = find_duplicates(X, s["sample_id"].astype(str).tolist())
    pmap = dict(zip(s["sample_id"].astype(str), s["period"]))
    cross = [d for d in dups if pmap[d[0]] != pmap[d[1]]]
    dup_ids = {d[0] for d in dups} | {d[1] for d in dups}
    s["duplicate"] = s["sample_id"].astype(str).isin(dup_ids)
    if not dups:
        checks.append(_check("C03", "Duplicate / recycled spectra", "Fraud detection", "pass",
                             "No near-identical spectra found across the submission.", 0))
    else:
        checks.append(_check("C03", "Duplicate / recycled spectra", "Fraud detection", "fail",
                             f"{len(dups)} near-identical spectrum pairs ({len(cross)} span baseline vs monitoring) - "
                             "the same physical sample appears to be reported more than once.", len(dups)))

    # ---- C04 spatial integrity ------------------------------------------------------------------
    clat, clon = project["center"]
    radius = float(project.get("radius_km", 25))
    dist = haversine_km(s["lat"].values, s["lon"].values, clat, clon)
    s["dist_km"] = dist
    outside = dist > radius
    st = "pass" if outside.sum() == 0 else ("warn" if outside.mean() <= 0.1 else "fail")
    checks.append(_check("C04", "Samples inside project boundary", "Spatial integrity", st,
                         f"{outside.sum()} sample(s) lie outside the declared {radius:.0f} km project radius "
                         f"(max distance {dist.max():.1f} km).", int(outside.sum())))

    # ---- C05 temporal integrity -----------------------------------------------------------------
    if years <= 0:
        st, det = "fail", f"Monitoring year {my} is not after baseline year {by}."
    elif years < MIN_PERIOD_YEARS:
        st, det = "warn", f"Only {years} yr between baseline and monitoring (min {MIN_PERIOD_YEARS} recommended) - change may be noise."
    else:
        st, det = "pass", f"{years}-year crediting period ({by} -> {my})."
    checks.append(_check("C05", "Crediting-period consistency", "Temporal integrity", st, det, years))

    # ---- independent SOC estimation from spectra --------------------------------------------------
    pred = model.predict(X, meta_matrix(s))
    for k in ("soc_pct", "soc_lo", "soc_hi", "t2_ratio", "q_ratio", "in_domain"):
        s[k] = pred[k]

    # ---- C06 applicability domain ----------------------------------------------------------------
    ood = ~s["in_domain"].values
    st = "pass" if ood.mean() <= 0.05 else ("warn" if ood.mean() <= 0.2 else "fail")
    checks.append(_check("C06", "Spectra within model calibration domain", "Model validity", st,
                         f"{ood.sum()} of {len(s)} spectra fall outside the calibration library's spectral space "
                         "(PCA Hotelling T^2 / Q residual); they are excluded from the stock estimate.",
                         round(ood.mean() * 100, 1)))

    usable = s["qc_ok"] & s["in_domain"] & ~s["duplicate"]
    s["used"] = usable

    # ---- stocks: spectral (independent) and, when supplied, the developer's lab values ---------------------
    s["stock_tc_ha"] = soc_stock(s["soc_pct"], REPORTING_DEPTH_CM)
    s["bd_g_cm3"] = bulk_density(s["soc_pct"])
    has_lab = "reported_soc_pct" in s and s.loc[usable, "reported_soc_pct"].notna().mean() >= 0.8
    if has_lab:
        s["lab_stock_tc_ha"] = soc_stock(s["reported_soc_pct"].astype(float), REPORTING_DEPTH_CM)

    b = s[(s.period == "baseline") & usable]
    m = s[(s.period == "monitoring") & usable]
    sb = period_stats(b["stock_tc_ha"].values)
    sm = period_stats(m["stock_tc_ha"].values)
    spec_chg = stock_change(b, m, "stock_tc_ha")
    lab_chg = stock_change(b.dropna(subset=["lab_stock_tc_ha"]), m.dropna(subset=["lab_stock_tc_ha"]),
                           "lab_stock_tc_ha") if has_lab else None

    # ---- C07 sampling adequacy ---------------------------------------------------------------------
    nmin = min(sb["n"], sm["n"])
    if nmin < 5:
        st = "fail"
    elif nmin < MIN_SAMPLES_PER_PERIOD:
        st = "warn"
    else:
        st = "pass"
    checks.append(_check("C07", "Sampling adequacy", "Statistical rigour", st,
                         f"{sb['n']} baseline / {sm['n']} monitoring usable samples (min {MIN_SAMPLES_PER_PERIOD} per period); "
                         + (f"paired re-measurement design with {spec_chg['n_pairs']} matched plots."
                            if spec_chg["design"] == "paired" else "unpaired design (no plot pairing - lower statistical power)."),
                         nmin))

    # ---- C08 spectral audit of the developer's lab values -------------------------------------------------
    # Differential bias = how much more the monitoring lab values exceed the spectral estimate than the
    # baseline ones do. Spectral models attenuate genuine change (regression dilution, ~50% in our
    # validation), so honest projects show a small positive value; the tolerances allow for that.
    lab = None
    if has_lab:
        r = s[s["reported_soc_pct"].notna() & usable].copy()
        outside_pi = (r["reported_soc_pct"] < r["soc_lo"]) | (r["reported_soc_pct"] > r["soc_hi"])
        s.loc[r.index, "reported_outside_pi"] = outside_pi
        r["bias_log"] = np.log1p(r["reported_soc_pct"].astype(float)) - np.log1p(r["soc_pct"])
        rb, rm = r[r.period == "baseline"], r[r.period == "monitoring"]
        if spec_chg["design"] == "paired":
            j = rb[["pair_id", "bias_log"]].merge(rm[["pair_id", "bias_log"]], on="pair_id", suffixes=("_b", "_m"))
            d = (j["bias_log_m"] - j["bias_log_b"]).to_numpy()
            diff_bias = float(d.mean())
            se_b = float(d.std(ddof=1) / np.sqrt(len(d))) if len(d) > 2 else np.inf
            dof = max(len(d) - 1, 1)
        else:
            diff_bias = float(rm.bias_log.mean() - rb.bias_log.mean()) if len(rb) and len(rm) else 0.0
            se_b = float(np.sqrt(rm.bias_log.var(ddof=1) / len(rm) + rb.bias_log.var(ddof=1) / len(rb)))                 if len(rb) > 2 and len(rm) > 2 else np.inf
            dof = max(len(rb) + len(rm) - 2, 1)
        # H0: excess <= tolerance (what attenuation can explain); H1: lab values inflated beyond it
        pval = float(1 - stats.t.cdf((diff_bias - LAB_TOLERANCE_LOG) / se_b, dof)) if np.isfinite(se_b) and se_b > 0 else 1.0
        frac_m = float(outside_pi[r.period == "monitoring"].mean()) if len(rm) else 0.0
        efficiency = (spec_chg["delta"] / lab_chg["delta"]) if lab_chg and lab_chg["delta"] > 1 else None
        lab = {"n": int(len(r)), "outside_pi_pct": float(outside_pi.mean() * 100), "outside_pi_monitoring_pct": frac_m * 100,
               "differential_bias_log": diff_bias, "p_value": pval, "detection_efficiency": efficiency}
        if pval < 0.01:
            st = "fail"
        elif pval < 0.10 or frac_m > 0.4:
            st = "warn"
        else:
            st = "pass"
        checks.append(_check("C08", "Spectral audit of reported lab SOC", "Fraud detection", st,
                             f"Monitoring-period lab values exceed the independent spectral estimate by "
                             f"{(np.exp(diff_bias)-1)*100:+.1f}% more than baseline values do; tested against a "
                             f"+{(np.exp(LAB_TOLERANCE_LOG)-1)*100:.0f}% tolerance for spectral attenuation of genuine change "
                             f"(one-sided p = {pval:.3g}). {frac_m*100:.0f}% of monitoring lab values "
                             f"fall outside the 90% prediction interval.", round(diff_bias, 3)))
    else:
        checks.append(_check("C08", "Spectral audit of reported lab SOC", "Fraud detection", "warn",
                             "No developer lab values supplied - the conservative spectral estimate is used for crediting."))

    # Hybrid MRV: audited lab measurements are the primary estimate; if they fail the audit (or are
    # absent) the engine falls back to its own, conservative spectral estimate.
    lab_ok = has_lab and lab_chg is not None and checks[-1]["status"] != "fail"
    chg = lab_chg if lab_ok else spec_chg
    basis = "lab (spectrally audited)" if lab_ok else "spectral (independent)"

    # ---- stock change & uncertainty ----------------------------------------------------------------------
    delta, se, df = chg["delta"], chg["se"], chg["df"]
    if np.isfinite(se) and se > 0:
        tcrit = float(stats.t.ppf(CONFIDENCE, df))
        lcb = delta - tcrit * se
        p_gain = float(1 - stats.t.cdf(delta / se, df))
        mdd = float((stats.t.ppf(CONFIDENCE, df) + stats.t.ppf(0.8, df)) * se)
    else:
        tcrit, lcb, p_gain, mdd = np.nan, -np.inf, 1.0, np.nan
    rate = delta / years if years > 0 else np.nan

    # ---- C09 biophysical plausibility --------------------------------------------------------------------
    if np.isnan(rate):
        st, det = "warn", "Rate undefined (invalid crediting period)."
    elif rate > MAX_PLAUSIBLE_RATE:
        st, det = "fail", (f"Estimated gain of {rate:.2f} t C/ha/yr exceeds the {MAX_PLAUSIBLE_RATE} t C/ha/yr "
                           "upper bound reported for agricultural management changes.")
    elif rate > MAX_PLAUSIBLE_RATE * 0.75:
        st, det = "warn", f"Estimated gain of {rate:.2f} t C/ha/yr is near the plausible upper bound."
    else:
        st, det = "pass", f"Estimated rate {rate:.2f} t C/ha/yr is within the plausible range."
    checks.append(_check("C09", "Biophysical plausibility of sequestration rate", "Model validity", st, det,
                         None if np.isnan(rate) else round(rate, 3)))

    # ---- C10 statistical significance --------------------------------------------------------------------
    st = "pass" if p_gain < 0.10 else ("warn" if p_gain < 0.25 else "fail")
    checks.append(_check("C10", "Statistically significant SOC gain", "Statistical rigour", st,
                         f"Stock change {delta:+.2f} +/- {se:.2f} t C/ha (SE, {basis} basis); one-sided p = {p_gain:.3g} for a gain.",
                         round(p_gain, 4)))

    credits = net_credits(lcb, area, buffer_pct, leakage_pct)
    uncertainty_ded = max(0.0, (max(delta, 0) - max(lcb, 0))) * area * 44 / 12
    verifiable = credits["net_tco2e"]

    # ---- C11 claim reconciliation --------------------------------------------------------------------------
    ratio = claimed / verifiable if verifiable > 0 else (np.inf if claimed > 0 else 1.0)
    if ratio <= 1.05:
        st, det = "pass", f"Claim of {claimed:,.0f} t CO2e is supported (verifiable {verifiable:,.0f} t CO2e)."
    elif ratio <= 1.5:
        st, det = "warn", (f"Claim exceeds verifiable removals by {(ratio-1)*100:.0f}% "
                           f"({claimed:,.0f} vs {verifiable:,.0f} t CO2e).")
    else:
        st, det = "fail", (f"Claim of {claimed:,.0f} t CO2e is {'not supported at all' if verifiable <= 0 else f'{ratio:.1f}x the verifiable amount'} "
                           f"(verifiable {verifiable:,.0f} t CO2e).")
    checks.append(_check("C11", "Claimed vs verifiable credits", "Claim reconciliation", st, det,
                         None if not np.isfinite(ratio) else round(ratio, 3)))

    accounting = {
        "reporting_depth_cm": REPORTING_DEPTH_CM, "years": years, "area_ha": area,
        "baseline": sb, "monitoring": sm,
        "basis": basis, "design": chg["design"], "n_pairs": chg["n_pairs"],
        "mdd_tc_ha": None if np.isnan(mdd) else mdd,
        "spectral_delta_tc_ha": spec_chg["delta"], "spectral_se_tc_ha": spec_chg["se"],
        "lab_delta_tc_ha": lab_chg["delta"] if lab_chg else None, "lab_se_tc_ha": lab_chg["se"] if lab_chg else None,
        "delta_tc_ha": delta, "se_tc_ha": se, "df": None if np.isnan(df) else float(df),
        "t_crit": None if np.isnan(tcrit) else tcrit, "lcb_tc_ha": float(lcb) if np.isfinite(lcb) else None,
        "rate_tc_ha_yr": None if np.isnan(rate) else rate, "p_gain": p_gain,
        "confidence": CONFIDENCE, "buffer_pct": buffer_pct, "leakage_pct": leakage_pct,
        "potential_tco2e": max(delta, 0) * area * 44 / 12,
        "uncertainty_deduction_tco2e": uncertainty_ded,
        **credits, "verifiable_tco2e": verifiable, "claimed_tco2e": claimed,
        "claim_ratio": None if not np.isfinite(ratio) else ratio, "lab": lab,
    }
    return _finalise(project, s, checks, accounting, started)


def _finalise(project, s, checks, acc, started, aborted=False):
    fails = {c["id"] for c in checks if c["status"] == "fail"}
    warns = {c["id"] for c in checks if c["status"] == "warn"}
    claimed = float(project["claimed_credits_tco2e"])
    reasons = []
    if aborted or fails & CRITICAL:
        verdict = "REJECTED"
        reasons = [c["name"] for c in checks if c["id"] in fails & CRITICAL] or ["Submission incomplete"]
    elif acc["verifiable_tco2e"] <= 0 and claimed > 0:
        verdict = "REJECTED"
        reasons = ["No statistically demonstrable SOC removal"]
    elif fails & MAJOR or "C11" in fails:
        verdict = "FLAGGED"
        reasons = [c["name"] for c in checks if c["id"] in fails]
    elif "C11" in warns:
        verdict = "ADJUSTED"
        reasons = ["Issuance capped at the verifiable amount"]
    else:
        verdict = "VERIFIED"
    if verdict == "VERIFIED" and fails:
        verdict = "FLAGGED"
        reasons = [c["name"] for c in checks if c["id"] in fails]

    risk = sum(c["weight"] for c in checks if c["status"] == "fail") + \
        sum(c["weight"] / 2 for c in checks if c["status"] == "warn")
    risk = int(round(min(100, risk * 100 / 80)))

    if acc is None:
        issuable = 0.0
    elif verdict == "VERIFIED":
        issuable = min(claimed, acc["verifiable_tco2e"])
    elif verdict == "ADJUSTED":
        issuable = acc["verifiable_tco2e"]
    else:
        issuable = 0.0

    cols = ["sample_id", "period", "lat", "lon", "depth_upper", "depth_lower", "year", "reported_soc_pct",
            "soc_pct", "soc_lo", "soc_hi", "stock_tc_ha", "bd_g_cm3", "t2_ratio", "q_ratio", "in_domain",
            "qc_ok", "duplicate", "dist_km", "used", "reported_outside_pi", "pair_id", "lab_stock_tc_ha"]
    table = s[[c for c in cols if c in s.columns]].copy()
    table = table.replace({np.nan: None})
    report = {
        "engine_version": ENGINE_VERSION,
        "verified_at": started.isoformat(timespec="seconds"),
        "project": {k: v for k, v in project.items() if k != "samples"},
        "verdict": verdict,
        "reasons": reasons,
        "risk_score": risk,
        "issuable_tco2e": issuable,
        "checks": checks,
        "accounting": acc,
        "samples": json.loads(table.to_json(orient="records")),
    }
    report["report_hash"] = report_hash(report)
    return report


def report_hash(report):
    body = {k: v for k, v in report.items() if k != "report_hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=_jsonable).encode()).hexdigest()


def _jsonable(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return str(o)


def to_json_safe(obj):
    return json.loads(json.dumps(obj, default=_jsonable, allow_nan=True).replace("NaN", "null")
                      .replace("-Infinity", "null").replace("Infinity", "null"))
