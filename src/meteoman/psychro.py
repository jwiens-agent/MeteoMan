"""Psychrometrics per ASHRAE Handbook - Fundamentals (2021), ch. 1.

Units follow PLAN D4 (EPW units): temperatures in degrees C, pressure in Pa,
relative humidity in percent (0-100), humidity ratio ``W`` in kg water per kg
dry air, specific enthalpy in J/kg dry air. All functions accept Python
scalars or numpy arrays (broadcast together). Scalars in give ``float`` out;
NaN in any input gives NaN out. No third-party psychrometric library is used.
"""

from __future__ import annotations

import numpy as np

__all__ = [
    "dew_point_from_w",
    "enthalpy",
    "rh_from_w",
    "sat_vapor_pressure",
    "standard_pressure",
    "w_from_dew_point",
    "w_from_rh",
    "w_from_t_h",
    "w_from_wet_bulb",
    "wet_bulb_from_dew_point",
    "wet_bulb_from_rh",
    "wet_bulb_from_w",
]

_K = 273.15
_MW_RATIO = 0.621945  # ASHRAE eq. 20 constant
_BISECT_ITER = 60


def _out(arr, scalar: bool):
    return float(arr) if scalar else arr


def _prep(*args):
    """Return (float arrays broadcast together, all_scalar)."""
    scalar = all(np.ndim(a) == 0 for a in args)
    return np.broadcast_arrays(*[np.asarray(a, dtype=float) for a in args]), scalar


def sat_vapor_pressure(t_c):
    """Saturation pressure of water vapour in Pa (Hyland-Wexler, eqs. 5-6).

    Over ice for t <= 0 degC, over liquid water above.
    """
    (t,), scalar = _prep(t_c)
    tk = t + _K
    with np.errstate(all="ignore"):
        ice = (
            -5.6745359e3 / tk
            + 6.3925247
            - 9.677843e-3 * tk
            + 6.2215701e-7 * tk**2
            + 2.0747825e-9 * tk**3
            - 9.484024e-13 * tk**4
            + 4.1635019 * np.log(tk)
        )
        water = (
            -5.8002206e3 / tk
            + 1.3914993
            - 4.8640239e-2 * tk
            + 4.1764768e-5 * tk**2
            - 1.4452093e-8 * tk**3
            + 6.5459673 * np.log(tk)
        )
        res = np.exp(np.where(t <= 0.0, ice, water))
    res = np.where(np.isnan(t), np.nan, res)
    return _out(res, scalar)


def standard_pressure(elevation_m):
    """Standard atmospheric pressure in Pa at an elevation in m (eq. 3)."""
    (z,), scalar = _prep(elevation_m)
    with np.errstate(all="ignore"):
        res = 101325.0 * (1.0 - 2.25577e-5 * z) ** 5.2559
    return _out(res, scalar)


def _w_from_pw(pw, p):
    with np.errstate(all="ignore"):
        return _MW_RATIO * pw / (p - pw)


def w_from_dew_point(dew_point_c, pressure_pa):
    """Humidity ratio (kg/kg) from dew point (eq. 22 with eq. 20)."""
    (dp, p), scalar = _prep(dew_point_c, pressure_pa)
    return _out(_w_from_pw(sat_vapor_pressure(dp), p), scalar)


def w_from_rh(t_c, rh_pct, pressure_pa):
    """Humidity ratio (kg/kg) from dry bulb, RH in percent and pressure."""
    (t, rh, p), scalar = _prep(t_c, rh_pct, pressure_pa)
    pw = rh / 100.0 * sat_vapor_pressure(t)
    return _out(_w_from_pw(pw, p), scalar)


def rh_from_w(t_c, w, pressure_pa):
    """Relative humidity in percent from dry bulb, humidity ratio, pressure."""
    (t, w_, p), scalar = _prep(t_c, w, pressure_pa)
    with np.errstate(all="ignore"):
        pw = p * w_ / (_MW_RATIO + w_)
        res = 100.0 * pw / sat_vapor_pressure(t)
    return _out(res, scalar)


def w_from_wet_bulb(t_c, wet_bulb_c, pressure_pa):
    """Humidity ratio (kg/kg) from dry and wet bulb (eqs. 33 and 35).

    Uses the ice-bulb form (eq. 35) when the wet bulb is below 0 degC.
    """
    (t, wb, p), scalar = _prep(t_c, wet_bulb_c, pressure_pa)
    ws = _w_from_pw(sat_vapor_pressure(wb), p)
    with np.errstate(all="ignore"):
        w_water = ((2501.0 - 2.326 * wb) * ws - 1.006 * (t - wb)) / (2501.0 + 1.86 * t - 4.186 * wb)
        w_ice = ((2830.0 - 0.24 * wb) * ws - 1.006 * (t - wb)) / (2830.0 + 1.86 * t - 2.1 * wb)
    res = np.where(wb >= 0.0, w_water, w_ice)
    res = np.where(np.isnan(t) | np.isnan(wb) | np.isnan(p), np.nan, res)
    return _out(res, scalar)


def enthalpy(t_c, w):
    """Moist-air specific enthalpy in J/kg dry air (eq. 30)."""
    (t, w_), scalar = _prep(t_c, w)
    return _out(1006.0 * t + w_ * (2.501e6 + 1860.0 * t), scalar)


def w_from_t_h(t_c, h_j_kg):
    """Humidity ratio (kg/kg) from dry bulb and enthalpy in J/kg (eq. 30)."""
    (t, h), scalar = _prep(t_c, h_j_kg)
    return _out((h - 1006.0 * t) / (2.501e6 + 1860.0 * t), scalar)


def _bisect(f, lo, hi):
    """Vectorised bisection for an increasing ``f`` with a root in [lo, hi]."""
    lo = lo.copy()
    hi = hi.copy()
    for _ in range(_BISECT_ITER):
        mid = 0.5 * (lo + hi)
        below = f(mid) < 0.0
        lo = np.where(below, mid, lo)
        hi = np.where(below, hi, mid)
    return 0.5 * (lo + hi)


def dew_point_from_w(w, pressure_pa):
    """Dew point in degC from humidity ratio and pressure (inverse of eq. 22)."""
    (w_, p), scalar = _prep(w, pressure_pa)
    with np.errstate(all="ignore"):
        pw = p * w_ / (_MW_RATIO + w_)
        valid = np.isfinite(pw) & (pw > 0.0) & (w_ > 0.0)
        target = np.where(valid, pw, 1.0)
        res = _bisect(
            lambda x: sat_vapor_pressure(x) - target,
            np.full(target.shape, -100.0),
            np.full(target.shape, 100.0),
        )
    res = np.where(valid, res, np.nan)
    return _out(res, scalar)


def wet_bulb_from_w(t_c, w, pressure_pa):
    """Thermodynamic wet bulb in degC from dry bulb, humidity ratio, pressure.

    Bisection between the dew point and the dry bulb on eq. 33/35, which is
    monotonic in the wet bulb. Below freezing the ice-bulb form is used.
    """
    (t, w_, p), scalar = _prep(t_c, w, pressure_pa)
    dp = dew_point_from_w(w_, p)
    ok = np.isfinite(t) & np.isfinite(w_) & np.isfinite(p) & (w_ >= 0.0)
    # Dew point is undefined for W == 0 (bone-dry air); fall back to -100 degC.
    dp = np.where(np.isfinite(dp), dp, -100.0)
    lo = np.where(ok, np.minimum(dp, t), 0.0)
    hi = np.where(ok, t, 0.0)
    tt = np.where(ok, t, 0.0)
    ww = np.where(ok, w_, 0.0)
    pp = np.where(ok, p, 101325.0)

    def f(x):
        return w_from_wet_bulb(tt, x, pp) - ww

    # eq. 33 (water) and eq. 35 (ice) do not join at 0 degC, so W(wb) has a
    # small jump there. Prefer the water branch when its root lies at or
    # above 0 degC (this is also what psychrolib returns); otherwise bisect
    # on the ice branch below 0 degC.
    zero = np.zeros_like(hi)
    use_water = (hi >= 0.0) & (f(zero) <= 0.0)
    lo2 = np.where(use_water, np.maximum(lo, 0.0), lo)
    hi2 = np.where(use_water, hi, np.minimum(hi, 0.0))
    res = _bisect(f, lo2, hi2)
    res = np.where(ok, res, np.nan)
    return _out(res, scalar)


def wet_bulb_from_rh(t_c, rh_pct, pressure_pa):
    """Wet bulb in degC from dry bulb, RH in percent and pressure."""
    (t, rh, p), scalar = _prep(t_c, rh_pct, pressure_pa)
    return _out(wet_bulb_from_w(t, w_from_rh(t, rh, p), p), scalar)


def wet_bulb_from_dew_point(t_c, dew_point_c, pressure_pa):
    """Wet bulb in degC from dry bulb, dew point and pressure."""
    (t, dp, p), scalar = _prep(t_c, dew_point_c, pressure_pa)
    return _out(wet_bulb_from_w(t, w_from_dew_point(dp, p), p), scalar)
