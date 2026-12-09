"""Derived quantities (PLAN P6, P7, section 3.5, D12-D14).

``derive(data, site)`` takes an ``HourlyData`` whose gaps are already filled (T16) and returns a
new one in which these columns are completed, each newly written value flagged:

* station pressure: kept where present; otherwise from the altimeter setting, then from
  sea-level pressure, then from the site elevation (ASHRAE eq. 3). Flag ``DERIVED``.
* relative humidity (where missing), humidity ratio, wet bulb, enthalpy from dry bulb, dew point
  and pressure via :mod:`meteoman.psychro`. Flag ``DERIVED``.
* sky cover: a missing total or opaque value copies the other; both missing gives
  ``DEFAULT_SKY_TENTHS``. Flag ``DERIVED``.
* horizontal infrared (where missing) from dry bulb, dew point and opaque sky cover (D13).
* solar: :func:`meteoman.solar.split_irradiance` (closure, decomposition, night zeroing) with the
  site elevation. Recomputed DNI/DHI are ``MODELLED``; values set to 0 at night are ``DERIVED``.
  Extraterrestrial horizontal/normal radiation and the Perez illuminance columns are ``DERIVED``.

A daytime hour whose GHI is still NaN stays NaN in the solar and illuminance columns: filling
GHI is not this step's job.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from meteoman import psychro
from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.solar import horizontal_ir, perez_illuminance, split_irradiance

__all__ = [
    "ALTIMETER",
    "DEFAULT_SKY_TENTHS",
    "SEA_LEVEL_PRESSURE",
    "altimeter_to_station_pressure",
    "derive",
    "sea_level_to_station_pressure",
]

#: Optional input columns (Pa) that a source adapter may supply when station pressure is absent.
ALTIMETER = "altimeter_setting_pa"
SEA_LEVEL_PRESSURE = "sea_level_pressure_pa"

#: Sky cover (tenths) used where neither total nor opaque cover is known.
DEFAULT_SKY_TENTHS = 5.0

_ALT_N = 0.190284
_ALT_C = 1013.25**_ALT_N * 0.0065 / 288.0  # about 8.42288e-5 hPa^n per m
_ALT_OFFSET_HPA = 0.3
_DERIVED = np.uint8(Flag.DERIVED)
_MISSING = np.uint8(Flag.MISSING)
_MODELLED = np.uint8(Flag.MODELLED)
_NEW_COLUMNS = (
    v.PRESSURE,
    v.REL_HUMIDITY,
    v.TOTAL_SKY,
    v.OPAQUE_SKY,
    v.GHI,
    v.DNI,
    v.DHI,
    v.HORIZ_IR,
    v.ETR_HORIZ,
    v.ETR_DNI,
    v.GH_ILLUM,
    v.DN_ILLUM,
    v.DH_ILLUM,
    v.ZEN_LUM,
    v.WET_BULB,
    v.HUMIDITY_RATIO,
    v.ENTHALPY,
)


def altimeter_to_station_pressure(altimeter_pa, elevation_m: float):
    """Station pressure (Pa) from an altimeter setting (Pa) at station elevation ``elevation_m``.

    Exact inverse of the NWS altimeter-setting formula (n = 0.190284, c = 1013.25^n * 0.0065 / 288,
    P and A in hPa, H in m): the forward form is ``A = (P - 0.3) (1 + c H / (P - 0.3)^n)^(1/n)``,
    hence ``P = (A^n - c H)^(1/n) + 0.3``.
    """
    a_hpa = np.asarray(altimeter_pa, dtype=float) / 100.0
    with np.errstate(all="ignore"):
        p_hpa = (a_hpa**_ALT_N - _ALT_C * elevation_m) ** (1.0 / _ALT_N) + _ALT_OFFSET_HPA
    return p_hpa * 100.0


def sea_level_to_station_pressure(slp_pa, elevation_m: float, temp_c):
    """Station pressure (Pa) from sea-level pressure, elevation and dry bulb.

    Hypsometric reduction with the standard lapse rate:
    ``P = SLP (1 - 0.0065 H / (T + 0.0065 H + 273.15))^5.257``.
    """
    slp = np.asarray(slp_pa, dtype=float)
    t = np.asarray(temp_c, dtype=float)
    with np.errstate(all="ignore"):
        return slp * (1.0 - 0.0065 * elevation_m / (t + 0.0065 * elevation_m + 273.15)) ** 5.257


def _station_pressure(values: pd.DataFrame, site: Site) -> tuple[pd.Series, pd.Series]:
    """Station pressure and a mask of the values that had to be derived."""
    idx = values.index
    nan = pd.Series(np.nan, index=idx)
    p = values[v.PRESSURE].astype(float) if v.PRESSURE in values else nan.copy()
    todo = p.isna()
    if ALTIMETER in values:
        alt = altimeter_to_station_pressure(values[ALTIMETER], site.elevation_m)
        p = p.where(~todo, pd.Series(alt, index=idx))
    if SEA_LEVEL_PRESSURE in values:
        t = values[v.DRY_BULB].fillna(15.0) if v.DRY_BULB in values else 15.0
        slp = sea_level_to_station_pressure(values[SEA_LEVEL_PRESSURE], site.elevation_m, t)
        p = p.where(p.notna(), pd.Series(slp, index=idx))
    p = p.where(p.notna(), float(psychro.standard_pressure(site.elevation_m)))
    return p, todo


def derive(data: HourlyData, site: Site) -> HourlyData:
    """Complete the derived columns of ``data`` (see module docstring); returns a new object."""
    missing = [c for c in (v.DRY_BULB, v.DEW_POINT) if c not in data.values]
    if missing:
        raise ValueError(f"derive requires columns {missing} in data.values")
    values = data.values.copy()
    flags = data.flags.copy()
    qc = data.qc_failed.copy()
    for col in _NEW_COLUMNS:
        if col not in values:
            values[col] = np.nan
            flags[col] = np.uint8(Flag.MISSING)
            qc[col] = False
    flags = flags.astype(np.uint8)
    idx = values.index
    sources = dict(data.sources)

    def put(col: str, new: pd.Series, mask: pd.Series, flag: np.uint8 | pd.Series = _DERIVED):
        """Write ``new`` where ``mask`` and set the flag there."""
        mask = mask.to_numpy(dtype=bool) & new.notna().to_numpy()
        values.loc[mask, col] = new.to_numpy()[mask]
        flags.loc[mask, col] = flag.to_numpy()[mask] if isinstance(flag, pd.Series) else flag

    # Pressure.
    p, p_todo = _station_pressure(values, site)
    put(v.PRESSURE, p, p_todo)

    # Sky cover.
    total, opaque = values[v.TOTAL_SKY], values[v.OPAQUE_SKY]
    new_total = total.where(total.notna(), opaque).fillna(DEFAULT_SKY_TENTHS)
    new_opaque = opaque.where(opaque.notna(), total).fillna(DEFAULT_SKY_TENTHS)
    put(v.TOTAL_SKY, new_total, total.isna())
    put(v.OPAQUE_SKY, new_opaque, opaque.isna())

    # Psychrometrics (dew point is capped at dry bulb).
    t_db = values[v.DRY_BULB]
    t_dp = np.minimum(values[v.DEW_POINT], t_db)
    w = pd.Series(psychro.w_from_dew_point(t_dp, p), index=idx)
    every = pd.Series(True, index=idx)
    rh = pd.Series(psychro.rh_from_w(t_db, w, p), index=idx).clip(0.0, 100.0)
    put(v.REL_HUMIDITY, rh, values[v.REL_HUMIDITY].isna())
    put(v.HUMIDITY_RATIO, w, every)
    put(v.WET_BULB, pd.Series(psychro.wet_bulb_from_w(t_db, w, p), index=idx), every)
    put(v.ENTHALPY, pd.Series(psychro.enthalpy(t_db, w), index=idx), every)

    # Solar split, closure, night zeroing.
    orig = values[[v.GHI, v.DNI, v.DHI]].copy()
    res = split_irradiance(
        idx,
        orig[v.GHI],
        site.lat,
        site.lon,
        dni=orig[v.DNI],
        dhi=orig[v.DHI],
        elevation_m=site.elevation_m,
        pressure_pa=p,
        dew_point_c=t_dp,
    )
    night = res.model.eq("night")
    for col, new in ((v.GHI, res.ghi), (v.DNI, res.dni), (v.DHI, res.dhi)):
        zeroed = night & (orig[col].isna() | (orig[col] != 0.0))
        values[col] = new.to_numpy()
        if col != v.GHI:
            flags.loc[res.modelled, col] = _MODELLED
        flags.loc[zeroed, col] = _DERIVED
        flags.loc[values[col].isna(), col] = _MISSING

    # Extraterrestrial radiation and illuminance.
    sun = res.sun
    put(v.ETR_HORIZ, sun["etr_horiz"], every)
    put(v.ETR_DNI, sun["etr_dni"], every)
    lux = perez_illuminance(
        values[v.GHI],
        values[v.DNI],
        values[v.DHI],
        sun["zenith"],
        t_dp,
        sun["etr_dni"],
    )
    for col in (v.GH_ILLUM, v.DN_ILLUM, v.DH_ILLUM, v.ZEN_LUM):
        put(col, lux[col], every)

    # Horizontal infrared (D13).
    ir = pd.Series(horizontal_ir(t_db, t_dp, values[v.OPAQUE_SKY]), index=idx)
    put(v.HORIZ_IR, ir, values[v.HORIZ_IR].isna())

    for col in _NEW_COLUMNS:
        if col not in sources and (flags[col] == _DERIVED).any():
            sources[col] = "derived"
    return HourlyData(values=values, flags=flags, sources=sources, qc_failed=qc)
