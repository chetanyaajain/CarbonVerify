"""Generate the IEEE paper figures (300 dpi, Times, single-column width 3.45 in) from real pipeline outputs."""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from carbonverify import ledger  # noqa: E402

FIG = ROOT / "paper" / "figures"
FIG.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman"], "font.size": 8,
                     "axes.labelsize": 8, "axes.titlesize": 8, "legend.fontsize": 7, "xtick.labelsize": 7,
                     "ytick.labelsize": 7, "axes.linewidth": 0.6, "lines.linewidth": 1.0, "savefig.dpi": 300,
                     "axes.spines.top": False, "axes.spines.right": False})
COL = 3.45
rep = json.loads((ROOT / "reports" / "model_report.json").read_text())


def save(fig, name):
    fig.tight_layout(pad=0.3)
    fig.savefig(FIG / f"{name}.png", dpi=300)
    plt.close(fig)
    print("saved", name)


# Fig. 3 - spectral signatures + VIP
sig = pd.read_parquet(ROOT / "data/lake/gold/spectral_signatures.parquet").set_index("soc_class")
wl = np.arange(1350, 2551, 2)
cols = [str(w) for w in wl]
fig, (a1, a2) = plt.subplots(2, 1, figsize=(COL, 3.6), sharex=True, gridspec_kw={"height_ratios": [1.3, 1]})
shades = ["#c9b27c", "#a37a3c", "#6d4a1f", "#2e1d0b"]
for c, s in zip(["Low <1%", "Moderate 1-2%", "High 2-4%", "Very high >4%"], shades):
    a1.plot(wl, sig.loc[c, cols].astype(float), color=s, label=f"{c.replace('-', '–')} (n={int(sig.loc[c, 'n'])})")
a1.set_ylabel("Absorbance")
a1.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, fontsize=6.5, handlelength=1.5, columnspacing=1)
a1.text(0.01, 0.95, "(a)", transform=a1.transAxes, va="top")
a2.plot(wl, rep["vip"]["vip"], color="#1f4e8c")
a2.axhline(1, color="0.4", ls="--", lw=0.7)
for k, (nm, lab) in enumerate([(1414, "O–H"), (1915, "H–O–H"), (2206, "Al–OH"), (2310, "C–H")]):
    a2.axvline(nm, color="0.6", lw=0.5, ls=":")
    a2.text(nm, 2.52 if k % 2 == 0 else 2.30, lab, ha="center", fontsize=6.5)
a2.set_ylim(0, 2.7)
a2.set_ylabel("PLSR VIP")
a2.set_xlabel("Wavelength (nm)")
a2.text(0.01, 0.95, "(b)", transform=a2.transAxes, va="top")
save(fig, "fig3_spectra_vip")

# Fig. 4 - observed vs predicted (cross-validated)
d = pd.read_parquet(ROOT / "data/lake/gold/predictions_oof.parquet")
fig, ax = plt.subplots(figsize=(COL, 2.9))
for g, m, c in [("Topsoil 0-30 cm", "o", "#1f4e8c"), ("Subsoil 30-100 cm", "s", "#c0632b"), ("Deep >100 cm", "^", "#3c8c5a")]:
    s = d[d.depth_class == g]
    ax.scatter(np.log1p(s.soc_pct), np.log1p(s.oof_soc), s=5, marker=m, alpha=0.55, color=c, lw=0, label=g.replace("-", "–"))
lim = [0, 3.8]
ax.plot(lim, lim, "k--", lw=0.7)
ax.set_xlim(lim); ax.set_ylim(lim)
ax.set_xlabel("Measured log(1 + SOC%)")
ax.set_ylabel("Predicted log(1 + SOC%)")
r = next(x for x in rep["leaderboard"] if x.get("production") and x["scheme"] == "random")
ax.text(0.04, 0.95, f"$R^2$ = {r['r2']:.3f}\nRMSE = {r['rmse']:.3f}\nRPIQ = {r['rpiq']:.2f}", transform=ax.transAxes, va="top", fontsize=7)
ax.legend(frameon=False, loc="lower right", markerscale=2)
save(fig, "fig4_obs_pred")

# Fig. 5 - R2 random vs spatial
short = {"PLSR (SNV spectra)": "PLSR", "LightGBM (geo-covariates only)": "LGBM, covariates only",
         "Random Forest (PCA spectra + depth)": "RF, PCA spectra", "LightGBM (spectra + depth)": "LGBM, spectra",
         "LightGBM (spectra + depth + location/year)": "LGBM, + location",
         "LightGBM fusion (spectra + 214 covariates)": "LGBM, fusion", "CarbonVerify Ensemble (PLSR + LightGBM)": "Ensemble (ours)"}
names = list(short)
rv = [next(x["r2"] for x in rep["leaderboard"] if x["model"] == n and x["scheme"] == "random") for n in names]
sv = [next(x["r2"] for x in rep["leaderboard"] if x["model"] == n and x["scheme"] == "spatial") for n in names]
fig, ax = plt.subplots(figsize=(COL, 2.6))
y = np.arange(len(names))
ax.barh(y + 0.19, rv, 0.36, color="#1f4e8c", label="Random 5-fold CV")
ax.barh(y - 0.19, sv, 0.36, color="#c9a35a", label="Spatial-block CV")
ax.set_yticks(y, [short[n] for n in names])
ax.invert_yaxis()
ax.set_xlim(0, 1)
ax.set_xlabel("$R^2$ (out-of-fold)")
for i, (a, b) in enumerate(zip(rv, sv)):
    ax.text(a + 0.01, i - 0.19 + 0.38, f"{a:.2f}", va="center", fontsize=6)
    ax.text(b + 0.01, i - 0.19, f"{b:.2f}", va="center", fontsize=6)
ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.4, 1.0), ncol=2)
save(fig, "fig5_r2")

# Fig. 6 - learning curve + scaling (two panels)
lc = rep["learning_curve"]
sc = json.loads((ROOT / "reports/scaling_benchmark.json").read_text())["benchmark"]
fig, (a1, a2) = plt.subplots(1, 2, figsize=(COL, 1.9))
a1.plot([c["n_train"] for c in lc], [c["r2"] for c in lc], "o-", color="#1f4e8c", ms=3)
a1.set_xlabel("Training samples"); a1.set_ylabel("Test $R^2$"); a1.set_ylim(0.6, 0.85)
a1.text(0.03, 0.95, "(a)", transform=a1.transAxes, va="top")
a2.plot([b["rows"] for b in sc], [b["rows_per_sec"] for b in sc], "s-", color="#c0632b", ms=3)
a2.set_xscale("log"); a2.set_yscale("log")
a2.set_xlabel("Spectra per job"); a2.set_ylabel("Spectra / s")
a2.text(0.03, 0.95, "(b)", transform=a2.transAxes, va="top")
save(fig, "fig6_learning_scaling")

# Fig. 7 - paired plots, honest vs tampered
def pairs(pid):
    e = [x for x in ledger.entries() if x["project_id"] == pid]
    rpt = ledger.get_report(min(x["idx"] for x in e))
    s = pd.DataFrame(rpt["samples"])
    b = s[s.period == "baseline"].set_index("pair_id")
    m = s[s.period == "monitoring"].set_index("pair_id")
    return b.join(m, lsuffix="_b", rsuffix="_m", how="inner")


fig, axes = plt.subplots(1, 2, figsize=(COL, 1.95), sharey=False)
for ax, pid, ttl in [(axes[0], "CV-2024-001", "(a) Honest (CV-001)"), (axes[1], "CV-2024-007", "(b) Tampered lab (CV-007)")]:
    j = pairs(pid)
    ax.scatter(j.lab_stock_tc_ha_b, j.lab_stock_tc_ha_m, s=7, color="#1f4e8c", label="Lab (developer)", lw=0)
    ax.scatter(j.stock_tc_ha_b, j.stock_tc_ha_m, s=7, marker="D", color="#c0632b", label="Spectral (engine)", lw=0)
    lo = min(j[["lab_stock_tc_ha_b", "stock_tc_ha_b"]].min().min(), j[["lab_stock_tc_ha_m", "stock_tc_ha_m"]].min().min()) * 0.9
    hi = max(j[["lab_stock_tc_ha_b", "stock_tc_ha_b"]].max().max(), j[["lab_stock_tc_ha_m", "stock_tc_ha_m"]].max().max()) * 1.05
    ax.plot([lo, hi], [lo, hi], "k--", lw=0.6)
    ax.set_xlim(lo, hi); ax.set_ylim(lo, hi)
    ax.set_title(ttl, fontsize=7.5)
    ax.set_xlabel("Baseline (t C ha$^{-1}$)")
axes[0].set_ylabel("Monitoring (t C ha$^{-1}$)")
axes[0].legend(frameon=False, fontsize=6, loc="upper left")
save(fig, "fig7_pairs")


# Full-width diagrams from the project document (title band cropped) + UI screenshot
def crop_title(src, dst, top):
    im = Image.open(src).convert("RGB")
    im = im.crop((0, top, im.width, im.height))
    from PIL import ImageChops
    bbox = ImageChops.difference(im, Image.new("RGB", im.size, (255, 255, 255))).getbbox()
    im.crop((max(0, bbox[0] - 16), max(0, bbox[1] - 16), min(im.width, bbox[2] + 16), min(im.height, bbox[3] + 16))).save(FIG / dst)
    print("saved", dst)


A = ROOT / "video" / "assets"
crop_title(A / "diagram_arch.png", "fig1_architecture.png", 70)
crop_title(A / "diagram_verify.png", "fig2_verification.png", 70)
ui = Image.open(A / "p007.png").convert("RGB")
ui.crop((560, 140, 3820, 2000)).resize((1630, 930), Image.LANCZOS).save(FIG / "fig8_ui.png")
print("saved fig8_ui")
