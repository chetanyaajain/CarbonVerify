"""Central paths and constants for the CarbonVerify platform."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "raw"
LAKE = DATA / "lake"
BRONZE = LAKE / "bronze"
SILVER = LAKE / "silver"
GOLD = LAKE / "gold"
REGISTRY = DATA / "registry"
MODELS = ROOT / "models"
REPORTS = ROOT / "reports"
LEDGER_DB = DATA / "ledger.db"

RAW_SPECTRA = RAW / "train.csv"
RAW_GEO = RAW / "train_geocovariates.csv"

# NIR absorbance bands in the SS4GG dataset: 1350-2550 nm every 2 nm (601 bands)
WL_START, WL_END, WL_STEP = 1350, 2550, 2
TARGET = "soc_perc_log1p"

# Friendly names for the geo columns we use directly
GEO_RENAME = {
    "longitude.point_wgs84_dd": "lon",
    "latitude.point_wgs84_dd": "lat",
    "observation.year": "year",
    "layer.upper.depth_usda_cm": "depth_upper",
    "layer.lower.depth_usda_cm": "depth_lower",
}

# Carbon accounting constants
C_TO_CO2 = 44.0 / 12.0          # molecular weight ratio CO2 : C
VAN_BEMMELEN = 1.724            # SOC -> soil organic matter
REPORTING_DEPTH_CM = 30         # IPCC Tier-1 / VM0042 default reporting depth
DEFAULT_BUFFER_PCT = 20.0       # non-permanence risk buffer pool
DEFAULT_LEAKAGE_PCT = 5.0       # activity-shifting leakage deduction
CONFIDENCE = 0.90               # one-sided confidence for conservative credits
PI_COVERAGE = 0.90              # prediction interval coverage
MAX_PLAUSIBLE_RATE = 2.0        # t C / ha / yr upper bound for practice-driven gains
MIN_PERIOD_YEARS = 3
MIN_SAMPLES_PER_PERIOD = 8

for p in (BRONZE, SILVER, GOLD, REGISTRY, MODELS, REPORTS):
    p.mkdir(parents=True, exist_ok=True)
