"""Sky cover conversion and horizontal infrared radiation (PLAN D13, P6).

Horizontal IR follows the EnergyPlus Engineering Reference, "Infrared Radiation
from the Sky" (Clark and Allen, 1978), the formula EnergyPlus uses when an EPW
horizontal-IR field is missing::

    IR = eps_sky * sigma * T_db**4
    eps_sky = (0.787 + 0.764 * ln(T_dp / 273)) * (1 + 0.0224 N - 0.0035 N**2 + 0.00028 N**3)

with temperatures in kelvin (273.15 + deg C) and ``N`` the opaque sky cover in tenths.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

__all__ = ["SIGMA", "horizontal_ir", "oktas_to_tenths", "sky_emissivity"]

#: Stefan-Boltzmann constant as used by EnergyPlus, W/(m2 K4).
SIGMA = 5.6697e-8
_KELVIN = 273.15


def oktas_to_tenths(oktas):
    """Sky cover in oktas (0-8; 9 = sky obscured) to tenths (0-10).

    ``tenths = oktas * 10 / 8``; 9 (obscured) is 10 tenths; anything else is NaN.
    Scalars give a float, Series a Series, anything else an ndarray.
    """
    arr = np.asarray(oktas, dtype=float)
    valid = ((arr >= 0) & (arr <= 8)) | (arr == 9)
    out = np.where(arr == 9, 10.0, arr * 10.0 / 8.0)
    out = np.where(valid, out, np.nan)
    if isinstance(oktas, pd.Series):
        return pd.Series(out, index=oktas.index, name=oktas.name)
    return float(out) if out.ndim == 0 else out


def sky_emissivity(dew_point_c, opaque_tenths):
    """Clark-Allen effective sky emissivity (dimensionless)."""
    t_dp = np.asarray(dew_point_c, dtype=float) + _KELVIN
    n = np.clip(np.asarray(opaque_tenths, dtype=float), 0.0, 10.0)
    clear = 0.787 + 0.764 * np.log(t_dp / 273.0)
    cloud = 1.0 + 0.0224 * n - 0.0035 * n**2 + 0.00028 * n**3
    return clear * cloud


def horizontal_ir(dry_bulb_c, dew_point_c, opaque_tenths):
    """Horizontal infrared radiation from the sky, W/m2 (= Wh/m2 per hour).

    Inputs broadcast like numpy; a Series ``dry_bulb_c`` gives a Series on its
    index. NaN in any input gives NaN.
    """
    t_db = np.asarray(dry_bulb_c, dtype=float) + _KELVIN
    ir = sky_emissivity(dew_point_c, opaque_tenths) * SIGMA * t_db**4
    if isinstance(dry_bulb_c, pd.Series):
        return pd.Series(ir, index=dry_bulb_c.index, name="horiz_ir_wh_m2")
    return float(ir) if np.ndim(ir) == 0 else ir
