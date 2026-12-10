"""Assemble a typical year from the chosen source months (PLAN §3.6, T22; spec T3, T5).

Input: the hourly history on the LST grid (``HourlyData``, UTC interval-end index) and one
source year per calendar month. Output: 8760 rows on a non-leap template year.

* **Splice.** Month ``m`` is copied from its source year. Feb 29 of a leap source year is
  dropped, so the result always has 8760 rows (spec T5).
* **Smoothing.** Across each of the 12 month boundaries (Dec to Jan included) the 12 hours
  around the boundary (6 before, 6 after) are blended for dry bulb, dew point, wind speed,
  wind direction (through its u/v components) and station pressure. With ``p = 0..11`` and
  ``w = (p + 1) / 13``: ``value = (1 - w) * A + w * B``. ``A`` continues the earlier month's
  source year past the boundary, ``B`` is the later month's source year as it runs up to the
  boundary. Where the earlier month ends (``p < 6``) ``A`` is the spliced value itself, and
  where the later month starts (``p >= 6``) ``B`` is. A continuation that is not available
  (outside the history, e.g. January from the first year or December from the last, or not
  finite) is replaced by the nearest spliced value on that side: ``A`` holds the last hour of
  the earlier month as spliced and ``B`` the first hour of the later month as spliced (for
  wind direction through its u/v components). Only when that held value is itself not finite
  is the row left as spliced. ``Assembled.hold_used`` records whether a hold was applied.
  Solar columns are never touched.
* **Re-derive.** Relative humidity, humidity ratio, wet bulb, enthalpy and horizontal infrared
  are recomputed on the smoothed rows only, from the smoothed dry bulb, dew point and
  pressure. Every other value is copied byte for byte from the source hour.

Smoothed values are flagged ``DERIVED``.
"""

from __future__ import annotations

import calendar
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

from meteoman import psychro
from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData
from meteoman.solar import horizontal_ir
from meteoman.timegrid import lst_grid, to_lst
from meteoman.tmy.method import InsufficientHistory

__all__ = [
    "SMOOTHED_COLUMNS",
    "SMOOTH_HALF_WIDTH_H",
    "TEMPLATE_YEAR",
    "Assembled",
    "assemble",
]

TEMPLATE_YEAR = 2017  # a non-leap year whose Jan 1 is a Sunday, as in TMY3 files
SMOOTH_HALF_WIDTH_H = 6
SMOOTHED_COLUMNS: tuple[str, ...] = (
    v.DRY_BULB,
    v.DEW_POINT,
    v.WIND_SPEED,
    v.WIND_DIR,
    v.PRESSURE,
)
_HOUR = pd.Timedelta(hours=1)
_DAYS = [calendar.monthrange(TEMPLATE_YEAR, m)[1] for m in range(1, 13)]
_DERIVED = np.uint8(Flag.DERIVED)


@dataclass(frozen=True)
class Assembled:
    """The typical year: ``hourly`` (8760 rows on the template year), the source year of every
    row, a mask of the rows that smoothing changed, and whether any smoothed value used the
    nearest-spliced-value hold for an unavailable continuation."""

    hourly: HourlyData
    source_year: np.ndarray
    smoothed: np.ndarray
    hold_used: bool = False


def _hour_starts(index: pd.DatetimeIndex, tz_offset_h: float) -> pd.DatetimeIndex:
    lst = to_lst(index, tz_offset_h) - _HOUR
    if len(lst) > 1 and not (lst[1:] - lst[:-1] == _HOUR).all():
        raise ValueError("history must be a contiguous hourly grid")
    return lst


def _wind_components(speed: np.ndarray, direction: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    rad = np.deg2rad(direction)
    return speed * np.sin(rad), speed * np.cos(rad)


def assemble(
    data: HourlyData,
    tz_offset_h: float,
    chosen: Mapping[int, int],
) -> Assembled:
    """Splice, smooth and re-derive; see the module docstring.

    ``chosen`` maps calendar month (1-12) to its source year.
    """
    if set(chosen) != set(range(1, 13)):
        raise ValueError("chosen must give a source year for each of the 12 months")
    values, flags, qcf = data.values, data.flags, data.qc_failed
    n = len(values)
    hs = _hour_starts(values.index, tz_offset_h)
    first = hs[0]
    cols = list(values.columns)

    def pos(year: int, month: int) -> int:
        """Row of hour 1 of the 1st of ``month``/``year`` in the history (may be out of range)."""
        return int((pd.Timestamp(year=year, month=month, day=1) - first) / _HOUR)

    # --- splice: row numbers in the history of each output row ------------------------------
    rows: list[np.ndarray] = []
    year_of: list[np.ndarray] = []
    month_start = [0]
    for m in range(1, 13):
        y = int(chosen[m])
        start, count = pos(y, m), _DAYS[m - 1] * 24
        if start < 0 or start + count > n:
            raise InsufficientHistory(f"month {m}: source year {y} is not in the history")
        rows.append(np.arange(start, start + count))
        year_of.append(np.full(count, y, dtype=np.int64))
        month_start.append(month_start[-1] + count)
    src = np.concatenate(rows)
    source_year = np.concatenate(year_of)
    n_out = len(src)  # 8760

    out_vals = values.to_numpy(dtype=float)[src].copy()
    out_flags = flags.to_numpy()[src].copy()
    col_ix = {c: i for i, c in enumerate(cols)}
    hist = values.to_numpy(dtype=float)

    # --- smoothing -----------------------------------------------------------------------
    smoothed = np.zeros(n_out, dtype=bool)
    hold_used = False
    half = SMOOTH_HALF_WIDTH_H
    width = 2 * half
    rel = np.arange(width) - half
    weight = (np.arange(width) + 1.0) / (width + 1.0)
    for k in range(12):  # boundary between month k+1 and the following month (Dec -> Jan)
        m_a, m_b = k + 1, (k + 1) % 12 + 1
        y_a, y_b = int(chosen[m_a]), int(chosen[m_b])
        y_after = y_a + 1 if m_a == 12 else y_a
        pa = pos(y_after, m_b)  # boundary row in A's year
        pb = pos(y_b, m_b)  # boundary row in B's year
        out_rows = (month_start[m_b - 1] + rel) % n_out  # Jan: boundary at row 0 (and 8760)
        a_rows, b_rows = pa + rel, pb + rel
        after = rel >= 0
        a_ok = (a_rows >= 0) & (a_rows < n)
        b_ok = (b_rows >= 0) & (b_rows < n)

        def pick(
            col,
            *,
            out_rows=out_rows,
            a_rows=a_rows,
            b_rows=b_rows,
            after=after,
            a_ok=a_ok,
            b_ok=b_ok,
        ):
            """A and B at the 12 hours, the masks of the hours whose continuation is unavailable
            (outside the history or not finite), and the spliced values."""
            j = col_ix[col]
            cur = out_vals[out_rows, j]
            a = np.where(after & a_ok, hist[np.clip(a_rows, 0, n - 1), j], np.nan)
            a = np.where(~after, cur, a)
            b = np.where(~after & b_ok, hist[np.clip(b_rows, 0, n - 1), j], np.nan)
            b = np.where(after, cur, b)
            return a, b, after & ~np.isfinite(a), ~after & ~np.isfinite(b), cur

        def hold(a, b, a_bad, b_bad, cur):
            """Replace an unavailable continuation by the nearest spliced value; ``held`` marks
            the hours where that gave finite values."""
            a = np.where(a_bad, cur[half - 1], a)  # last hour of the earlier month
            b = np.where(b_bad, cur[half], b)  # first hour of the later month
            held = (a_bad | b_bad) & np.isfinite(a) & np.isfinite(b)
            return a, b, held

        new: dict[str, np.ndarray] = {}
        held: dict[str, np.ndarray] = {}
        for col in (v.DRY_BULB, v.DEW_POINT, v.PRESSURE, v.WIND_SPEED):
            if col in col_ix:
                a, b, held[col] = hold(*pick(col))
                new[col] = (1.0 - weight) * a + weight * b
        if v.WIND_DIR in col_ix and v.WIND_SPEED in col_ix:
            # speed and direction are held together: when either continuation is unusable,
            # both come from the same held hour
            sa, sb, sa_bad, sb_bad, cur_s = pick(v.WIND_SPEED)
            da, db, da_bad, db_bad, cur_d = pick(v.WIND_DIR)
            a_bad, b_bad = sa_bad | da_bad, sb_bad | db_bad
            sa, sb, held_s = hold(sa, sb, a_bad, b_bad, cur_s)
            da, db, held_d = hold(da, db, a_bad, b_bad, cur_d)
            held[v.WIND_DIR] = held_s & held_d
            ua, va = _wind_components(sa, da)
            ub, vb = _wind_components(sb, db)
            u = (1.0 - weight) * ua + weight * ub
            vv = (1.0 - weight) * va + weight * vb
            ang = np.rad2deg(np.arctan2(u, vv)) % 360.0
            ang = np.where(ang == 0.0, 360.0, ang)
            calm = np.hypot(u, vv) < 1e-9
            new[v.WIND_DIR] = np.where(calm, 0.0, ang)
        for col, arr in new.items():
            j = col_ix[col]
            ok = np.isfinite(arr)
            if col == v.WIND_DIR:  # also needs a valid blended speed
                ok &= np.isfinite(new.get(v.WIND_SPEED, arr))
            if not ok.any():
                continue
            rr = out_rows[ok]
            hold_used |= bool((held[col] & ok).any())
            out_vals[rr, j] = arr[ok]
            out_flags[rr, j] = _DERIVED
            smoothed[rr] = True

    # --- re-derive on the smoothed rows ----------------------------------------------------
    if smoothed.any() and v.DRY_BULB in col_ix and v.DEW_POINT in col_ix:
        rr = np.flatnonzero(smoothed)
        t = out_vals[rr, col_ix[v.DRY_BULB]]
        dp = np.minimum(out_vals[rr, col_ix[v.DEW_POINT]], t)
        if v.PRESSURE in col_ix:
            p = out_vals[rr, col_ix[v.PRESSURE]]
        else:
            p = np.full(len(rr), np.nan)
        w = np.asarray(psychro.w_from_dew_point(dp, p), dtype=float)
        new_cols = {
            v.REL_HUMIDITY: np.clip(np.asarray(psychro.rh_from_w(t, w, p), dtype=float), 0, 100),
            v.HUMIDITY_RATIO: w,
            v.WET_BULB: np.asarray(psychro.wet_bulb_from_w(t, w, p), dtype=float),
            v.ENTHALPY: np.asarray(psychro.enthalpy(t, w), dtype=float),
        }
        if v.OPAQUE_SKY in col_ix:
            opaque = out_vals[rr, col_ix[v.OPAQUE_SKY]]
            new_cols[v.HORIZ_IR] = np.asarray(horizontal_ir(t, dp, opaque), dtype=float)
        for col, arr in new_cols.items():
            if col not in col_ix:
                continue
            j = col_ix[col]
            ok = np.isfinite(arr)
            out_vals[rr[ok], j] = arr[ok]
            out_flags[rr[ok], j] = _DERIVED

    grid = lst_grid(f"{TEMPLATE_YEAR}-01-01", f"{TEMPLATE_YEAR}-12-31", tz_offset_h)
    hourly = HourlyData(
        values=pd.DataFrame(out_vals, index=grid, columns=cols),
        flags=pd.DataFrame(out_flags.astype(np.uint8), index=grid, columns=flags.columns),
        sources=dict(data.sources),
        qc_failed=pd.DataFrame(qcf.to_numpy()[src], index=grid, columns=qcf.columns),
    )
    return Assembled(hourly=hourly, source_year=source_year, smoothed=smoothed, hold_used=hold_used)
