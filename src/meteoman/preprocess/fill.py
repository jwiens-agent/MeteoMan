"""Gap filling (P5, PLAN §3.4).

Short gaps are interpolated; longer gaps come from a bias-corrected ERA5 series that the
caller supplies on the same hour-ending UTC grid (no network here, T13 owns the adapter).
Only NaN cells are ever written, so ``OBSERVED`` values are never overwritten. Months with
too many non-observed hours are reported as excluded.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
import pandas as pd

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData
from meteoman.timegrid import to_lst

log = logging.getLogger(__name__)

#: Minimum overlapping valid hours (per variable and calendar month) for a bias estimate.
MIN_OVERLAP_HOURS = 240
#: Variables used for the month-exclusion share (PLAN §3.4).
CORE_VARIABLES: tuple[str, ...] = (v.DRY_BULB, v.DEW_POINT, v.WIND_SPEED, v.PRESSURE)

BiasKind = Literal["additive", "ratio", "none"]

#: How each fillable variable is bias-corrected against ERA5.
BIAS_KIND: dict[str, BiasKind] = {
    v.DRY_BULB: "additive",
    v.DEW_POINT: "additive",
    v.PRESSURE: "additive",
    v.WIND_SPEED: "ratio",
    v.WIND_DIR: "none",
    v.TOTAL_SKY: "none",
    v.OPAQUE_SKY: "none",
    v.PRECIP: "none",
}
_LINEAR = (v.DRY_BULB, v.DEW_POINT, v.PRESSURE, v.WIND_SPEED, v.TOTAL_SKY, v.OPAQUE_SKY)


@dataclass(frozen=True)
class BiasModel:
    """Bias of ERA5 against the station for one variable in one calendar month.

    ``additive``: corrected = era5 + value (value = mean(station) - mean(era5)).
    ``ratio``: corrected = era5 * value (value = mean(station) / mean(era5)).
    ``none``: no correction (value is ignored). ``corrected`` is False when the overlap was
    too short (or the ratio undefined), in which case ERA5 is used as is.
    """

    variable: str
    month: int
    kind: BiasKind
    value: float
    n_overlap: int
    corrected: bool

    def apply(self, era5: np.ndarray) -> np.ndarray:
        if not self.corrected or self.kind == "none":
            return era5
        if self.kind == "additive":
            return era5 + self.value
        return np.maximum(era5 * self.value, 0.0)


@dataclass(frozen=True)
class ExcludedMonth:
    year: int
    month: int
    filled_share: float


@dataclass(frozen=True)
class FillWarning:
    code: str
    message: str


@dataclass
class FillStats:
    #: Long frame ``variable, year, month, flag, count`` restricted to INTERPOLATED and
    #: FILLED_REANALYSIS values, taken from the flags of the result.
    counts: pd.DataFrame
    bias_models: dict[tuple[str, int], BiasModel] = field(default_factory=dict)
    excluded_months: list[ExcludedMonth] = field(default_factory=list)
    #: Filled-share per (year, month) over the core variables, for every month present.
    month_shares: dict[tuple[int, int], float] = field(default_factory=dict)
    warnings: list[FillWarning] = field(default_factory=list)

    @property
    def n_interpolated(self) -> int:
        return int(self.counts.loc[self.counts["flag"] == Flag.INTERPOLATED, "count"].sum())

    @property
    def n_reanalysis(self) -> int:
        return int(self.counts.loc[self.counts["flag"] == Flag.FILLED_REANALYSIS, "count"].sum())


def _local_year_month(index: pd.DatetimeIndex, tz_offset_h: float) -> tuple[np.ndarray, np.ndarray]:
    """(year, month) of the hour each interval-end covers, in LST (as ``fill_counts``)."""
    local = to_lst(index, tz_offset_h) - pd.Timedelta(hours=1)
    return local.year.to_numpy(), local.month.to_numpy()


def _gap_runs(isnan: np.ndarray) -> list[tuple[int, int]]:
    """Half-open ``[start, stop)`` index runs of consecutive True values."""
    if not isnan.any():
        return []
    padded = np.concatenate(([False], isnan, [False])).astype(np.int8)
    edges = np.flatnonzero(np.diff(padded))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist(), strict=True))


def _interpolate_direction(
    direction: np.ndarray, speed: np.ndarray, runs: list[tuple[int, int]]
) -> dict[int, float]:
    """Interpolate wind direction through u/v components; returns ``{index: degrees}``."""
    rad = np.deg2rad(direction)
    mag = np.where(np.isnan(speed), 1.0, speed)
    u = -mag * np.sin(rad)
    w = -mag * np.cos(rad)
    out: dict[int, float] = {}
    for start, stop in runs:
        for k in range(start, stop):
            frac = (k - (start - 1)) / (stop - (start - 1))
            uk = u[start - 1] + frac * (u[stop] - u[start - 1])
            wk = w[start - 1] + frac * (w[stop] - w[start - 1])
            if np.hypot(uk, wk) < 1e-9:
                deg = 0.0
            else:
                deg = float(np.degrees(np.arctan2(-uk, -wk)) % 360.0)
                if deg >= 360.0 - 1e-9:
                    deg = 0.0
            out[k] = deg
    return out


def _bias_models(
    data: HourlyData, era5: pd.DataFrame, months: np.ndarray, min_overlap: int
) -> dict[tuple[str, int], BiasModel]:
    models: dict[tuple[str, int], BiasModel] = {}
    for col, kind in BIAS_KIND.items():
        if col not in data.values.columns or col not in era5.columns:
            continue
        stn = data.values[col].to_numpy(dtype=float)
        ref = era5[col].to_numpy(dtype=float)
        obs = (data.flags[col].to_numpy() == Flag.OBSERVED) & np.isfinite(stn) & np.isfinite(ref)
        for month in range(1, 13):
            sel = obs & (months == month)
            n = int(sel.sum())
            value, ok = 0.0, False
            if kind != "none" and n >= min_overlap:
                if kind == "additive":
                    value, ok = float(stn[sel].mean() - ref[sel].mean()), True
                else:
                    denom = float(ref[sel].mean())
                    if denom > 0:
                        value, ok = float(stn[sel].mean()) / denom, True
            models[(col, month)] = BiasModel(col, month, kind, value, n, ok)
    return models


def fill_gaps(
    data: HourlyData,
    era5: pd.DataFrame | None,
    tz_offset_h: float,
    *,
    short_gap_hours: int = 6,
    max_fill_share: float = 0.20,
    min_overlap_hours: int = MIN_OVERLAP_HOURS,
) -> tuple[HourlyData, FillStats]:
    """Fill NaN gaps in ``data`` and report excluded months.

    Per variable, a run of NaN of at most ``short_gap_hours`` with valid values on both sides
    is interpolated (flag ``INTERPOLATED``; wind direction through u/v, precipitation 0).
    Every other NaN with an ERA5 value is filled from ``era5`` (same hour-ending UTC index
    convention; reindexed to ``data``), bias-corrected per variable and calendar month
    (flag ``FILLED_REANALYSIS``). Remaining NaN stay ``MISSING``. The input is not modified.
    """
    idx = data.values.index
    values = data.values.copy()
    flags = data.flags.copy()
    stats = FillStats(counts=pd.DataFrame())
    years, months = _local_year_month(idx, tz_offset_h)

    ref: pd.DataFrame | None = None
    if era5 is not None:
        if not isinstance(era5.index, pd.DatetimeIndex) or str(era5.index.tz) != "UTC":
            raise ValueError("era5 must have a UTC tz-aware DatetimeIndex")
        ref = era5.reindex(idx)
        stats.bias_models = _bias_models(data, ref, months, min_overlap_hours)

    # Pass 1: short gaps.
    fillable = [c for c in BIAS_KIND if c in values.columns]
    filled_speed = (
        values[v.WIND_SPEED].to_numpy(dtype=float).copy() if v.WIND_SPEED in values else None
    )
    interp: dict[str, dict[int, float]] = {}
    for col in fillable:
        arr = values[col].to_numpy(dtype=float)
        runs = [
            (a, b)
            for a, b in _gap_runs(np.isnan(arr))
            if b - a <= short_gap_hours and a > 0 and b < len(arr)
        ]
        if col in _LINEAR:
            res: dict[int, float] = {}
            for a, b in runs:
                lo, hi = arr[a - 1], arr[b]
                for k in range(a, b):
                    res[k] = lo + (k - (a - 1)) / (b - (a - 1)) * (hi - lo)
            interp[col] = res
            if col == v.WIND_SPEED and filled_speed is not None:
                for k, val in res.items():
                    filled_speed[k] = val
        elif col == v.PRECIP:
            interp[col] = {k: 0.0 for a, b in runs for k in range(a, b)}
        else:
            interp[col] = {}  # wind direction handled below, needs interpolated speed
    if v.WIND_DIR in values.columns:
        arr = values[v.WIND_DIR].to_numpy(dtype=float)
        runs = [
            (a, b)
            for a, b in _gap_runs(np.isnan(arr))
            if b - a <= short_gap_hours and a > 0 and b < len(arr)
        ]
        speed = filled_speed if filled_speed is not None else np.full(len(arr), np.nan)
        interp[v.WIND_DIR] = _interpolate_direction(arr, speed, runs)
    for col, res in interp.items():
        if not res:
            continue
        pos = np.fromiter(res.keys(), dtype=int)
        values.iloc[pos, values.columns.get_loc(col)] = np.fromiter(res.values(), dtype=float)
        flags.iloc[pos, flags.columns.get_loc(col)] = np.uint8(Flag.INTERPOLATED)

    # Pass 2: remaining gaps from ERA5.
    if ref is not None:
        used_uncorrected: dict[str, set[int]] = {}
        for col in fillable:
            if col not in ref.columns:
                continue
            cur = values[col].to_numpy(dtype=float)
            src = ref[col].to_numpy(dtype=float)
            todo = np.isnan(cur) & np.isfinite(src)
            if not todo.any():
                continue
            out = cur.copy()
            for month in np.unique(months[todo]):
                sel = todo & (months == month)
                model = stats.bias_models.get(
                    (col, int(month)), BiasModel(col, int(month), BIAS_KIND[col], 0.0, 0, False)
                )
                out[sel] = model.apply(src[sel])
                if model.kind != "none" and not model.corrected:
                    used_uncorrected.setdefault(col, set()).add(int(month))
            # A non-finite model result (e.g. an overflowing ratio) stays missing.
            pos = np.flatnonzero(todo & np.isfinite(out))
            if pos.size == 0:
                continue
            values.iloc[pos, values.columns.get_loc(col)] = out[pos]
            flags.iloc[pos, flags.columns.get_loc(col)] = np.uint8(Flag.FILLED_REANALYSIS)
        for col, ms in sorted(used_uncorrected.items()):
            msg = (
                f"{col}: fewer than {min_overlap_hours} overlapping hours (or undefined ratio) "
                f"in calendar month(s) {sorted(ms)}; ERA5 used without bias correction"
            )
            log.warning(msg)
            stats.warnings.append(FillWarning("FILL_UNCORRECTED_REANALYSIS", msg))

    result = HourlyData(
        values=values, flags=flags, sources=dict(data.sources), qc_failed=data.qc_failed.copy()
    )

    counts = result.fill_counts(tz_offset_h)
    stats.counts = counts[
        counts["flag"].isin([int(Flag.INTERPOLATED), int(Flag.FILLED_REANALYSIS)])
    ]
    stats.counts = stats.counts.reset_index(drop=True)

    # Month exclusion over the core variables.
    # An absent core column counts as non-observed for every hour (denominator 4 x hours).
    present = [c for c in CORE_VARIABLES if c in flags.columns]
    n_core = len(CORE_VARIABLES)
    non_obs = n_core - (flags[present].to_numpy() == Flag.OBSERVED).sum(axis=1)
    frame = pd.DataFrame({"year": years, "month": months, "non_obs": non_obs, "n": n_core})
    agg = frame.groupby(["year", "month"]).agg(non_obs=("non_obs", "sum"), n=("n", "sum"))
    for (year, month), row in agg.iterrows():
        share = float(row["non_obs"] / row["n"])
        stats.month_shares[(int(year), int(month))] = share
        if share > max_fill_share:
            stats.excluded_months.append(ExcludedMonth(int(year), int(month), share))
    for em in stats.excluded_months:
        msg = f"{em.year}-{em.month:02d}: {em.filled_share:.1%} of core hours not observed"
        stats.warnings.append(FillWarning("MONTH_EXCLUDED", msg))
    return result, stats
