"""Regularisation of raw station reports onto the LST grid (PLAN section 3.2, P2, T14).

Input contract (what the T11 GHCNh adapter emits, ``SourceData.raw_obs=True``)
-----------------------------------------------------------------------------
T10 only supplies the station's time-zone offset, which becomes ``grid`` through
:func:`meteoman.timegrid.lst_grid`; it does not produce the reports.

``reports`` is a :class:`pandas.DataFrame`, one row per report, with

* ``obs_time_utc``: the report instant, a tz-aware UTC datetime column (naive or non-UTC
  values are an error; so are missing times). An input with zero rows may have any dtypes
  (for example an object-dtype ``pd.DataFrame(columns=[...])`` for a year with no data) but
  still needs ``obs_time_utc`` and ``report_type``; the output is then all ``MISSING``.
  Non-empty frames are checked strictly.
* ``report_type``: the report code as in the GHCNh ``_Report_Type`` columns, e.g. ``"FM15"``
  (METAR), ``"FM16"`` (SPECI), ``"FM12"`` (SYNOP). Compared after ``strip().upper()``; missing
  values count as "other".
* any number of numeric variable columns named as in :mod:`meteoman.core.variables`
  (``dry_bulb_c``, ``dew_point_c``, ...), NaN where the report does not carry that variable.
  Every column that is not one of the three special columns is treated as a variable and
  appears in the output, so extra instantaneous columns (for example the altimeter setting used
  by T17) pass straight through.
* optional ``precip_period_h``: the number of hours the report's ``precip_mm`` total covers
  (1, 3, 6, 24, ...). Only reports with ``precip_period_h == 1`` contribute precipitation.
  When the column is absent the covered period is unknown, so precipitation is left missing
  rather than guessed.

``grid`` is the target hour-ending instants as a tz-aware UTC ``DatetimeIndex``, normally from
:func:`meteoman.timegrid.lst_grid`. The algorithm is the same for whole-hour and fractional
offsets because only the grid instants matter. The grid must be strictly increasing with
spacing of at least one hour (the +-30 min windows must not overlap).

Rules
-----
1. Exact duplicates are dropped and counted: rows with the same ``obs_time_utc`` and the same
   value in every value column (including ``precip_period_h``; NaN equal to NaN). The report
   type is *not* part of the key; the row with the best type rank (FM15 > FM16 > FM12 > other)
   is kept, then the first in input order.
2. The candidates for instant ``t`` are the reports in ``[t - 30 min, t + 30 min)``: a report
   exactly at ``t - 30 min`` belongs to ``t``, one exactly at ``t + 30 min`` to the next instant.
   Per variable the value comes from the *closest* report that has a non-null value for that
   variable; ties in distance prefer FM15 over FM16 over FM12 over any other type, and remaining
   ties the report that comes first in the input.
3. Stations that only report every 3 or 6 hours leave the other instants ``MISSING``; filling
   them is T16's job.
4. Precipitation is one hourly total, never a sum (overlapping past-hour totals would be
   counted twice). Among in-window reports with ``precip_period_h == 1`` and a non-null
   ``precip_mm``, the closest FM15 is taken; if there is none, the closest hourly total of any
   type (same tie order as rule 2). Multi-hour totals are ignored (never distributed). An
   instant with no hourly total stays missing.

Result values are ``OBSERVED`` where a value was taken and ``MISSING``
(NaN) otherwise. ``multi_report_hours`` counts grid instants that had more than one distinct
report (after duplicate removal) in the window.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData

__all__ = [
    "PRECIP_PERIOD",
    "REGULARISE_WINDOW",
    "REPORT_PRIORITY",
    "Regularised",
    "regularise",
]

#: Optional input column: hours covered by the report's precipitation total.
PRECIP_PERIOD = "precip_period_h"
OBS_TIME = "obs_time_utc"
REPORT_TYPE = "report_type"
#: Half-width of the candidate window around each grid instant.
REGULARISE_WINDOW = pd.Timedelta(minutes=30)
#: Tie-break order for equally close reports; unlisted types rank after all of these.
REPORT_PRIORITY: tuple[str, ...] = ("FM15", "FM16", "FM12")

_HOUR = pd.Timedelta(hours=1)
_OBSERVED = np.uint8(Flag.OBSERVED)
_MISSING = np.uint8(Flag.MISSING)


@dataclass
class Regularised:
    """Result of :func:`regularise`."""

    data: HourlyData
    #: Rows removed as exact duplicates of an earlier row (whole input, before windowing).
    duplicates_dropped: int
    #: Grid instants whose window held more than one distinct report.
    multi_report_hours: int


def _check_grid(grid: pd.DatetimeIndex) -> None:
    if not isinstance(grid, pd.DatetimeIndex) or grid.tz is None or str(grid.tz) != "UTC":
        raise ValueError("grid must be a tz-aware UTC DatetimeIndex")
    if len(grid) > 1 and (np.diff(grid.as_unit("ns").asi8) < _HOUR.value).any():
        raise ValueError("grid must be strictly increasing with spacing of at least one hour")


def regularise(
    reports: pd.DataFrame, grid: pd.DatetimeIndex, *, source: str = "ghcnh"
) -> Regularised:
    """Raw reports -> one value per variable per grid instant (see the module docstring)."""
    _check_grid(grid)
    for col in (OBS_TIME, REPORT_TYPE):
        if col not in reports.columns:
            raise ValueError(f"reports must have a {col!r} column")

    var_cols = [c for c in reports.columns if c not in (OBS_TIME, REPORT_TYPE, PRECIP_PERIOD)]
    if reports.empty:
        return _empty_result(grid, var_cols, source)

    times = reports[OBS_TIME]
    if not isinstance(times.dtype, pd.DatetimeTZDtype) or str(times.dt.tz) != "UTC":
        raise ValueError(f"{OBS_TIME} must be a tz-aware UTC datetime column")
    if times.isna().any():
        raise ValueError(f"{OBS_TIME} must not contain missing values")

    for c in var_cols:
        if not pd.api.types.is_numeric_dtype(reports[c]):
            raise ValueError(f"variable column {c!r} must be numeric")

    df = reports.copy()
    df[REPORT_TYPE] = df[REPORT_TYPE].astype("object").map(_norm_type)
    n_in = len(df)
    df = _drop_duplicates(df, var_cols)
    duplicates = n_in - len(df)

    out_cols = list(var_cols)
    values, flags = _blank(grid, out_cols)

    # Assign each report to the grid instant t with t - 30 min <= time < t + 30 min.
    t_ns = pd.DatetimeIndex(df[OBS_TIME]).as_unit("ns").asi8
    g_ns = grid.as_unit("ns").asi8
    pos = np.searchsorted(g_ns, t_ns + REGULARISE_WINDOW.value, side="right") - 1
    in_grid = pos >= 0
    safe = np.where(in_grid, pos, 0)
    dist = t_ns - g_ns[safe] if len(g_ns) else np.zeros_like(t_ns)
    in_win = in_grid & (dist >= -REGULARISE_WINDOW.value) & (dist < REGULARISE_WINDOW.value)

    df["_k"] = pos
    df["_dist"] = np.abs(dist)
    df["_rank"] = df[REPORT_TYPE].map(_rank).astype(int)
    df["_ord"] = np.arange(len(df))
    win = df[in_win]

    multi = int((win.groupby("_k").size() > 1).sum()) if len(win) else 0

    ordered = win.sort_values(["_k", "_dist", "_rank", "_ord"], kind="stable")
    for col in out_cols:
        if col == v.PRECIP:
            k, vals = _hourly_precip(ordered)
        else:
            have = ordered[ordered[col].notna()].drop_duplicates("_k", keep="first")
            k, vals = have["_k"].to_numpy(), have[col].to_numpy(dtype=float)
        ci = out_cols.index(col)
        values.iloc[k, ci] = vals
        flags.iloc[k, ci] = _OBSERVED

    return _result(grid, values, flags, source, duplicates, multi)


def _blank(grid: pd.DatetimeIndex, cols: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    shape = (len(grid), len(cols))
    values = pd.DataFrame(np.full(shape, np.nan), index=grid, columns=cols)
    flags = pd.DataFrame(np.full(shape, _MISSING, dtype=np.uint8), index=grid, columns=cols)
    return values, flags


def _empty_result(grid: pd.DatetimeIndex, cols: list[str], source: str) -> Regularised:
    values, flags = _blank(grid, cols)
    return _result(grid, values, flags, source, 0, 0)


def _result(
    grid: pd.DatetimeIndex,
    values: pd.DataFrame,
    flags: pd.DataFrame,
    source: str,
    duplicates: int,
    multi: int,
) -> Regularised:
    out_cols = list(values.columns)
    shape = values.shape
    sources = {c: source for c in out_cols if (flags[c] == _OBSERVED).any()}
    data = HourlyData(
        values=values,
        flags=flags,
        sources=sources,
        qc_failed=pd.DataFrame(np.zeros(shape, dtype=bool), index=grid, columns=out_cols),
    )
    return Regularised(data=data, duplicates_dropped=duplicates, multi_report_hours=multi)


def _drop_duplicates(df: pd.DataFrame, var_cols: list[str]) -> pd.DataFrame:
    """Drop rows equal in time and every value column; keep the best type rank, then first."""
    key = [OBS_TIME, *var_cols, *([PRECIP_PERIOD] if PRECIP_PERIOD in df.columns else [])]
    rank = df[REPORT_TYPE].map(_rank).astype(int)
    df = df.reset_index(drop=True)  # position, not label: callers may pass a repeated index
    by_rank = df.assign(_r=rank.to_numpy()).sort_values("_r", kind="stable")
    keep = by_rank.index[~by_rank.duplicated(subset=key, keep="first")]
    return df.loc[df.index.isin(keep)].reset_index(drop=True)


def _hourly_precip(ordered: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Grid positions and the one hourly ``precip_mm`` total per instant (never a sum).

    ``ordered`` is sorted by instant, distance, type rank and input order: the closest FM15
    hourly total wins, else the closest hourly total of any type.
    """
    empty = (np.array([], dtype=int), np.array([], dtype=float))
    if PRECIP_PERIOD not in ordered.columns or ordered.empty:
        return empty
    hourly = ordered[(ordered[PRECIP_PERIOD] == 1) & ordered[v.PRECIP].notna()]
    best = hourly[hourly["_rank"] == 0].drop_duplicates("_k", keep="first")
    rest = hourly[~hourly["_k"].isin(best["_k"])].drop_duplicates("_k", keep="first")
    both = pd.concat([best, rest])
    return both["_k"].to_numpy(dtype=int), both[v.PRECIP].to_numpy(dtype=float)


def _norm_type(value: object) -> str:
    return "" if value is None or value is pd.NA or value != value else str(value).strip().upper()


def _rank(report_type: str) -> int:
    try:
        return REPORT_PRIORITY.index(report_type)
    except ValueError:
        return len(REPORT_PRIORITY)
