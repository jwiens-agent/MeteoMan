"""EPW ground temperatures (PLAN D16): Kusuda-Achenbach from monthly mean dry bulb.

The undisturbed ground temperature at depth ``z`` (m) and day ``t`` (days since 1 Jan 00:00) is

    T(z, t) = Tm - As * exp(-z * sqrt(pi / (365 * alpha)))
                  * cos(2 pi / 365 * (t - t0 - (z / 2) * sqrt(365 / (pi * alpha))))

with ``alpha`` the soil diffusivity in m2/day, ``Tm`` the annual mean surface temperature, ``As``
its annual amplitude and ``t0`` the day of its minimum.

Source: T. Kusuda and P. R. Achenbach, "Earth temperature and thermal diffusivity at selected
stations in the United States", ASHRAE Transactions 71(1), 1965, pp. 61-75. This is the same
correlation as EnergyPlus ``Site:GroundTemperature:Undisturbed:KusudaAchenbach`` and the
"Ground Temperatures" heuristic of the EnergyPlus Weather Converter (Auxiliary Programs,
"EPW CSV Format (In/Out)" and the EPW data dictionary: three depths 0.5, 2 and 4 m, undisturbed
soil, soil property fields left blank).

Soil diffusivity: the Weather Converter documents a standard soil diffusivity and prints it as
``2.3225760E-03``. That figure is exactly 0.025 ft2 expressed in m2 (0.025 * 0.09290304); the
documentation has the time unit wrong (it is per hour, not per day). 0.025 ft2/h is the average
soil diffusivity reported by Kusuda and Achenbach (ASHRAE Trans. 71(1), 1965; see also Kusuda,
"Early history and future prospects of building system simulation", IBPSA Building Simulation
1999, and ORNL 1982 B2 paper 005, which gives "0.025 ft2/hr (0.056 m2/day)"). So
``SOIL_DIFFUSIVITY_M2_DAY`` is 0.025 * 0.09290304 * 24 = 0.0557418 m2/day. Matching the converter's
printed header values exactly is not a goal.
The conductivity, density and specific heat columns stay blank (``None``), as the converter
writes them.

Surface parameters are fitted to the 12 monthly means by exact linear least squares: the mean of
``Tm + a cos(w t) + b sin(w t)`` over each month is evaluated in closed form, so a pure annual
sinusoid is recovered exactly (no month-averaging attenuation). Monthly values are Kusuda
evaluated at mid-month.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from meteoman.core import variables as v
from meteoman.core.model import HourlyData
from meteoman.epw.model import GroundTemperatureLayer
from meteoman.timegrid import to_lst

__all__ = [
    "DEPTHS_M",
    "SOIL_DIFFUSIVITY_M2_DAY",
    "fit_surface",
    "ground_temperature_layers",
    "kusuda",
    "monthly_mean_dry_bulb",
]

DEPTHS_M: tuple[float, ...] = (0.5, 2.0, 4.0)
SOIL_DIFFUSIVITY_M2_DAY = 0.025 * 0.09290304 * 24  # 0.025 ft2/h in m2/day
_MONTH_DAYS = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31], dtype=float)
_EDGES = np.concatenate([[0.0], np.cumsum(_MONTH_DAYS)])  # day numbers of month boundaries
_MID = (_EDGES[:-1] + _EDGES[1:]) / 2.0
_W = 2.0 * np.pi / 365.0


def kusuda(depth_m, day, tm: float, amplitude: float, t0_day: float, alpha: float):
    """Kusuda-Achenbach temperature (see module docstring); ``day`` in days since 1 Jan."""
    z = np.asarray(depth_m, dtype=float)
    t = np.asarray(day, dtype=float)
    damp = np.exp(-z * np.sqrt(np.pi / (365.0 * alpha)))
    lag = z / 2.0 * np.sqrt(365.0 / (np.pi * alpha))
    return tm - amplitude * damp * np.cos(_W * (t - t0_day - lag))


def fit_surface(monthly_c: Sequence[float]) -> tuple[float, float, float]:
    """Fit ``(Tm, As, t0)`` to 12 monthly means (January first, non-leap month lengths)."""
    y = np.asarray(monthly_c, dtype=float)
    if y.shape != (12,) or not np.all(np.isfinite(y)):
        raise ValueError("need 12 finite monthly mean temperatures")
    a, b = _EDGES[:-1], _EDGES[1:]
    span = b - a
    cos_mean = (np.sin(_W * b) - np.sin(_W * a)) / (_W * span)
    sin_mean = (np.cos(_W * a) - np.cos(_W * b)) / (_W * span)
    design = np.column_stack([np.ones(12), cos_mean, sin_mean])
    tm, ca, sb = np.linalg.lstsq(design, y, rcond=None)[0]
    # Tm + ca cos(wt) + sb sin(wt) = Tm - As cos(w (t - t0))
    amplitude = float(np.hypot(ca, sb))
    t0 = float((np.arctan2(-sb, -ca) / _W) % 365.0)
    return float(tm), amplitude, t0


def ground_temperature_layers(
    monthly_mean_db_c: Sequence[float],
    depths_m: Sequence[float] = DEPTHS_M,
    diffusivity_m2_day: float = SOIL_DIFFUSIVITY_M2_DAY,
) -> list[GroundTemperatureLayer]:
    """One ``GroundTemperatureLayer`` per depth from 12 monthly mean dry-bulb values (D16)."""
    tm, amp, t0 = fit_surface(monthly_mean_db_c)
    return [
        GroundTemperatureLayer(
            depth_m=float(z),
            conductivity=None,
            density=None,
            specific_heat=None,
            monthly_c=tuple(
                round(float(x), 2) for x in kusuda(z, _MID, tm, amp, t0, diffusivity_m2_day)
            ),
        )
        for z in depths_m
    ]


def monthly_mean_dry_bulb(data: HourlyData, tz_offset_h: float) -> list[float]:
    """Mean dry bulb per calendar month (local standard time), January first.

    Pools all years present; raises ``ValueError`` when a month has no value.
    """
    s = data.values[v.DRY_BULB]
    local = to_lst(s.index, tz_offset_h) - pd.Timedelta(hours=1)
    means = s.groupby(local.month).mean().reindex(range(1, 13))
    if means.isna().any():
        raise ValueError("every calendar month needs at least one dry-bulb value")
    return [float(x) for x in means]
