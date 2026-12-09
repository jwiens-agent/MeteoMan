"""Solar geometry for hour-ending intervals (PLAN 3.1, T9).

Solar position of an interval is computed at its midpoint (``grid - 30 min``) with
pvlib's NREL SPA. Quantities that depend on the whole interval (extraterrestrial
horizontal radiation, the sun-up fraction) average ``SUBSTEPS`` sub-interval
midpoints, so they stay right at sunrise and sunset when the midpoint sun is down
but the sun is up for part of the hour.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pvlib import irradiance, solarposition

__all__ = [
    "SOLAR_CONSTANT",
    "HORIZON_TOL_DEG",
    "SUBSTEPS",
    "interval_midpoints",
    "interval_sun",
    "solar_noon_lst_hour",
    "solar_position",
    "subinterval_times",
]

#: W/m2, the value the EPW/EnergyPlus convention uses for extraterrestrial radiation.
SOLAR_CONSTANT = 1367.0
#: Sub-interval samples per hour for sun-up fraction and mean cosine of zenith.
SUBSTEPS = 6
#: Degrees below the horizon at which a probe still counts as sun up (see interval_sun).
HORIZON_TOL_DEG = 0.05

_HOUR = pd.Timedelta(hours=1)


def _check_utc(grid: pd.DatetimeIndex) -> None:
    if not isinstance(grid, pd.DatetimeIndex) or grid.tz is None or str(grid.tz) != "UTC":
        raise ValueError("grid must be a tz-aware UTC DatetimeIndex of interval ends")


def interval_midpoints(grid: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Midpoints of the hour intervals that end at ``grid``."""
    _check_utc(grid)
    return grid - _HOUR / 2


def subinterval_times(grid: pd.DatetimeIndex, substeps: int = SUBSTEPS) -> pd.DatetimeIndex:
    """``substeps`` evenly spaced sub-interval midpoints per interval, interval-major."""
    _check_utc(grid)
    ends = grid.tz_convert("UTC").tz_localize(None)
    hour_ns = _HOUR.value
    offsets = np.array(
        [(2 * k + 1) * hour_ns // (2 * substeps) - hour_ns for k in range(substeps)],
        dtype="int64",
    ).astype("timedelta64[ns]")
    stamps = (ends.to_numpy()[:, None] + offsets[None, :]).ravel()
    return pd.DatetimeIndex(stamps).tz_localize("UTC")


def solar_position(
    grid: pd.DatetimeIndex,
    lat: float,
    lon: float,
    elevation_m: float = 0.0,
    pressure_pa: float | None = None,
    temperature_c: float = 12.0,
) -> pd.DataFrame:
    """SPA position at interval midpoints: ``zenith``, ``apparent_zenith``, ``azimuth``."""
    pos = solarposition.get_solarposition(
        interval_midpoints(grid),
        lat,
        lon,
        altitude=elevation_m,
        pressure=pressure_pa,
        temperature=temperature_c,
        method="nrel_numpy",
    )
    out = pos[["zenith", "apparent_zenith", "azimuth"]].copy()
    out.index = grid
    return out


def _nearest_transit(mid: pd.DatetimeIndex, lon: float) -> pd.DatetimeIndex:
    """Upper transit (UTC) nearest each time in ``mid``, from the Spencer EoT formula."""
    naive = mid.tz_localize(None)
    mid_ns = naive.to_numpy()
    day0 = naive.normalize()
    best = None
    bestd = None
    for k in (-1, 0, 1):
        day = day0 + pd.Timedelta(days=k)
        eot = np.asarray(solarposition.equation_of_time_spencer71(np.asarray(day.day_of_year)))
        hours = 12.0 - lon / 15.0 - eot / 60.0
        cand = day.to_numpy() + (hours * 3.6e12).astype("int64").astype("timedelta64[ns]")
        dist = np.abs(cand - mid_ns)
        if best is None:
            best, bestd = cand, dist
        else:
            m = dist < bestd
            best = np.where(m, cand, best)
            bestd = np.where(m, dist, bestd)
    return pd.DatetimeIndex(best).tz_localize("UTC")


def interval_sun(
    grid: pd.DatetimeIndex,
    lat: float,
    lon: float,
    elevation_m: float = 0.0,
    pressure_pa: float | None = None,
    temperature_c: float = 12.0,
    substeps: int = SUBSTEPS,
) -> pd.DataFrame:
    """Per-interval solar quantities, indexed by ``grid``.

    Columns: ``zenith`` and ``apparent_zenith`` at the midpoint (degrees),
    ``cos_zenith`` (cosine of the midpoint zenith), ``sun_up_fraction`` (share of
    the interval with apparent elevation above 0, sample-based, never used to
    classify rows), ``sun_up`` (conservative whole-interval test: True when the
    apparent zenith is below ``90 + HORIZON_TOL_DEG`` at the start, the end or the
    upper transit clamped into ``[end - 1 h, end]``; each row uses only its own
    probes), ``etr_dni`` (I0 in Wh/m2 when ``sun_up``, else 0) and ``etr_horiz``
    (I0 times the mean of ``max(cos z, 0)`` over the interval, Wh/m2).

    Scope: sun_up = apparent zenith < 90 + 0.05° at start, end and clamped transit;
    no false night whenever pvlib's apparent elevation just above its refraction
    cutoff is ≤ −0.05° (every default-atmosphere call); a false day can occur when
    the sun stays within 0.05° below the horizon all hour.
    """
    out = solar_position(grid, lat, lon, elevation_m, pressure_pa, temperature_c)
    sub = solarposition.get_solarposition(
        subinterval_times(grid, substeps),
        lat,
        lon,
        altitude=elevation_m,
        pressure=pressure_pa,
        temperature=temperature_c,
        method="nrel_numpy",
    )
    n = len(grid)
    # Conservative whole-interval test: the apparent elevation peaks near the start,
    # the end or the upper transit, so probe those three instants per row. The
    # declination drift and the Spencer transit error make this maximum slightly low
    # (< 0.02 deg), hence the HORIZON_TOL_DEG margin. Scope: sun_up = apparent zenith
    # < 90 + 0.05° at start, end and clamped transit; no false night whenever pvlib's
    # apparent elevation just above its refraction cutoff is ≤ −0.05° (every
    # default-atmosphere call); a false day can occur when the sun stays within 0.05°
    # below the horizon all hour.
    start = grid - _HOUR
    transit = _nearest_transit(grid - _HOUR / 2, lon)
    clamped = pd.DatetimeIndex(
        np.clip(
            transit.tz_localize(None).to_numpy(),
            start.tz_localize(None).to_numpy(),
            grid.tz_localize(None).to_numpy(),
        )
    ).tz_localize("UTC")
    probe = start.append(grid).append(clamped)
    uniq = probe.unique()
    edge = solarposition.get_solarposition(
        uniq,
        lat,
        lon,
        altitude=elevation_m,
        pressure=pressure_pa,
        temperature=temperature_c,
        method="nrel_numpy",
    )
    # Map back by timestamp, never by position, so a row ignores its neighbours.
    edge_up_s = pd.Series(edge["apparent_zenith"].to_numpy() < 90.0 + HORIZON_TOL_DEG, index=uniq)
    edge_up = edge_up_s.reindex(probe).to_numpy().reshape(3, n)
    cosz = np.cos(np.radians(sub["zenith"].to_numpy())).reshape(n, substeps)
    up = (sub["apparent_zenith"].to_numpy() < 90.0).reshape(n, substeps)
    i0 = irradiance.get_extra_radiation(
        grid - _HOUR / 2, solar_constant=SOLAR_CONSTANT, method="spencer"
    ).to_numpy()
    fraction = up.mean(axis=1)
    any_up = edge_up.any(axis=0)
    out["cos_zenith"] = np.cos(np.radians(out["zenith"].to_numpy()))
    out["sun_up_fraction"] = fraction
    out["sun_up"] = any_up
    out["etr_dni"] = np.where(any_up, i0, 0.0)
    out["etr_horiz"] = i0 * np.clip(cosz, 0.0, None).mean(axis=1)
    return out


def solar_noon_lst_hour(day_of_year, lon: float, tz_offset_h: float) -> np.ndarray:
    """Local-standard-time clock hour (0-24, fractional) of solar noon.

    ``12 - (lon - 15 * tz_offset_h) / 15 - EoT / 60`` with the Spencer (1971)
    equation of time. The EPW hour containing solar noon is ``floor(result) + 1``.
    """
    eot_min = solarposition.equation_of_time_spencer71(np.atleast_1d(day_of_year))
    return 12.0 - (lon - 15.0 * tz_offset_h) / 15.0 - np.asarray(eot_min) / 60.0
