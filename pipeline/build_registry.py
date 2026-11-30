"""Stage 0 - Build the simulated carbon-credit project registry from real SS4GG soil samples.

The SS4GG library contains real lab SOC values and NIR spectra but no credit claims, so we
construct MRV *scenarios* from it using a paired re-measurement design (VM0042): real topsoil
samples from one geographic cluster are the baseline plots of a grouped project. Each plot's
monitoring re-measurement is simulated physically from its own baseline spectrum:

    X_m = X_b + g_local * dlog(SOC) + sub-plot heterogeneity + scan noise

where g_local is the empirical spectral response to SOC among the plot's 25 nearest spectral
neighbours, so the soil matrix (clay, minerals) is preserved exactly as in a true re-sample.
Monitoring lab values carry a realistic 4% analytical error. Some scenarios carry deliberate
fraud signatures (recycled spectra, tampered lab values, inflated claims, foreign-instrument
spectra). The verification engine never sees the labels - it must detect every issue from the
submission alone.

All samples used here are written to `holdout_ids.json` and excluded from the production
model's final fit, so the engine always verifies soils it has never been trained on.
"""
import json

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA

from carbonverify.carbon import soc_stock
from carbonverify.config import C_TO_CO2, REGISTRY
from carbonverify.data import load_curated
from carbonverify.features import SPECTRAL_COLS, WAVELENGTHS, snv
from scipy.signal import savgol_filter

RNG = np.random.default_rng(7)

# n = plots (pairs); target = true mean SOC gain in percentage points; factor = developer claim factor
SCENARIOS = [
    dict(id="CV-2024-001", name="Cover-Crop Initiative", developer="Soil Collective Cooperative",
         practice="Winter cover crops", n=20, target=0.30, by=2012, my=2021, area=4200, claim="dev", factor=0.55,
         truth="Honest project, conservative claim"),
    dict(id="CV-2024-002", name="No-Till Transition Program", developer="Regenerative Farms Network",
         practice="Conversion to no-till", n=20, target=0.28, by=2011, my=2020, area=3100, claim="dev", factor=0.5,
         truth="Honest project, conservative claim"),
    dict(id="CV-2024-003", name="Rotational Grazing Carbon Program", developer="Rangeland Carbon Partners",
         practice="Adaptive rotational grazing", n=20, target=0.32, by=2010, my=2020, area=8800, claim="dev", factor=0.55,
         truth="Honest project, conservative claim"),
    dict(id="CV-2024-004", name="Agroforestry Belt", developer="Riverbend Land Trust",
         practice="Alley cropping / agroforestry", n=20, target=0.30, by=2011, my=2021, area=2600, claim="mean", factor=1.0,
         truth="Honest data, but claim uses the mean change with no uncertainty deduction"),
    dict(id="CV-2024-005", name="Regenerative Cropping Aggregation", developer="Sunbelt Carbon Farming LLC",
         practice="Diverse rotations + compost", n=20, target=0.12, by=2012, my=2020, area=6500, claim="dev", factor=3.2,
         truth="Gross over-claim (~3x) and two samples from outside the boundary", outside=2),
    dict(id="CV-2024-006", name="Fields Carbon Pool", developer="NorthStar Offsets Inc.",
         practice="Reduced tillage", n=12, target=0.0, by=2013, my=2021, area=5000, claim="dev", factor=1.0,
         truth="Fraud: monitoring spectra are rescaled copies of baseline samples; lab values inflated", recycle=True),
    dict(id="CV-2024-007", name="Compost Amendment Project", developer="Valley Green Ventures",
         practice="Compost application", n=20, target=0.05, by=2012, my=2020, area=3800, claim="dev", factor=0.95,
         truth="Fraud: monitoring-period lab SOC values inflated by ~45%", tamper=1.45),
    dict(id="CV-2024-008", name="Soil Carbon Bank", developer="BlueLeaf Carbon Co.",
         practice="Nutrient management", n=20, target=0.0, by=2011, my=2020, area=7200, claim="default",
         truth="No real SOC change; claim based on a default emission factor, not measurement"),
    dict(id="CV-2024-009", name="Biochar Quick-Win Pilot", developer="Mesa Ag Analytics",
         practice="Biochar trial", n=5, target=0.25, by=2018, my=2020, area=900, claim="dev", factor=0.9,
         truth="Too few samples and a 2-year period"),
    dict(id="CV-2024-010", name="Buffer-Strip Survey", developer="Lakeshore Conservation District",
         practice="Perennial buffer strips", n=15, target=0.25, by=2012, my=2021, area=1800, claim="dev", factor=0.9,
         truth="Monitoring spectra from an uncalibrated foreign instrument (out of domain)", foreign=True),
    dict(id="CV-2024-011", name="Pasture Restoration", developer="Soil Health Alliance",
         practice="Pasture renovation + liming", n=20, target=0.30, by=2010, my=2019, area=2900, claim="dev", factor=0.6,
         truth="Honest project, conservative claim"),
]


def region_name(lat, lon):
    if lat > 54:
        return "Alaska"
    if lon < -114:
        return "Pacific Northwest" if lat > 42 else "California & Great Basin"
    if lon < -102:
        return "Rocky Mountains"
    if lon < -94:
        return "Great Plains" if lat > 36 else "Southern Plains"
    if lon < -84:
        return "Corn Belt / Midwest" if lat > 37 else "Mid-South & Gulf"
    return "Northeast" if lat > 39 else "Southeast Piedmont"


def foreign_instrument(X):
    """Simulate an uncalibrated spectrometer: curved baseline, gain drift and 10 nm wavelength shift."""
    wl = (WAVELENGTHS - WAVELENGTHS.mean()) / (WAVELENGTHS.max() - WAVELENGTHS.mean())
    shifted = np.roll(X, 5, axis=1)
    shifted[:, :5] = X[:, :1]
    return shifted * 1.15 + 0.25 * wl ** 2 + 0.08 * wl


def remeasure(i, gain_pp, X, soc, Z, rng, het_scale=0.35):
    """Simulated re-measurement of plot i after a true SOC gain of `gain_pp` percentage points."""
    ly = np.log1p(soc)
    d = np.linalg.norm(Z - Z[i], axis=1)
    d[i] = np.inf
    nn = np.argsort(d)[:25]
    yc, Xc = ly[nn] - ly[nn].mean(), X[nn] - X[nn].mean(0)
    g = savgol_filter(Xc.T @ yc / (yc @ yc), 31, 2)            # local d(absorbance)/d(log SOC)
    soc_m = max(0.05, soc[i] + gain_pp)
    k = nn[rng.integers(0, 5)]                                   # sub-plot heterogeneity from a near twin
    het = het_scale * (X[k] - X[i] - g * (ly[k] - ly[i]))
    Xm = X[i] + g * (np.log1p(soc_m) - ly[i]) + het + rng.normal(0, 0.0004, X.shape[1])
    return Xm, soc_m


def developer_claim(rep_b, rep_m, area, factor, mode="dev", buffer=20, leak=5):
    """Developer's own accounting on its paired lab values (one-sided 90% LCB, buffer, leakage).
    mode='mean' skips the uncertainty deduction - a common over-claiming shortcut."""
    d = soc_stock(rep_m) - soc_stock(rep_b)
    se = d.std(ddof=1) / np.sqrt(len(d))
    lcb = d.mean() - stats.t.ppf(0.9, len(d) - 1) * se
    base = d.mean() if mode == "mean" else max(lcb, d.mean() * 0.5)
    return max(0.0, base * area * C_TO_CO2 * (1 - leak / 100) * (1 - buffer / 100) * factor)


def frame(sub, pid, period, year, pair_ids, spectra=None, reported=None, lat=None, lon=None, depth=None, ids=None):
    X = sub[SPECTRAL_COLS].to_numpy() if spectra is None else spectra
    out = pd.DataFrame(X, columns=SPECTRAL_COLS)
    cols = {
        "project_id": pid,
        "sample_id": ids if ids is not None else sub.sample_id.values,
        "period": period, "pair_id": pair_ids,
        "lat": sub.lat.values if lat is None else lat,
        "lon": sub.lon.values if lon is None else lon,
        "depth_upper": sub.depth_upper.values if depth is None else depth[0],
        "depth_lower": sub.depth_lower.values if depth is None else depth[1],
        "year": year,
        "reported_soc_pct": np.round(sub.soc_pct.values if reported is None else reported, 3),
        "source_sample_id": sub.sample_id.values,
    }
    for i, (k, v) in enumerate(cols.items()):
        out.insert(i, k, v)
    return out


def run():
    df = load_curated()
    # mineral agricultural topsoils only (organic/peat soils >8% SOC are not eligible under VM0042)
    pool = df[(df.depth_upper == 0) & (df.depth_lower <= 30) & (df.soc_pct < 8)].reset_index(drop=True)
    Z = PCA(10, random_state=0).fit_transform(snv(pool[SPECTRAL_COLS].to_numpy()))
    Z = Z / Z.std(axis=0)
    soc = pool.soc_pct.to_numpy()

    # finest spatial clustering that still leaves enough baseline plots for every scenario
    need = sorted((sc["n"] for sc in SCENARIOS), reverse=True)
    for k in range(30, 5, -1):
        pool["cluster"] = KMeans(k, n_init=10, random_state=0).fit_predict(pool[["lat", "lon"]])
        sizes = pool.cluster.value_counts()
        ranked = sorted(sizes.tolist(), reverse=True)
        if len(ranked) >= len(need) and all(s >= n for s, n in zip(ranked, need)):
            break
    print(f"  spatial clusters: k={k}")

    # phase 1 - baseline plots (largest requests first, each in the smallest adequate cluster)
    used, used_clusters, assignments = set(), set(), []
    for sc in sorted(SCENARIOS, key=lambda s: -s["n"]):
        cl = min((c for c in sizes.index if c not in used_clusters and sizes[c] >= sc["n"]), key=lambda c: sizes[c])
        used_clusters.add(cl)
        b = RNG.choice(pool.index[pool.cluster == cl].to_numpy(), sc["n"], replace=False)
        used.update(b.tolist())
        assignments.append((sc, cl, b))

    # phase 2 - monitoring re-measurements: nearest spectral twin with SOC = baseline + target gain
    projects, rows = [], []
    jitter = lambda n: RNG.normal(0, 0.0004, n)  # re-sampling the same plot, metres apart
    for sc, cl, b in sorted(assignments, key=lambda a: a[0]["id"]):
        pid = sc["id"]
        pairs = [f"{pid[-3:]}-P{i + 1:02d}" for i in range(len(b))]
        base = frame(pool.loc[b], pid, "baseline", sc["by"], pairs)
        same_plot = dict(lat=pool.loc[b, "lat"].values + jitter(len(b)), lon=pool.loc[b, "lon"].values + jitter(len(b)))
        if sc.get("recycle"):
            Xb = pool.loc[b, SPECTRAL_COLS].to_numpy()
            Xm = Xb * RNG.uniform(0.97, 1.03, (len(b), 1)) + RNG.uniform(-0.02, 0.02, (len(b), 1)) \
                + RNG.normal(0, 0.0003, Xb.shape)
            true_m = soc[b]
            mon = frame(pool.loc[b], pid, "monitoring", sc["my"], pairs, spectra=Xm,
                        reported=soc[b] * RNG.uniform(1.25, 1.4, len(b)),
                        ids=[f"{s}-R" for s in pool.loc[b, "sample_id"]], **same_plot)
        else:
            X_all = pool[SPECTRAL_COLS].to_numpy()
            sims = [remeasure(i, RNG.normal(sc["target"], 0.10), X_all, soc, Z, RNG) for i in b]
            Xm = np.array([x for x, _ in sims])
            true_m = np.array([t for _, t in sims])
            if sc.get("foreign"):
                k_bad = int(len(b) * 0.6)
                Xm[:k_bad] = foreign_instrument(Xm[:k_bad])
            reported = true_m * (1 + RNG.normal(0, 0.04, len(b)))   # 4% lab analytical error
            if sc.get("tamper"):
                reported = reported * sc["tamper"] * RNG.uniform(0.95, 1.05, len(b))
            mon = frame(pool.loc[b], pid, "monitoring", sc["my"], pairs, spectra=Xm, reported=reported,
                        ids=[f"{sid}-M" for sid in pool.loc[b, "sample_id"]], **same_plot)
        if sc.get("outside"):
            far = pool[(pool.cluster != cl) & ~pool.index.isin(list(used))].sample(sc["outside"], random_state=3)
            used.update(far.index.tolist())
            mon = pd.concat([mon, frame(far, pid, "monitoring", sc["my"], [None] * len(far))], ignore_index=True)

        paired = mon[mon.pair_id.notna()]
        rep_b = base.set_index("pair_id").loc[paired.pair_id, "reported_soc_pct"].to_numpy()
        rep_m = paired.reported_soc_pct.to_numpy()
        if sc["claim"] == "default":
            # IPCC-style default factor of 0.45 t C/ha/yr - no measurement behind it
            claimed = 0.45 * (sc["my"] - sc["by"]) * sc["area"] * C_TO_CO2 * 0.95 * 0.80
        else:
            claimed = developer_claim(rep_b, rep_m, sc["area"], sc["factor"], sc["claim"])

        g = pool.loc[b]
        center = [float(g.lat.mean()), float(g.lon.mean())]
        d = np.sqrt(((g.lat - center[0]) * 111) ** 2 + ((g.lon - center[1]) * 111 * np.cos(np.radians(center[0]))) ** 2)
        sub = pd.concat([base, mon], ignore_index=True)
        rows.append(sub)
        projects.append({
            "project_id": pid, "name": f"{region_name(*center)} {sc['name']}", "developer": sc["developer"],
            "practice": sc["practice"], "region": region_name(*center),
            "methodology": "VM0042-aligned paired measure & re-measure",
            "center": [round(center[0], 4), round(center[1], 4)], "radius_km": float(np.ceil(d.max() * 1.15 / 5) * 5),
            "area_ha": sc["area"], "baseline_year": sc["by"], "monitoring_year": sc["my"],
            "claimed_credits_tco2e": round(float(claimed), 0), "buffer_pct": 20.0, "leakage_pct": 5.0,
            "n_samples": int(len(sub)), "submitted": f"{sc['my'] + 1}-0{RNG.integers(1, 9)}-1{RNG.integers(0, 9)}",
            "scenario_truth": sc["truth"],
            "true_gain_pp": round(float(true_m.mean() - soc[b].mean()), 3) if not sc.get("recycle") else 0.0,
            "source": "simulated",
        })

    subs = pd.concat(rows, ignore_index=True)
    subs.to_parquet(REGISTRY / "submissions.parquet", index=False)
    (REGISTRY / "projects.json").write_text(json.dumps(projects, indent=2))
    holdout = sorted(set(subs.source_sample_id))
    (REGISTRY / "holdout_ids.json").write_text(json.dumps(holdout))
    print(f"  {len(projects)} projects, {len(subs)} submitted samples, {len(holdout)} library samples held out")
    for p in projects:
        print(f"  {p['project_id']}  {p['name']:<50} true gain {p['true_gain_pp']:+.2f}pp  "
              f"claim {p['claimed_credits_tco2e']:>9,.0f} t  r={p['radius_km']}km")
    return projects


if __name__ == "__main__":
    run()
