"""Time grid and conventions (PLAN D3, section 3.1; SPEC P3).

Internal time axis: tz-aware UTC timestamps of hour-interval **ends** on a grid
aligned to whole hours of the site's local standard time (LST, no DST). EPW hour
``h`` of date ``d`` is the interval ending at ``d h:00`` LST; ``h = 24`` is the
interval ending at 00:00 LST of the next day.

Source conventions handled here:

* GHCNh: instantaneous, UTC. It is regularised to the nearest report within
  +-30 min of each grid instant (PLAN 3.2, T14), not by ``align_instantaneous``.
* ERA5: instantaneous fields at the instant (``align_instantaneous``);
  accumulations labelled at the interval end (``align_interval``).
* NASA POWER: the stamp ``HH`` marks the *start* of the hour, so the value is
  the interval ending at ``HH + 1`` UTC (``power_stamp_to_interval_end``).

Zeroing solar where the sun is below the horizon for the whole target interval
(PLAN 3.1, last interval bullet) needs solar geometry and lives with the solar
code, not here.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Iterable
from typing import Literal

import numpy as np
import pandas as pd

__all__ = [
    "align_instantaneous",
    "align_interval",
    "epw_fields",
    "from_lst",
    "lst_grid",
    "to_lst",
    "power_stamp_to_interval_end",
    "utc_years_needed",
]

_HOUR = pd.Timedelta(hours=1)

_DateLike = dt.date | str | pd.Timestamp


def _offset(tz_offset_h: float) -> pd.Timedelta:
    if not math.isfinite(tz_offset_h) or not -14.0 <= tz_offset_h <= 14.0:
        raise ValueError(f"tz_offset_h must be within -14..+14, got {tz_offset_h!r}")
    return pd.Timedelta(seconds=round(tz_offset_h * 3600))


def _as_date(value: _DateLike) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    if ts.tzinfo is not None:
        raise ValueError("LST dates must be naive (calendar dates in local standard time)")
    return ts.normalize()


def lst_grid(
    start_lst_date: _DateLike, end_lst_date: _DateLike, tz_offset_h: float
) -> pd.DatetimeIndex:
    """Hour-ending grid for the LST dates ``start..end`` inclusive, as UTC instants.

    The first instant is 01:00 LST of ``start_lst_date`` and the last is 00:00 LST
    of the day after ``end_lst_date`` (EPW hour 24). A full year therefore has
    8760 or 8784 entries whatever the offset. Instants are ``lst - tz_offset_h``.
    """
    off = _offset(tz_offset_h)
    start = _as_date(start_lst_date)
    end = _as_date(end_lst_date)
    if end < start:
        raise ValueError("end_lst_date must not precede start_lst_date")
    lst = pd.date_range(start + _HOUR, end + pd.Timedelta(days=1), freq="h")
    return (lst - off).tz_localize("UTC")


def to_lst(index: pd.DatetimeIndex, tz_offset_h: float) -> pd.DatetimeIndex:
    """Naive LST hour-ending timestamps of UTC instants (``utc + offset``).

    The offset is rounded to whole seconds exactly as in ``lst_grid``, so fractional
    offsets that are inexact in binary (5.1) never land a nanosecond off the hour.
    Subtract one hour to get the hour an interval covers (``epw_fields`` does).
    """
    return index.tz_convert("UTC").tz_localize(None) + _offset(tz_offset_h)


def from_lst(index: pd.DatetimeIndex, tz_offset_h: float) -> pd.DatetimeIndex:
    """UTC instants (tz-aware) of naive LST timestamps: the exact inverse of ``to_lst``.

    Uses the same whole-second offset rounding, so ``from_lst(to_lst(x, o), o) == x``.
    """
    return (index - _offset(tz_offset_h)).tz_localize("UTC")


def _check_utc(index: pd.DatetimeIndex, what: str) -> None:
    if not isinstance(index, pd.DatetimeIndex) or index.tz is None:
        raise ValueError(f"{what} must have a tz-aware DatetimeIndex")
    if str(index.tz) != "UTC":
        raise ValueError(f"{what} must be in UTC, got {index.tz}")


def _hourly_blend[T: (pd.Series, pd.DataFrame)](data: T, grid: pd.DatetimeIndex) -> T:
    """``(1-g)*x(u0) + g*x(u0+1h)`` for grid instants ``u0 + g`` (u0 whole UTC hour)."""
    _check_utc(data.index, "source data")
    _check_utc(grid, "grid")
    if (data.index != data.index.floor("h")).any():
        raise ValueError("source data must be on whole UTC hours")
    if data.index.has_duplicates:
        raise ValueError("source data has duplicate timestamps")
    u0 = grid.floor("h")
    g = ((grid - u0) / _HOUR).to_numpy(dtype=float)
    lo = data.reindex(u0)
    hi = data.reindex(u0 + _HOUR)
    lo_v = lo.to_numpy(dtype=float)
    hi_v = hi.to_numpy(dtype=float)
    w = g if lo_v.ndim == 1 else g[:, None]
    # g == 0: the grid instant is a whole UTC hour; a missing neighbour must not matter.
    out = np.where(w == 0.0, lo_v, (1.0 - w) * lo_v + w * hi_v)
    result = lo.astype(float)
    result.iloc[:] = out
    result.index = grid
    return result


def align_instantaneous[T: (pd.Series, pd.DataFrame)](
    series_utc_hourly: T, grid: pd.DatetimeIndex
) -> T:
    """Instantaneous values at whole UTC hours -> the grid instants.

    Whole-hour offsets pick the value at the instant; fractional offsets are
    linearly interpolated in time between the two surrounding UTC hours. Missing
    (absent or NaN) inputs give NaN; nothing is extrapolated.
    """
    return _hourly_blend(series_utc_hourly, grid)


def align_interval[T: (pd.Series, pd.DataFrame)](
    series_interval_end_utc: T,
    grid: pd.DatetimeIndex,
    how: Literal["mean", "sum"] = "mean",
) -> T:
    """Hourly interval values labelled at the interval end (UTC) -> grid intervals.

    A source interval ending at UTC hour ``u`` covers ``[u-1h, u)``. A grid interval
    ending at ``u0 + g`` (``g`` in [0, 1) is the fractional part of ``-tz_offset_h``)
    overlaps source ``u0`` for ``1-g`` and source ``u0+1`` for ``g`` hours, so its
    value is ``(1-g)*I(u0) + g*I(u0+1)``. For ``how="mean"`` (rates such as W/m2, or
    Wh/m2 per hour) that is the overlap-weighted mean; for ``how="sum"`` (amounts
    such as mm) the overlap-weighted sum. For one-hour intervals both reduce to the
    same arithmetic, which conserves totals; the argument documents intent and is
    validated. Whole-hour offsets are an exact relabel.
    """
    if how not in ("mean", "sum"):
        raise ValueError(f"how must be 'mean' or 'sum', got {how!r}")
    return _hourly_blend(series_interval_end_utc, grid)


def power_stamp_to_interval_end(
    stamps: pd.DatetimeIndex | pd.Series,
) -> pd.DatetimeIndex | pd.Series:
    """NASA POWER ``HH`` stamps (start of hour, UTC) -> interval-end instants (+1 h).

    Naive stamps are taken to be UTC. Accepts a ``DatetimeIndex`` (returns one) or a
    datetime ``Series`` (returns a Series of end instants).
    """
    if isinstance(stamps, pd.DatetimeIndex):
        idx = stamps.tz_localize("UTC") if stamps.tz is None else stamps.tz_convert("UTC")
        return idx + _HOUR
    if isinstance(stamps, pd.Series):
        s = pd.DatetimeIndex(stamps)
        s = s.tz_localize("UTC") if s.tz is None else s.tz_convert("UTC")
        return pd.Series(s + _HOUR, index=stamps.index, name=stamps.name)
    raise TypeError("stamps must be a DatetimeIndex or a datetime Series")


def utc_years_needed(
    lst_years: Iterable[int],
    tz_offset_h: float,
    *,
    keyed_by: Literal["interval_start", "valid_time"],
    margin_h: float = 0.0,
) -> list[int]:
    """UTC calendar years of source data needed to cover the given LST years.

    ``keyed_by`` says how the source files are keyed by year and is required:

    * ``"interval_start"`` (NASA POWER): a source interval is attributed to the
      year of its *start*. Positive offsets reach into the previous UTC year,
      negative ones into the next; fractional offsets also need the following
      source hour (see ``align_interval``).
    * ``"valid_time"`` (ERA5 instantaneous and accumulations, GHCNh): the UTC years
      of every source timestamp the alignment reads, i.e. ``floor(first grid
      instant)`` through ``ceil(last grid instant)``, widened by ``margin_h`` hours
      on both sides (GHCNh callers pass 0.5 for the +-30 min window).

    ``margin_h`` must be finite and non-negative. The result is sorted.
    """
    if keyed_by not in ("interval_start", "valid_time"):
        raise ValueError(f"keyed_by must be 'interval_start' or 'valid_time', got {keyed_by!r}")
    if not math.isfinite(margin_h) or margin_h < 0:
        raise ValueError(f"margin_h must be finite and >= 0, got {margin_h!r}")
    _offset(tz_offset_h)
    margin = pd.Timedelta(hours=margin_h)
    years: set[int] = set()
    for y in lst_years:
        grid = lst_grid(dt.date(y, 1, 1), dt.date(y, 12, 31), tz_offset_h)
        first, last = grid[0], grid[-1]
        if keyed_by == "valid_time":
            years.update(
                range((first.floor("h") - margin).year, (last.ceil("h") + margin).year + 1)
            )
            continue
        # source intervals needed end at floor(t) and, if t is fractional, floor(t)+1h
        lo_end = first.floor("h")
        hi_end = last.floor("h")
        if last != hi_end:
            hi_end += _HOUR
        years.add((lo_end - _HOUR).year)
        years.add((hi_end - _HOUR).year)
    return sorted(years)


def epw_fields(
    grid: pd.DatetimeIndex, tz_offset_h: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Grid -> EPW ``(year, month, day, hour)`` arrays, hour 1-24, in LST.

    The interval ending 00:00 LST belongs to the previous day as hour 24, so a full
    year starts ``Y/1/1 hour 1`` and ends ``Y/12/31 hour 24``.
    """
    _check_utc(grid, "grid")
    lst = to_lst(grid, tz_offset_h)
    if (lst != lst.floor("h")).any():
        raise ValueError("grid is not aligned to whole hours of local standard time")
    hour = lst.hour.to_numpy()
    day_start = (lst - _HOUR).normalize()  # the LST day the interval belongs to
    hour = np.where(hour == 0, 24, hour)
    return (
        day_start.year.to_numpy(),
        day_start.month.to_numpy(),
        day_start.day.to_numpy(),
        hour.astype(int),
    )
