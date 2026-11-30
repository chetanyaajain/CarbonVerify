"""Carbon accounting: SOC concentration -> stock -> CO2e -> creditable tonnes.

Equations follow IPCC 2006 Vol.4 Ch.2 and the structure of Verra VM0042 (Improved
Agricultural Land Management) for measure-and-remeasure soil carbon projects.
"""
import numpy as np

from .config import C_TO_CO2, REPORTING_DEPTH_CM, VAN_BEMMELEN


def bulk_density(soc_pct):
    """Adams (1973) pedotransfer function: BD (g/cm3) from organic matter content.

    BD = 100 / (OM/0.244 + (100-OM)/BD_mineral), BD_mineral = 1.64 g/cm3.
    Used because the SS4GG library has no measured bulk density.
    """
    om = np.clip(np.asarray(soc_pct, dtype=float) * VAN_BEMMELEN, 0, 99)
    return 100.0 / (om / 0.244 + (100.0 - om) / 1.64)


def soc_stock(soc_pct, depth_cm=REPORTING_DEPTH_CM, bd=None, coarse_frac=0.0):
    """SOC stock in t C / ha = SOC(%) x BD(g/cm3) x depth(cm) x (1 - coarse fragments)."""
    soc_pct = np.asarray(soc_pct, dtype=float)
    bd = bulk_density(soc_pct) if bd is None else np.asarray(bd, dtype=float)
    return soc_pct * bd * depth_cm * (1.0 - coarse_frac)


def to_co2e(t_c):
    return np.asarray(t_c, dtype=float) * C_TO_CO2


def net_credits(delta_lcb_tc_ha, area_ha, buffer_pct, leakage_pct):
    """Creditable removals (t CO2e) from the conservative stock change."""
    gross = max(0.0, float(delta_lcb_tc_ha)) * area_ha * C_TO_CO2
    after_leak = gross * (1 - leakage_pct / 100)
    buffer = after_leak * buffer_pct / 100
    return {
        "gross_tco2e": gross,
        "leakage_tco2e": gross - after_leak,
        "buffer_tco2e": buffer,
        "net_tco2e": after_leak - buffer,
    }
