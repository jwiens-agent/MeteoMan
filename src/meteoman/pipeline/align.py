"""Alignment of gridded sources (ERA5, POWER) onto the LST hour-ending grid (PLAN §3.1).

Thin frame-level wrappers around :mod:`meteoman.timegrid`; the time arithmetic lives there.
Wind direction is blended through u/v components, never as an angle.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from meteoman import timegrid
from meteoman.core import variables as v

#: ERA5 columns sampled at the valid time (instantaneous).
INSTANT_COLUMNS: tuple[str, ...] = (v.DRY_BULB, v.DEW_POINT, v.PRESSURE, v.WIND_SPEED, v.TOTAL_SKY)
#: Columns that are means over the hour ending at the label (W/m2 = Wh/m2 per hour).
INTERVAL_MEAN_COLUMNS: tuple[str, ...] = (v.GHI, v.DNI, v.DHI)
#: Columns that are totals over the hour ending at the label.
INTERVAL_SUM_COLUMNS: tuple[str, ...] = (v.PRECIP,)


def concat_years(frames: list[pd.DataFrame]) -> pd.DataFrame:
    """Join per-UTC-year frames into one sorted frame without duplicate timestamps."""
    if not frames:
        return pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC"))
    out = pd.concat(frames).sort_index()
    return out[~out.index.duplicated(keep="first")]


def align_wind_direction(
    speed: pd.Series, direction: pd.Series, grid: pd.DatetimeIndex
) -> pd.Series:
    """Direction (degrees from north) on ``grid``; whole-hour grids are an exact relabel.

    Fractional offsets blend the u/v components of the two surrounding hours. North stays 360
    where the source says 360; a calm hour (speed 0) is direction 0.
    """
    if (grid == grid.floor("h")).all():
        return timegrid.align_instantaneous(direction, grid)
    rad = np.deg2rad(direction.to_numpy(dtype=float))
    spd = speed.to_numpy(dtype=float)
    u = pd.Series(-spd * np.sin(rad), index=direction.index)
    w = pd.Series(-spd * np.cos(rad), index=direction.index)
    ub = timegrid.align_instantaneous(u, grid).to_numpy()
    wb = timegrid.align_instantaneous(w, grid).to_numpy()
    with np.errstate(invalid="ignore"):
        deg = np.degrees(np.arctan2(-ub, -wb)) % 360.0
    deg = np.where(np.hypot(ub, wb) < 1e-9, 0.0, np.where(deg == 0.0, 360.0, deg))
    deg = np.where(np.isnan(ub) | np.isnan(wb), np.nan, deg)
    return pd.Series(deg, index=grid)


def align_gridded(frame: pd.DataFrame, grid: pd.DatetimeIndex, columns: list[str]) -> pd.DataFrame:
    """The ``columns`` of a UTC-hourly source frame on ``grid`` (absent columns are skipped)."""
    out: dict[str, pd.Series] = {}
    for col in columns:
        if col not in frame.columns:
            continue
        if col == v.WIND_DIR:
            if v.WIND_SPEED in frame.columns:
                out[col] = align_wind_direction(frame[v.WIND_SPEED], frame[col], grid)
            else:
                out[col] = timegrid.align_instantaneous(frame[col], grid)
        elif col in INTERVAL_SUM_COLUMNS:
            out[col] = timegrid.align_interval(frame[col], grid, how="sum")
        elif col in INTERVAL_MEAN_COLUMNS:
            out[col] = timegrid.align_interval(frame[col], grid, how="mean")
        else:
            out[col] = timegrid.align_instantaneous(frame[col], grid)
    return pd.DataFrame(out, index=grid)
