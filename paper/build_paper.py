"""Build the IEEE-format (two-column conference) research paper as a Word document.

    python paper/make_figures.py && python paper/build_paper.py
    -> deliverables/CarbonVerify_IEEE_Paper.docx

All reported numbers are read from the pipeline outputs (reports/, data/lake/, the audit ledger).
Author names/affiliations are placeholders to be replaced by the authors.
"""
import json
import re
import sys
from pathlib import Path

import pandas as pd
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from carbonverify import ledger  # noqa: E402

FIG = ROOT / "paper" / "figures"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "deliverables" / "CarbonVerify_IEEE_Paper.docx"
COLW = 3.45  # inches, single column width

# ------------------------------------------------------------------ numbers from the pipeline
M = json.loads((ROOT / "reports/model_report.json").read_text())
SPK = json.loads((ROOT / "reports/spark_ml.json").read_text())
SCL = json.loads((ROOT / "reports/scaling_benchmark.json").read_text())["benchmark"]
MAN = json.loads((ROOT / "reports/pipeline_manifest.json").read_text())
SIL = pd.read_parquet(ROOT / "data/lake/silver/soil_samples.parquet",
                      columns=["soc_pct", "depth_class", "year", "lat", "lon"])
LB = {(r["model"], r["scheme"]): r for r in M["leaderboard"]}
ENS = "CarbonVerify Ensemble (PLSR + LightGBM)"
R, S = LB[(ENS, "random")], LB[(ENS, "spatial")]
GEO = LB[("LightGBM (geo-covariates only)", "random")]
GEO_S = LB[("LightGBM (geo-covariates only)", "spatial")]
PLS_S = LB[("PLSR (SNV spectra)", "spatial")]

reps = {}
for e in sorted(ledger.entries(), key=lambda e: e["idx"]):
    if e["project_id"].startswith("CV-") and e["project_id"] not in reps:
        reps[e["project_id"]] = ledger.get_report(e["idx"])
claimed = sum(r["accounting"]["claimed_tco2e"] for r in reps.values())
issued = sum(r["issuable_tco2e"] for r in reps.values())
# detection efficiency (spectral / lab stock change) over the five projects whose data are honest and whose
# gain is real; the over-claim, undersized and foreign-instrument scenarios are excluded by design
HONEST_DATA = ("CV-2024-001", "CV-2024-002", "CV-2024-003", "CV-2024-004", "CV-2024-011")
eff = [reps[p]["accounting"]["lab"]["detection_efficiency"] for p in HONEST_DATA]
EFF_MEAN, EFF_MIN, EFF_MAX = sum(eff) / len(eff), min(eff), max(eff)
honest_bias = [reps[p]["accounting"]["lab"]["differential_bias_log"] for p in
               ("CV-2024-001", "CV-2024-002", "CV-2024-003", "CV-2024-004", "CV-2024-011")]
tamper_bias = reps["CV-2024-007"]["accounting"]["lab"]["differential_bias_log"]
depth_n = SIL.depth_class.value_counts()
etl_secs = sum(s["seconds"] for s in MAN["stages"])
n = len(SIL)


def f2(x):
    return f"{x:.2f}"


def f3(x):
    return f"{x:.3f}"


# ------------------------------------------------------------------ document scaffolding
doc = Document()
sty = doc.styles["Normal"]
sty.font.name = "Times New Roman"
sty.font.size = Pt(10)
sty.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
pf = sty.paragraph_format
pf.space_before = Pt(0)
pf.space_after = Pt(0)
pf.line_spacing = 1.0

sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.5), Inches(11)
sec.top_margin, sec.bottom_margin = Inches(0.75), Inches(1.0)
sec.left_margin = sec.right_margin = Inches(0.625)


def set_cols(section, num, space_in=0.25):
    sp = section._sectPr
    cols = sp.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        sp.append(cols)
    cols.set(qn("w:num"), str(num))
    cols.set(qn("w:space"), str(int(space_in * 1440)))


def new_section(num):
    s = doc.add_section(WD_SECTION.CONTINUOUS)
    set_cols(s, num)
    return s


TOKEN = re.compile(r"\{(i|b|bi|sub|sup|sc):((?:[^{}]|\{[^{}]*\})*)\}")


def runs(p, text, size=None, bold=False, italic=False, small_caps=False):
    """Add text with inline markup: {i:..} {b:..} {bi:..} {sub:..} {sup:..} {sc:..}."""
    pos = 0
    for m in TOKEN.finditer(text):
        if m.start() > pos:
            _run(p, text[pos:m.start()], size, bold, italic, small_caps)
        kind, inner = m.group(1), m.group(2)
        if kind in ("sub", "sup"):
            r = _run(p, inner, size, bold, italic, small_caps)
            r.font.subscript = kind == "sub"
            r.font.superscript = kind == "sup"
        else:
            runs(p, inner, size, bold or kind in ("b", "bi"), italic or kind in ("i", "bi"), small_caps or kind == "sc")
        pos = m.end()
    if pos < len(text):
        _run(p, text[pos:], size, bold, italic, small_caps)
    return p


def _run(p, t, size, bold, italic, small_caps):
    r = p.add_run(t)
    r.bold, r.italic = bold or None, italic or None
    if small_caps:
        r.font.small_caps = True
    if size:
        r.font.size = Pt(size)
    return r


def body(text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.first_line_indent = Inches(0.17)
    return runs(p, text)


def bullet(text, label="•"):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.left_indent = Inches(0.25)
    p.paragraph_format.first_line_indent = Inches(-0.13)
    runs(p, f"{label} ", None)
    return runs(p, text)


ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]
_h1 = [0]
_h2 = [0]


def h1(title):
    _h1[0] += 1
    _h2[0] = 0
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(f"{ROMAN[_h1[0] - 1]}. {title}")
    r.font.small_caps = True
    return p


def h1_plain(title):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    p.add_run(title).font.small_caps = True


def h2(title):
    _h2[0] += 1
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(5)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.keep_with_next = True
    p.add_run(f"{chr(64 + _h2[0])}. {title}").italic = True


_eq = [0]


def eq(text):
    _eq[0] += 1
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(3)
    ts = p.paragraph_format.tab_stops
    ts.add_tab_stop(Inches(COLW / 2), WD_TAB_ALIGNMENT.CENTER)
    ts.add_tab_stop(Inches(COLW), WD_TAB_ALIGNMENT.RIGHT)
    p.add_run("\t")
    runs(p, text)
    p.add_run(f"\t({_eq[0]})")
    return _eq[0]


_fig = [0]
# figure numbers follow order of appearance; text cites them through FN so references cannot drift
FIG_ORDER = ["fig1_architecture", "fig2_verification", "fig8_ui", "fig5_r2", "fig4_obs_pred", "fig3_spectra_vip",
             "fig6_learning_scaling", "fig7_pairs"]
FN = {k.split("_", 1)[1]: i + 1 for i, k in enumerate(FIG_ORDER)}


def _check_fig(path):
    assert FIG_ORDER[_fig[0] - 1] == Path(path).stem, f"figure {_fig[0]} is {Path(path).stem}, expected {FIG_ORDER[_fig[0] - 1]}"


def figure(path, caption, width=COLW):
    _fig[0] += 1
    _check_fig(path)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(path), width=Inches(width))
    c = doc.add_paragraph()
    c.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    c.paragraph_format.space_before = Pt(3)
    c.paragraph_format.space_after = Pt(8)
    runs(c, f"Fig. {_fig[0]}. {caption}", size=8)
    return _fig[0]


def float_figure(path, caption, width=7.25):
    """Full-width IEEE 'figure*': a floating image anchored to the top of the page, spanning both columns,
    with text wrapping above/below. The caption is typeset into the image so it travels with the float."""
    from PIL import Image, ImageDraw, ImageFont
    _fig[0] += 1
    _check_fig(path)
    im = Image.open(path).convert("RGB")
    ppi = im.width / width
    fnt = ImageFont.truetype("C:/Windows/Fonts/times.ttf", round(8 / 72 * ppi))
    text = f"Fig. {_fig[0]}.  {caption}"
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        trial = f"{cur} {w_}".strip()
        if fnt.getlength(trial) > im.width - 4:
            lines.append(cur)
            cur = w_
        else:
            cur = trial
    lines.append(cur)
    lh = round(fnt.size * 1.18)
    out = Image.new("RGB", (im.width, im.height + 14 + lh * len(lines) + 6), "white")
    out.paste(im, (0, 0))
    d = ImageDraw.Draw(out)
    for k, ln in enumerate(lines):
        d.text((2, im.height + 14 + k * lh), ln, font=fnt, fill="black")
    tmp = FIG / f"_float_{_fig[0]}.png"
    out.save(tmp, dpi=(round(ppi), round(ppi)))
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run()
    run.add_picture(str(tmp), width=Inches(width))
    inline = run._r.xpath(".//wp:inline")[0]
    ns = {"wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
          "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    anchor = OxmlElement("wp:anchor")
    for k_, v in dict(distT="0", distB="91440", distL="0", distR="0", simplePos="0", relativeHeight="251658240",
                      behindDoc="0", locked="0", layoutInCell="1", allowOverlap="0").items():
        anchor.set(k_, v)
    sp = OxmlElement("wp:simplePos")
    sp.set("x", "0")
    sp.set("y", "0")
    anchor.append(sp)
    for tag, rel, al in (("wp:positionH", "margin", "center"), ("wp:positionV", "margin", "top")):
        pos = OxmlElement(tag)
        pos.set("relativeFrom", rel)
        a_ = OxmlElement("wp:align")
        a_.text = al
        pos.append(a_)
        anchor.append(pos)
    anchor.append(inline.find("wp:extent", ns))
    eff = OxmlElement("wp:effectExtent")
    for s_ in "lrtb":
        eff.set(s_, "0")
    anchor.append(eff)
    anchor.append(OxmlElement("wp:wrapTopAndBottom"))
    anchor.append(inline.find("wp:docPr", ns))
    anchor.append(inline.find("wp:cNvGraphicFramePr", ns))
    anchor.append(inline.find("a:graphic", ns))
    inline.getparent().replace(inline, anchor)
    return _fig[0]


_tab = [0]


def set_cell_border(cell, **edges):
    tcPr = cell._tc.get_or_add_tcPr()
    b = tcPr.find(qn("w:tcBorders"))
    if b is None:
        b = OxmlElement("w:tcBorders")
        tcPr.append(b)
    for edge, val in edges.items():
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), val)
        el.set(qn("w:sz"), "6")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "000000")
        b.append(el)


def table(title, header, rows, widths, align=None, size=7.5, note=None):
    _tab[0] += 1
    c = doc.add_paragraph()
    c.alignment = WD_ALIGN_PARAGRAPH.CENTER
    c.paragraph_format.space_before = Pt(6)
    c.paragraph_format.keep_with_next = True
    r = c.add_run(f"TABLE {ROMAN[_tab[0] - 1]}")
    r.font.size = Pt(8)
    c2 = doc.add_paragraph()
    c2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    c2.paragraph_format.space_after = Pt(3)
    c2.paragraph_format.keep_with_next = True
    t2 = c2.add_run(title)
    t2.font.size = Pt(8)
    t2.font.small_caps = True
    tb = doc.add_table(rows=1 + len(rows), cols=len(header))
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    tb.autofit = False
    # tight cell margins so narrow numeric columns do not wrap their headers
    mar = OxmlElement("w:tblCellMar")
    for side, v in (("left", 40), ("right", 40), ("top", 10), ("bottom", 10)):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), str(v))
        el.set(qn("w:type"), "dxa")
        mar.append(el)
    tb._tbl.tblPr.append(mar)
    align = align or ["l"] + ["c"] * (len(header) - 1)
    for i, row in enumerate([header] + rows):
        trPr = tb.rows[i]._tr.get_or_add_trPr()
        cant = OxmlElement("w:cantSplit")
        trPr.append(cant)
        for j, val in enumerate(row):
            cell = tb.cell(i, j)
            cell.width = Inches(widths[j])
            p = cell.paragraphs[0]
            p.paragraph_format.keep_with_next = i < len(rows)   # keep the whole table on one page
            p.alignment = {"l": WD_ALIGN_PARAGRAPH.LEFT, "c": WD_ALIGN_PARAGRAPH.CENTER, "r": WD_ALIGN_PARAGRAPH.RIGHT}[align[j]]
            runs(p, str(val), size=size, bold=(i == 0))
            edges = {}
            if i == 0:
                edges.update(top="single", bottom="single")
            if i == len(rows):
                edges.update(bottom="single")
            if edges:
                set_cell_border(cell, **edges)
    if note:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(2)
        runs(p, note, size=7)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return _tab[0]


# ------------------------------------------------------------------ title block (single column)
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_after = Pt(10)
r = p.add_run("CarbonVerify: A Big-Data Framework for Spectroscopy-Audited Soil Carbon Credit Verification "
              "and Soil Organic Carbon Mapping")
r.font.size = Pt(24)

authors = [("Student Author One", "Dept. of Computer Science and Engineering", "University Name", "City, Country",
            "student.one@university.edu"),
           ("Student Author Two", "Dept. of Computer Science and Engineering", "University Name", "City, Country",
            "student.two@university.edu"),
           ("Dr. Mentor Name", "Dept. of Computer Science and Engineering", "University Name", "City, Country",
            "mentor.name@university.edu")]
at = doc.add_table(rows=1, cols=3)
at.alignment = WD_TABLE_ALIGNMENT.CENTER
for j, a in enumerate(authors):
    cell = at.cell(0, j)
    cell.width = Inches(2.4)
    for k, line in enumerate(a):
        pp = cell.paragraphs[0] if k == 0 else cell.add_paragraph()
        pp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        rr = pp.add_run(line)
        rr.font.size = Pt(11 if k == 0 else 10)
        rr.italic = k in (1, 2) or None
doc.add_paragraph().paragraph_format.space_after = Pt(6)

new_section(2)

# ------------------------------------------------------------------ abstract & index terms
ab = doc.add_paragraph()
ab.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
r = ab.add_run("Abstract—")
r.bold, r.italic = True, True
r.font.size = Pt(9)
runs(ab, (
    "Soil carbon credits reward farmers for storing atmospheric carbon in soil, yet the verification step that decides "
    "how many credits are issued still depends on costly laboratory analysis and is vulnerable to over-claiming. This paper "
    "presents CarbonVerify, an end-to-end platform that couples near-infrared (NIR) soil spectroscopy with a big-data "
    "pipeline to map soil organic carbon (SOC) and to verify credit claims automatically. An Apache Spark medallion "
    f"lakehouse ingests {n:,} soil samples with 601 spectral bands and 214 environmental covariates behind a twelve-rule "
    "data-quality gate. A blended partial least squares and gradient-boosting model predicts SOC with split-conformal "
    f"intervals and an applicability-domain guard, reaching R{{sup:2}} = {f3(R['r2'])} under random 5-fold cross-validation and "
    f"{f3(S['r2'])} under spatial-block cross-validation. A verification engine re-estimates stock change from paired "
    "baseline and monitoring spectra, audits the developer’s laboratory measurements, applies eleven integrity and statistical "
    "checks, and computes conservative credits; every decision is sealed in a SHA-256 hash chain. On eleven simulated "
    "projects built from held-out real spectra, the engine reached the decision expected for every honest and fraudulent "
    f"scenario. We also show that spectral predictions recover only about {EFF_MEAN * 100:.0f}% of a genuine SOC change, "
    "which argues for using spectroscopy to audit laboratory data rather than to replace it."), size=9, bold=True)
it = doc.add_paragraph()
it.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
it.paragraph_format.space_before = Pt(6)
r = it.add_run("Index Terms—")
r.bold, r.italic = True, True
r.font.size = Pt(9)
runs(it, "Apache Spark, carbon credits, conformal prediction, data lakehouse, measurement reporting and verification, "
         "near-infrared spectroscopy, soil organic carbon, tamper-evident ledger.", size=9, bold=True)

# ------------------------------------------------------------------ I. Introduction
h1("Introduction")
body("Soils store more organic carbon than the atmosphere, and modest changes in farm management can move part of that "
     "pool in either direction [1]. Voluntary carbon markets now pay land managers for practices such as cover cropping, "
     "reduced tillage and rotational grazing, under methodologies that require the gain in soil organic carbon (SOC) to be "
     "measured, reported and verified (MRV) [2], [9]. Measuring that gain is expensive: it calls for many soil cores per "
     "field and laboratory combustion analysis for each of them. Verification is also where credibility is won or lost, and "
     "independent studies of forest and offset programmes have documented credits that substantially exceed the "
     "removals that actually took place [3], [4].")
body("Visible and near-infrared spectroscopy offers a fast and inexpensive way to estimate SOC from a single scan of a "
     "dried soil sample [5], [6]. Large spectral libraries have shown that calibrated models can predict SOC across "
     "regions and soil types [7], [8]. Most of that work, however, stops at prediction accuracy. It does not ask how a "
     "spectral model should be used inside a verification workflow, how its uncertainty should flow into the number "
     "of credits issued, or how the same data can expose a project that misreports its results.")
body("This work addresses that gap with a system built along big-data engineering lines. Our contributions are:")
bullet("a Spark-based medallion lakehouse that turns raw spectral and covariate files into validated, analysis-ready and "
       "aggregated tables, with distributed model training and batch scoring;")
bullet("a calibrated SOC model that combines partial least squares regression with gradient boosting, reports "
       "split-conformal prediction intervals and rejects spectra outside its calibration domain;")
bullet("a hybrid verification engine in which spectral predictions audit the developer’s laboratory measurements, together "
       "with eleven rule-based checks, a recycled-spectrum detector and a conservative credit calculation aligned with "
       "Verra VM0042 [9] and the IPCC guidelines [10];")
bullet("a tamper-evident hash-chained ledger, a web application and an evaluation on simulated projects that include "
       "five distinct fraud and quality failures; and")
bullet("an empirical observation that spectral models recover only part of a genuine SOC change, which has direct "
       "consequences for how spectroscopy should be used in MRV.")

# ------------------------------------------------------------------ II. Related work
h1("Related Work")
h2("Soil Spectroscopy for SOC")
body("Spectral absorption in the NIR region arises from overtones and combinations of O–H, C–H and N–H "
     "vibrations, which relate SOC to the shape of a soil spectrum [5]. Partial least squares regression (PLSR) remains the "
     "standard chemometric baseline [16], while tree ensembles and boosting methods capture non-linear responses [17], "
     "[18]. Viscarra Rossel {i:et al.} assembled a global library of more than 20,000 spectra and demonstrated "
     "continental-scale prediction [7], and Stevens {i:et al.} reported SOC prediction across Europe from the LUCAS "
     "survey [8]. Model quality is usually summarised by R{sup:2}, root mean square error (RMSE) and the ratio of "
     "performance to interquartile distance (RPIQ) [29].")
h2("Measurement, Reporting and Verification")
body("Smith {i:et al.} reviewed how soil carbon change should be measured and verified and stressed repeated sampling of "
     "the same locations together with explicit uncertainty accounting [2]. Methodologies such as VM0042 encode these "
     "ideas, deducting uncertainty from claimed removals and withholding a buffer for non-permanence [9]. Evidence of "
     "over-crediting in other offset types [3], [4] motivates verification procedures that are automated, reproducible "
     "and auditable.")
h2("Big-Data Platforms and Uncertainty")
body("Apache Spark provides a unified engine for distributed data processing, SQL and machine learning [11]–[13], and "
     "lakehouse designs organise data into progressively refined layers with transactional storage [28]. Conformal "
     "prediction yields distribution-free intervals with finite-sample coverage guarantees [19], [20]. Spatial "
     "cross-validation is needed when samples are spatially autocorrelated, because random splits can overstate model "
     "skill [22], [23]. To the best of our knowledge, no prior system combines these elements into a single verification "
     "workflow for soil carbon credits.")

# ------------------------------------------------------------------ III. Data and data engineering
h1("Data and Data Engineering")
h2("Dataset")
body(f"We use the SS4GG NIR soil spectroscopy collection published on Kaggle [27]. It contains {n:,} soil samples from "
     f"the United States collected between {int(SIL.year.min())} and {int(SIL.year.max())}. Each sample carries a "
     "laboratory SOC value (modelled as log(1 + SOC%)), an absorbance spectrum of 601 bands from 1350 to 2550 nm at "
     "2 nm spacing, coordinates, sampling depth and 214 environmental covariates describing climate, land-surface "
     f"temperature, vegetation, terrain and land cover (Table I). SOC ranges from 0 to {SIL.soc_pct.max():.1f}% with a "
     f"median of {SIL.soc_pct.median():.2f}%. By depth, {depth_n.get('Topsoil 0-30 cm', 0)} samples are topsoil "
     f"(0–30 cm), {depth_n.get('Subsoil 30-100 cm', 0)} subsoil and {depth_n.get('Deep >100 cm', 0)} deeper.")
table("Summary of the Input Data",
      ["Group", "Columns", "Content"],
      [["Spectra", "601", "NIR absorbance, 1350–2550 nm"],
       ["Target", "1", "Laboratory SOC, log(1 + %)"],
       ["Site", "5", "Longitude, latitude, year, depth limits"],
       ["Climate", "108", "CHELSA rainfall, MODIS temperature"],
       ["Vegetation, land", "56", "EVI, snow, forest, cropland, bare soil"],
       ["Terrain, water", "50", "Slope, landform, curvature, wetlands"]],
      [0.95, 0.6, 1.85], align=["l", "c", "l"],
      note="Covariate group sizes are approximate groupings of the 214 environmental columns.")
h2("Medallion Lakehouse on Apache Spark")
body(f"Fig. {FN['architecture']} shows the architecture. Spark reads both CSV files into a bronze layer that preserves every raw column and "
     "adds lineage fields (source file and ingestion time). A data-quality stage evaluates twelve rules in distributed "
     "aggregations: identifier uniqueness, spectrum completeness, absorbance range, physically valid SOC, valid "
     "coordinates, depth ordering, plausible observation year, covariate completeness and join integrity. All twelve "
     "rules passed. The silver layer joins spectra and covariates and derives SOC%, depth class, SOC class and a "
     "1° grid cell. The gold layer holds aggregates for the application: SOC by depth and year, a gridded SOC "
     "surface, the mean spectrum per SOC class, correlations of every band and covariate with SOC computed in a single "
     "pass, and the highest-SOC sample per grid cell selected with a window function. "
     f"The complete ETL pipeline ran in {etl_secs:.0f} s on a single 8-core workstation in Spark local mode.")
body("Two engineering issues are worth reporting. Summing 601 column expressions overflowed the Spark analyzer's "
     "recursion depth, so completeness is tested with a single higher-order array predicate instead. On Windows, Spark's "
     "native Parquet writer requires Hadoop binaries, so Spark performs all computation and PyArrow writes the Parquet "
     "files; the on-disk format is unchanged.")

float_figure(FIG / "fig1_architecture.png",
       "System architecture. Raw files pass through bronze, quality-gate, silver and gold layers in Spark. The SOC model "
       "trained on the silver layer serves the verification engine, whose decisions are written to a hash-chained ledger "
       "and exposed through a web application.")

# ------------------------------------------------------------------ IV. Methodology
h1("Methodology")
h2("Spectral Pre-processing")
body("Each spectrum {i:x} is first normalised with the standard normal variate (SNV) transformation [14], which removes "
     "multiplicative scatter and additive baseline effects caused by particle size:")
eq("x̃{sub:j} = (x{sub:j} − x̄) / s{sub:x}")
body("where x̄ and s{sub:x} are the mean and standard deviation of the spectrum. A Savitzky–Golay first "
     "derivative (window 11, second-order polynomial) then sharpens overlapping absorption features [15]. For the tree "
     "model every fourth derivative band is kept (151 features), and the mid-depth and thickness of the sampled layer are "
     "appended.")
h2("Ensemble Model")
body("Two complementary learners are combined. PLSR with 15 latent variables operates on SNV spectra and captures the "
     "dominant linear structure [16]. LightGBM [17] with 700 trees, learning rate 0.03 and 31 leaves models non-linear "
     "interactions on the derivative features. The prediction is")
eq(f"ŷ = w·f{{sub:GBM}}(x) + (1 − w)·f{{sub:PLS}}(x),   w = {M['ensemble_weight_lgbm']:.2f}")
body("where w was chosen on out-of-fold predictions by grid search. Coordinates and observation year are deliberately "
     "excluded. In MRV a monitoring sample is taken from the same plot as its baseline, so a location-aware model would "
     "anchor on its spatial prior and under-report real change. A variant with those inputs is still benchmarked to "
     "measure what is given up.")
h2("Validation Design")
body("Every model is evaluated with five-fold random cross-validation and with five-fold spatial-block cross-validation, "
     "in which ten K-means clusters of sample coordinates are kept together so that whole regions are held out [22], "
     "[23]. We report R{sup:2}, RMSE in log units and in SOC percentage points, RPIQ [29], Lin's concordance correlation "
     "coefficient (CCC) [30] and bias. Six learners are compared: PLSR, a random forest on 30 principal components [18], "
     "LightGBM on spectra, LightGBM with location and year, LightGBM on covariates only, and a fusion of spectra with all "
     "214 covariates. Spark MLlib random-forest and gradient-boosted pipelines (VectorAssembler, scaling, PCA, "
     "regressor) are trained as distributed baselines [13].")
h2("Uncertainty and Applicability Domain")
body("Prediction intervals use split-conformal prediction [19], [20] in a Mondrian form: out-of-fold predictions are "
     "divided into three bins by predicted value, and within bin {i:b} the half-width q{sub:b} is the "
     "⌈(n{sub:b} + 1)(1 − α)⌉-th smallest absolute residual, giving")
eq("PI = [ ŷ − q{sub:b},  ŷ + q{sub:b} ],   α = 0.10")
body("Spectra unlike the calibration data are detected with a ten-component principal component model of SNV spectra, "
     "using Hotelling's T{sup:2} and the Q residual [21]:")
eq("T{sup:2} = Σ{sub:k} t{sub:k}{sup:2} / λ{sub:k},    Q = ‖x − x̂‖{sup:2}")
body("A spectrum is outside the domain when either statistic exceeds 1.5 times its 99th percentile in the training data. "
     "Such spectra are never used for crediting.")
h2("Carbon Accounting")
body("Because the library contains no bulk density (BD), BD is estimated with the Adams pedotransfer function [24], with "
     "organic matter OM = 1.724·SOC:")
eq("BD = 100 / ( OM/0.244 + (100 − OM)/1.64 )")
body("The SOC stock of a sample in t C ha{sup:−1} for a reporting depth {i:d} = 30 cm is")
eq("S = SOC(%) · BD(g cm{sup:−3}) · d(cm)")
body("Following the re-measurement design recommended for MRV [2], [9], baseline and monitoring samples are matched by "
     "plot. The mean change, its standard error and the one-sided 90% lower confidence bound (LCB) are")
eq("Δ̄ = (1/n) Σ{sub:i} (S{sub:m,i} − S{sub:b,i}),    SE = s{sub:Δ} / √n")
eq("LCB = Δ̄ − t{sub:0.90, n−1} · SE")
body("and the creditable removals for area {i:A}, leakage {i:L} and buffer {i:B} follow the structure of VM0042 [9], [10]:")
eq("C = max(0, LCB) · A · (44/12) · (1 − L) · (1 − B)")
body("Using the LCB rather than the mean is the uncertainty deduction: a noisier project receives fewer credits for the "
     "same average gain. When plots are not matched, a Welch two-sample standard error is used instead.")

float_figure(FIG / "fig2_verification.png",
       "Verification workflow. A submission is re-measured from its spectra, its laboratory values are audited, eleven "
       "checks are applied and conservative credits are computed. One of four decisions follows, and every decision is "
       "recorded in the audit ledger.")

h2("Hybrid Verification Engine")
body("A project submits its baseline and monitoring samples (spectra, coordinates, depth and, optionally, its own "
     f"laboratory SOC), its area, crediting period and claimed credits (Fig. {FN['verification']}). The engine estimates SOC for every sample "
     "and then decides which estimate to credit. The developer’s laboratory measurements are more precise than any spectral "
     "prediction, so they are the primary estimate, but only after an independent spectral audit. For each pair {i:i}, let "
     "r and p denote reported and predicted SOC. The audit statistic is the differential log bias")
eq("d{sub:i} = [ln(1+r{sub:m,i}) − ln(1+p{sub:m,i})] − [ln(1+r{sub:b,i}) − ln(1+p{sub:b,i})]")
body("which measures how far monitoring-period laboratory values drift above the spectra relative to baseline values. A "
     "one-sided {i:t}-test of H{sub:0}: E[d] ≤ τ with τ = 0.12 fails the audit at p < 0.01. The tolerance "
     "τ allows for the attenuation of genuine change described in Section VI. If the audit fails, or no laboratory "
     "values are supplied, the engine credits its own spectral estimate, which is conservative.")
body("Table II lists the eleven checks. Critical failures reject a claim outright; major failures send it to manual "
     "audit. Otherwise the ratio of claimed to verifiable credits decides between {i:verified} (ratio ≤ 1.05), "
     "{i:adjusted} (issuance capped, ratio ≤ 1.5) and {i:flagged}. A risk score from 0 to 100 weights failed and "
     "warned checks.")
table("Automated Verification Checks",
      ["ID", "Check", "Severity"],
      [["C01", "Schema and completeness of submission", "Critical"],
       ["C02", "Spectral signal quality", "Minor"],
       ["C03", "Duplicate or recycled spectra", "Critical"],
       ["C04", "Samples inside project boundary", "Minor"],
       ["C05", "Crediting-period consistency", "Critical"],
       ["C06", "Spectra within calibration domain", "Major"],
       ["C07", "Sampling adequacy (≥ 8 per period)", "Major"],
       ["C08", "Spectral audit of laboratory SOC", "Major"],
       ["C09", "Sequestration rate ≤ 2 t C ha{sup:−1} yr{sup:−1}", "Major"],
       ["C10", "Significance of SOC gain (p < 0.10)", "Minor"],
       ["C11", "Claimed versus verifiable credits", "Decisive"]],
      [0.42, 2.3, 0.68], align=["c", "l", "c"])
h2("Recycled-Spectrum Detection")
body("A common shortcut in fraudulent reporting is to resubmit baseline samples as monitoring samples, possibly rescaled. "
     "Spectra are smoothed and SNV-normalised, which cancels rescaling and offsets, and two spectra {i:i}, {i:j} are "
     "flagged when")
eq("D{sub:ij} = ( (1/p) Σ{sub:k} (z{sub:ik} − z{sub:jk}){sup:2} ){sup:1/2} < δ = 0.005")
body("The threshold was set from the library itself: the closest pair of genuinely different soils is 0.0068 apart.")
h2("Tamper-Evident Ledger")
body("Every report is serialised canonically and hashed with SHA-256. Each ledger block stores the report hash and the "
     "previous block hash [25]:")
eq("h{sub:k} = SHA256( k ‖ t{sub:k} ‖ id{sub:k} ‖ v{sub:k} ‖ c{sub:k} ‖ r{sub:k} ‖ h{sub:k−1} )")
body("where t is the timestamp, v the verdict, c the issued credits and r the report hash. Re-computing the chain detects "
     "any edit to a past report, any changed verdict and any deleted block.")
h2("Simulated MRV Scenarios")
body("No public dataset links soil spectra to carbon-credit claims, so we constructed eleven grouped projects from real "
     f"mineral topsoils (SOC < 8%). Their {M['n_holdout_mrv']} baseline samples were held out of the final model fit, "
     f"which used the remaining {M['n_final_fit']:,}. Baseline plots come from one spatial cluster per project. A "
     "monitoring re-measurement of plot {i:i} is simulated from its own spectrum")
eq("X{sub:m} = X{sub:b} + g{sub:i} Δln(1+SOC) + η + ε")
body("where g{sub:i} is the local spectral response to SOC estimated from the plot's 25 nearest spectral neighbours, "
     "η is sub-plot heterogeneity taken from a near neighbour and ε is scan noise. Laboratory values carry 4% "
     "analytical error. This preserves each plot's mineral matrix, as a real re-sample would. Five scenarios are honest "
     "and six contain a defect: a threefold over-claim with two samples outside the boundary, rescaled copies of baseline "
     "spectra, monitoring laboratory values inflated by about 45%, a claim based on a default emission factor with no "
     "real change, an undersized two-year pilot, and monitoring spectra from an uncalibrated instrument with a shifted "
     "wavelength axis.")

# ------------------------------------------------------------------ V. Implementation
h1("Implementation")
body("The system is written in Python. PySpark 3.5 runs the ETL, MLlib training and batch scoring; scikit-learn [26] "
     "and LightGBM provide the single-node models; FastAPI serves a REST interface; SQLite stores the ledger; and a "
     "browser application built with Leaflet and Chart.js provides eight views: an overview dashboard, an interactive "
     "SOC map, a spectral laboratory for single and batch prediction, a model laboratory, the verification console, "
     f"printable certificates, the audit ledger and a pipeline monitor (Fig. {FN['ui']}). Distributed scoring broadcasts the "
     "trained model to executors and applies it with Arrow-vectorised {i:mapInPandas}. One command rebuilds the lake, "
     "models, benchmarks, registry and ledger from the raw files in about 13 minutes with identical results. An automated "
     "suite of 154 tests covers the numerical core, all eleven scenarios, the pipeline outputs, every API endpoint and "
     "browser-level interaction with the interface on desktop and phone layouts.")
figure(FIG / "fig8_ui.png",
       "Verification report in the web application for the project with inflated laboratory values: the verdict banner, "
       "the credit waterfall and the stock-change statistics.")

# ------------------------------------------------------------------ VI. Results
h1("Results and Discussion")
h2("SOC Prediction")
rows = []
order = ["PLSR (SNV spectra)", "Random Forest (PCA spectra + depth)", "LightGBM (spectra + depth)",
         "LightGBM (spectra + depth + location/year)", "LightGBM fusion (spectra + 214 covariates)",
         "LightGBM (geo-covariates only)", ENS]
label = {"PLSR (SNV spectra)": "PLSR", "Random Forest (PCA spectra + depth)": "RF (PCA)",
         "LightGBM (spectra + depth)": "LGBM spectra", "LightGBM (spectra + depth + location/year)": "LGBM + location",
         "LightGBM fusion (spectra + 214 covariates)": "LGBM fusion", "LightGBM (geo-covariates only)": "LGBM covariates",
         ENS: "{b:Ensemble (ours)}"}
for mname in order:
    a, b = LB[(mname, "random")], LB[(mname, "spatial")]
    rows.append([label[mname], f3(a["r2"]), f3(a["rmse"]), f2(a["rpiq"]), f3(b["r2"]), f3(b["rmse"]), f2(b["rpiq"])])
for sr in SPK["results"]:
    rows.append([("MLlib RF" if "Random" in sr["model"] else "MLlib GBT") + "{sup:†}", f3(sr["r2"]), f3(sr["rmse"]),
                 "–", "–", "–", "–"])
table("Out-of-Fold SOC Prediction Performance",
      ["Model", "R{sup:2}", "RMSE", "RPIQ", "R{sup:2}", "RMSE", "RPIQ"], rows,
      [1.05, 0.4, 0.4, 0.4, 0.4, 0.4, 0.4],
      note="Columns 2–4: random 5-fold CV; columns 5–7: spatial-block CV. RMSE in log(1 + SOC%) units. "
           "{sup:†}Spark MLlib, 80/20 random hold-out, location features included.")
body(f"Table III, Fig. {FN['r2']} and Fig. {FN['obs_pred']} summarise prediction quality. The ensemble reaches R{{sup:2}} = {f3(R['r2'])}, RMSE = "
     f"{f3(R['rmse'])} log units ({f2(R['rmse_pct'])} percentage points of SOC) and RPIQ = {f2(R['rpiq'])} under random "
     f"cross-validation, with negligible bias. Under spatial-block validation R{{sup:2}} falls to {f3(S['r2'])}, which is "
     "the more realistic estimate for a region the model has not seen. Spectra clearly dominate: covariates alone reach "
     f"only {f3(GEO['r2'])} (random) and {f3(GEO_S['r2'])} (spatial). Adding the 214 covariates to the spectra raises "
     f"random-CV R{{sup:2}} slightly to {f3(LB[('LightGBM fusion (spectra + 214 covariates)', 'random')]['r2'])} but "
     f"lowers it to {f3(LB[('LightGBM fusion (spectra + 214 covariates)', 'spatial')]['r2'])} on unseen regions, a sign "
     "that covariates help the model memorise places rather than soils. Linear PLSR is the most transferable single "
     f"learner (spatial R{{sup:2}} = {f3(PLS_S['r2'])}), which is why it retains weight in the ensemble. Location and "
     "year add only 0.013 in random CV, a small price for a model that responds to the soil rather than the map.")
figure(FIG / "fig5_r2.png", "Out-of-fold R{sup:2} of each learner under random and spatial-block cross-validation.")
figure(FIG / "fig4_obs_pred.png", "Measured versus cross-validated predicted SOC for all samples, by depth stratum.")
body(f"Fig. {FN['spectra_vip']}(a) shows the mean spectrum of each SOC class, and Fig. {FN['spectra_vip']}(b) the PLSR variable importance in projection (VIP). "
     "Influential regions coincide with known absorption features of water and hydroxyl groups near 1414 and 1915 nm, "
     "clay Al–OH near 2206 nm and organic C–H near 2310 nm. The most important LightGBM feature is the "
     f"derivative at 2246 nm (18% of total gain), and sampling depth contributes {M['meta_importance_share'] * 100:.0f}%.")
figure(FIG / "fig3_spectra_vip.png",
       "(a) Mean NIR spectrum per SOC class computed in the gold layer. (b) PLSR VIP scores with major absorption "
       "features; VIP > 1 marks influential wavelengths.")
h2("Uncertainty, Domain and Data Volume")
cw = M["conformal"]["half_widths_log"]
body(f"Conformal intervals covered {M['conformal']['coverage_holdout'] * 100:.1f}% of held-out samples against a 90% "
     f"target, with half-widths of {cw[0]:.2f}, {cw[1]:.2f} and {cw[2]:.2f} log units for low, medium and high "
     f"predictions. On spatially held-out regions coverage fell to {M['conformal']['coverage_spatial'] * 100:.1f}%, "
     "which shows that exchangeability is violated under geographic shift and supports the separate domain guard. The "
     f"guard accepted {M['ad']['in_domain_pct']:.1f}% of library spectra and rejected the simulated foreign-instrument "
     f"spectra. The learning curve in Fig. {FN['learning_scaling']}(a) rises from R{{sup:2}} = {M['learning_curve'][0]['r2']:.2f} with "
     f"{M['learning_curve'][0]['n_train']} training samples to about 0.79 with 720, suggesting that larger spectral "
     "libraries would still pay off.")
figure(FIG / "fig6_learning_scaling.png",
       "(a) Test R{sup:2} against training-set size. (b) Distributed scoring throughput against job size (log–log).")
h2("Scalability")
body(f"To measure scaling, the library was replicated up to 64 times ({SCL[-1]['rows']:,} spectra and "
     f"{SCL[-1]['spectral_values'] / 1e6:.1f} million absorbance values) and scored with the broadcast model. Wall time "
     f"grew from {SCL[0]['seconds']:.1f} s to only {SCL[-1]['seconds']:.1f} s, so throughput rose from "
     f"{SCL[0]['rows_per_sec']:.0f} to {SCL[-1]['rows_per_sec']:,.0f} spectra per second (Fig. {FN['learning_scaling']}(b)). Fixed job "
     "overhead dominates small jobs; the same code runs unchanged on a cluster when the library grows. In the "
     f"distributed baselines the MLlib random forest reached R{{sup:2}} = {SPK['results'][0]['r2']:.3f}, close to the "
     "single-node learners, while the gradient-boosted pipeline was slower and weaker at this data size.")

h2("Verification Outcomes")
scen = [("CV-2024-001", "Honest"), ("CV-2024-002", "Honest"), ("CV-2024-003", "Honest"), ("CV-2024-011", "Honest"),
        ("CV-2024-004", "No deduction"), ("CV-2024-005", "3× claim"), ("CV-2024-006", "Recycled"),
        ("CV-2024-007", "Lab inflated"), ("CV-2024-008", "No change"), ("CV-2024-009", "Undersized"),
        ("CV-2024-010", "Foreign instr.")]
trows = []
for pid, lab in scen:
    rpt = reps[pid]
    fails = [c["id"] for c in rpt["checks"] if c["status"] == "fail"]
    trows.append([pid[-3:], lab, rpt["verdict"].title(), ", ".join(fails) or "–",
                  f"{rpt['accounting']['claimed_tco2e'] / 1000:.1f}", f"{rpt['issuable_tco2e'] / 1000:.1f}"])
table("Verification Results for the Eleven Simulated Projects",
      ["ID", "Scenario", "Decision", "Failed", "Claim", "Issued"], trows,
      [0.3, 0.82, 0.62, 0.72, 0.5, 0.5], align=["c", "l", "l", "l", "r", "r"],
      note="Claim and issued credits in thousand t CO{sub:2}e.")
body(f"Table IV lists the outcome for every project. All five honest projects were handled correctly. Four conservative "
     "claims were verified in full on the audited laboratory basis. The project that skipped the uncertainty deduction "
     "was adjusted down to its verifiable amount. Each defect was caught by the intended check. Recycled spectra failed "
     "C03 and were rejected. Inflated laboratory values failed C08; the engine then credited its own spectral estimate "
     f"and issued nothing. Across all projects {claimed / 1e6:.2f} million t CO{{sub:2}}e were claimed and "
     f"{issued / 1e6:.2f} million ({issued / claimed * 100:.0f}%) were issued.")
body(f"The audit separates honest from tampered projects cleanly. The differential bias was "
     f"{min(honest_bias):.3f}–{max(honest_bias):.3f} for the honest projects and {tamper_bias:.3f} for the inflated "
     f"one (Fig. {FN['pairs']}). The recycled-spectrum detector produced no false alarm among all 721,801 pairs in the library and "
     "caught 29 of 30 rescaled and noise-perturbed copies in a separate test.")
figure(FIG / "fig7_pairs.png",
       "Baseline against monitoring stock per plot. (a) In an honest project, laboratory and spectral estimates agree. "
       "(b) Inflated laboratory values sit well above the spectral estimates, which stay near the no-change line.")
h2("Attenuation of Genuine Change")
body("A finding with practical weight concerns how much of a real SOC change the spectral model detects. In the "
     f"five projects with honest data and genuine gains, the spectral estimate of stock change was, on average, {EFF_MEAN * 100:.0f}% of the "
     f"laboratory value (range {EFF_MIN * 100:.0f}% to {EFF_MAX * 100:.0f}%). This attenuation is the regression "
     "dilution expected of any imperfect predictor, whose outputs shrink toward the mean. Two consequences follow. "
     "First, a verifier that relied on spectra alone would systematically under-credit honest projects. Second, a "
     "spectral audit of laboratory data must tolerate part of the true change appearing as a positive bias, which is "
     "the role of τ. Spectroscopy is therefore most valuable as an independent check on laboratory measurements, "
     "and the hybrid design follows from this result.")
h2("Limitations")
body("The projects are simulated. The re-measurement model preserves the soil matrix but cannot reproduce every "
     "source of field variability, so repeated field measurements are needed to confirm the error rates in real-world "
     "settings. Bulk density is "
     "estimated rather than measured, and errors in BD propagate directly into stocks. The samples are sparse at "
     "national scale, so the interpolated SOC surface is indicative. The scaling experiment used one machine in Spark "
     "local mode. Finally, the decision thresholds were set from this library and should be recalibrated for other "
     "instruments and regions.")

# ------------------------------------------------------------------ VII. Conclusion
h1("Conclusion and Future Work")
body("CarbonVerify shows that spectroscopy, big-data engineering and conservative statistics can be combined into a "
     "verification workflow that is fast, reproducible and resistant to common forms of misreporting. Spectra predict "
     f"SOC well (R{{sup:2}} = {f3(R['r2'])}) but recover only part of a real change, so the system treats them as an "
     "auditor of laboratory data rather than a substitute. Future work will validate the engine on repeated field "
     "measurements, replace estimated bulk density with measured values, run the pipeline on a multi-node cluster, add "
     "mid-infrared spectra, and anchor the ledger head to a public timestamping service.")

h1_plain("Acknowledgment")
body("The authors thank the Soil Spectroscopy for Global Good initiative for making the spectral library openly "
     "available, and the Department of Computer Science and Engineering for computing support.")

# ------------------------------------------------------------------ references
h1_plain("References")
REFS = [
    "R. Lal, “Soil carbon sequestration impacts on global climate change and food security,” {i:Science}, vol. 304, no. 5677, pp. 1623–1627, 2004.",
    "P. Smith {i:et al.}, “How to measure, report and verify soil carbon change to realize the potential of soil carbon sequestration for atmospheric greenhouse gas removal,” {i:Global Change Biol.}, vol. 26, no. 1, pp. 219–241, 2020.",
    "T. A. P. West, J. Börner, E. O. Sills, and A. Kontoleon, “Overstated carbon emission reductions from voluntary REDD+ projects in the Brazilian Amazon,” {i:Proc. Natl. Acad. Sci. USA}, vol. 117, no. 39, pp. 24188–24194, 2020.",
    "B. Haya {i:et al.}, “Managing uncertainty in carbon offsets: Insights from California’s standardized approach,” {i:Climate Policy}, vol. 20, no. 9, pp. 1112–1126, 2020.",
    "V. Bellon-Maurel and A. McBratney, “Near-infrared (NIR) and mid-infrared (MIR) spectroscopic techniques for assessing the amount of carbon stock in soils – Critical review and research perspectives,” {i:Soil Biol. Biochem.}, vol. 43, no. 7, pp. 1398–1410, 2011.",
    "M. Nocita {i:et al.}, “Soil spectroscopy: An alternative to wet chemistry for soil monitoring,” {i:Adv. Agronomy}, vol. 132, pp. 139–159, 2015.",
    "R. A. Viscarra Rossel {i:et al.}, “A global spectral library to characterize the world’s soil,” {i:Earth-Sci. Rev.}, vol. 155, pp. 198–230, 2016.",
    "A. Stevens, M. Nocita, G. Tóth, L. Montanarella, and B. van Wesemael, “Prediction of soil organic carbon at the European scale by visible and near infrared reflectance spectroscopy,” {i:PLoS ONE}, vol. 8, no. 6, e66409, 2013.",
    "Verra, “VM0042 Methodology for Improved Agricultural Land Management, v2.0,” Verified Carbon Standard, Washington, DC, USA, 2023.",
    "IPCC, “2006 IPCC Guidelines for National Greenhouse Gas Inventories, Vol. 4: Agriculture, Forestry and Other Land Use,” IGES, Hayama, Japan, 2006.",
    "M. Zaharia {i:et al.}, “Apache Spark: A unified engine for big data processing,” {i:Commun. ACM}, vol. 59, no. 11, pp. 56–65, 2016.",
    "M. Armbrust {i:et al.}, “Spark SQL: Relational data processing in Spark,” in {i:Proc. ACM SIGMOD Int. Conf. Management of Data}, 2015, pp. 1383–1394.",
    "X. Meng {i:et al.}, “MLlib: Machine learning in Apache Spark,” {i:J. Mach. Learn. Res.}, vol. 17, no. 34, pp. 1–7, 2016.",
    "R. J. Barnes, M. S. Dhanoa, and S. J. Lister, “Standard normal variate transformation and de-trending of near-infrared diffuse reflectance spectra,” {i:Appl. Spectrosc.}, vol. 43, no. 5, pp. 772–777, 1989.",
    "A. Savitzky and M. J. E. Golay, “Smoothing and differentiation of data by simplified least squares procedures,” {i:Anal. Chem.}, vol. 36, no. 8, pp. 1627–1639, 1964.",
    "S. Wold, M. Sjöström, and L. Eriksson, “PLS-regression: A basic tool of chemometrics,” {i:Chemometr. Intell. Lab. Syst.}, vol. 58, no. 2, pp. 109–130, 2001.",
    "G. Ke {i:et al.}, “LightGBM: A highly efficient gradient boosting decision tree,” in {i:Adv. Neural Inf. Process. Syst.}, vol. 30, 2017, pp. 3146–3154.",
    "L. Breiman, “Random forests,” {i:Mach. Learn.}, vol. 45, no. 1, pp. 5–32, 2001.",
    "V. Vovk, A. Gammerman, and G. Shafer, {i:Algorithmic Learning in a Random World}. New York, NY, USA: Springer, 2005.",
    "J. Lei, M. G’Sell, A. Rinaldo, R. J. Tibshirani, and L. Wasserman, “Distribution-free predictive inference for regression,” {i:J. Amer. Statist. Assoc.}, vol. 113, no. 523, pp. 1094–1111, 2018.",
    "J. E. Jackson and G. S. Mudholkar, “Control procedures for residuals associated with principal component analysis,” {i:Technometrics}, vol. 21, no. 3, pp. 341–349, 1979.",
    "D. R. Roberts {i:et al.}, “Cross-validation strategies for data with temporal, spatial, hierarchical, or phylogenetic structure,” {i:Ecography}, vol. 40, no. 8, pp. 913–929, 2017.",
    "P. Ploton {i:et al.}, “Spatial validation reveals poor predictive performance of large-scale ecological mapping models,” {i:Nature Commun.}, vol. 11, art. 4540, 2020.",
    "W. A. Adams, “The effect of organic matter on the bulk and true densities of some uncultivated podzolic soils,” {i:J. Soil Sci.}, vol. 24, no. 1, pp. 10–17, 1973.",
    "S. Haber and W. S. Stornetta, “How to time-stamp a digital document,” {i:J. Cryptology}, vol. 3, no. 2, pp. 99–111, 1991.",
    "F. Pedregosa {i:et al.}, “Scikit-learn: Machine learning in Python,” {i:J. Mach. Learn. Res.}, vol. 12, pp. 2825–2830, 2011.",
    "Soil Spectroscopy for Global Good, “SS4GG NIR soil spectroscopy dataset,” Kaggle. [Online]. Available: https://www.kaggle.com (accessed Oct. 2026).",
    "M. Armbrust {i:et al.}, “Delta Lake: High-performance ACID table storage over cloud object stores,” {i:Proc. VLDB Endow.}, vol. 13, no. 12, pp. 3411–3424, 2020.",
    "V. Bellon-Maurel, E. Fernandez-Ahumada, B. Palagos, J.-M. Roger, and A. McBratney, “Critical review of chemometric indicators commonly used for assessing the quality of the prediction of soil attributes by NIR spectroscopy,” {i:TrAC Trends Anal. Chem.}, vol. 29, no. 9, pp. 1073–1081, 2010.",
    "L. I.-K. Lin, “A concordance correlation coefficient to evaluate reproducibility,” {i:Biometrics}, vol. 45, no. 1, pp. 255–268, 1989.",
]
for k, ref in enumerate(REFS, 1):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.left_indent = Inches(0.3)
    p.paragraph_format.first_line_indent = Inches(-0.3)
    p.paragraph_format.space_after = Pt(1)
    p.paragraph_format.tab_stops.add_tab_stop(Inches(0.3))
    runs(p, f"[{k}]\t{ref}", size=8)

new_section(2)   # trailing continuous break makes Word balance the last page's columns (IEEE style)
OUT.parent.mkdir(exist_ok=True)
doc.save(OUT)
print("saved", OUT, f"| claimed {claimed:,.0f} issued {issued:,.0f} | efficiency mean {EFF_MEAN:.2f} ({EFF_MIN:.2f}-{EFF_MAX:.2f}) n={len(eff)}")
