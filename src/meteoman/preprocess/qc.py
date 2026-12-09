"""Quality control (PLAN 3.3, P4, T15).

Each failed value becomes NaN, is flagged ``MISSING`` and ``qc_failed`` and is counted per
variable, local-standard-time (year, month) and check. A value failing several checks is
counted once, under the first check in the order range, step, stuck, consistency.
Checks 2 to 4 see the data after the range check, so a range failure never feeds a
neighbour comparison; they are evaluated independently of each other.

Interpretation choices where 3.3 is silent (all documented in the task's OWNER_GUIDE):

* Step: a value fails when it differs from BOTH neighbours by more than the limit in the
  same direction (a spike). A sustained jump or a steep monotonic ramp does not flag the
  middle hour, and a value with a missing neighbour cannot be compared, so it passes.
* Stuck: runs of at least ``stuck_hours`` consecutive non-null, exactly equal values
  (stuck means exactly equal; calm wind, speed exactly 0, is excluded). Every hour of the
  run fails.
* Consistency: DP above DB by more than the band fails; DP within (DB, DB + band] is set to
  DB, stays observed and is counted under ``consistency_corrected`` (not as a failure).
  Provenance is unchanged after a correction (the value keeps its observed flag). The
  consistency check compares only pairs of values that survived the range, step and stuck
  checks.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.solar.position import interval_sun
from meteoman.timegrid import to_lst

__all__ = ["CHECKS", "QcConfig", "QcStats", "qc"]

# Absorbs binary rounding (e.g. 31.7 + 0.5 - 31.7 > 0.5 in floats), so that the inclusive
# DB + band endpoint holds for decimal-resolution inputs.
_BAND_TOL_K = 1e-9

#: Check names as they appear in ``QcStats.counts``.
CHECKS: tuple[str, ...] = ("range", "step", "stuck", "consistency", "consistency_corrected")
_FAIL_CHECKS = ("range", "step", "stuck", "consistency")


@dataclass(frozen=True)
class QcConfig:
    """All QC thresholds, defaults from PLAN 3.3."""

    dry_bulb_range_c: tuple[float, float] = (-90.0, 60.0)
    dew_point_range_c: tuple[float, float] = (-90.0, 35.0)
    pressure_range_pa: tuple[float, float] = (30_000.0, 110_000.0)
    wind_speed_range_ms: tuple[float, float] = (0.0, 60.0)
    wind_dir_range_deg: tuple[float, float] = (0.0, 360.0)
    sky_cover_range_tenths: tuple[float, float] = (0.0, 10.0)
    #: GHI upper limit = factor * extraterrestrial horizontal + margin.
    ghi_etr_factor: float = 1.1
    ghi_margin_wm2: float = 50.0
    step_dry_bulb_k: float = 10.0
    step_dew_point_k: float = 10.0
    step_pressure_pa: float = 1_000.0
    stuck_hours: int = 12
    #: Wind speed values equal to this are never "stuck" (calm spells are real).
    stuck_excluded_wind_speed: float = 0.0
    dp_correction_band_k: float = 0.5

    def __post_init__(self) -> None:
        if self.stuck_hours < 2:
            raise ValueError("stuck_hours must be at least 2")
        if not math.isfinite(self.dp_correction_band_k) or self.dp_correction_band_k < 0.0:
            raise ValueError("dp_correction_band_k must be finite and >= 0")


@dataclass
class QcStats:
    #: Long frame ``variable, year, month, check, count`` (LST year and month, as
    #: ``HourlyData.fill_counts``), only combinations that occur, sorted by those keys.
    counts: pd.DataFrame

    def total(self, check: str | None = None, variable: str | None = None) -> int:
        c = self.counts
        if check is not None:
            c = c[c["check"] == check]
        if variable is not None:
            c = c[c["variable"] == variable]
        return int(c["count"].sum())

    @property
    def n_failed(self) -> int:
        """Values set to NaN (corrections excluded)."""
        return int(self.counts.loc[self.counts["check"].isin(_FAIL_CHECKS), "count"].sum())

    @property
    def n_corrected(self) -> int:
        return self.total("consistency_corrected")


def _run_mask(equal_prev: np.ndarray, valid: np.ndarray, min_len: int) -> np.ndarray:
    """True for every element of a run of >= ``min_len`` valid, mutually equal values."""
    n = len(valid)
    out = np.zeros(n, dtype=bool)
    start = 0
    for i in range(1, n + 1):
        if i == n or not (valid[i] and valid[i - 1] and equal_prev[i]):
            if valid[start] and i - start >= min_len:
                out[start:i] = True
            start = i
    return out


def _stuck(x: np.ndarray, cfg: QcConfig, exclude: float | None) -> np.ndarray:
    if len(x) == 0:
        return np.zeros(0, dtype=bool)
    valid = ~np.isnan(x)
    equal_prev = np.zeros(len(x), dtype=bool)
    with np.errstate(invalid="ignore"):
        equal_prev[1:] = x[1:] == x[:-1]
    mask = _run_mask(equal_prev, valid, cfg.stuck_hours)
    if exclude is not None:
        with np.errstate(invalid="ignore"):
            mask &= ~(x == exclude)
    return mask


def _spike(x: np.ndarray, limit: float) -> np.ndarray:
    """Values more than ``limit`` above both neighbours or below both neighbours."""
    out = np.zeros(len(x), dtype=bool)
    if len(x) < 3:
        return out
    d_prev = x[1:-1] - x[:-2]
    d_next = x[1:-1] - x[2:]
    with np.errstate(invalid="ignore"):
        out[1:-1] = ((d_prev > limit) & (d_next > limit)) | ((d_prev < -limit) & (d_next < -limit))
    return out


def qc(
    data: HourlyData,
    site: Site,
    config: QcConfig | None = None,
) -> tuple[HourlyData, QcStats]:
    """Apply the 3.3 checks; return cleaned data (input is not modified) and statistics."""
    cfg = config or QcConfig()
    values = data.values.copy()
    flags = data.flags.copy()
    failed = data.qc_failed.copy()
    idx = values.index
    cols = set(values.columns)

    local = to_lst(idx, site.tz_offset_h) - pd.Timedelta(hours=1)
    years, months = local.year.to_numpy(), local.month.to_numpy()

    hits: dict[tuple[str, str], np.ndarray] = {}  # (variable, check) -> bool mask
    claimed: dict[str, np.ndarray] = {}

    def record(col: str, check: str, mask: np.ndarray) -> None:
        taken = claimed.setdefault(col, np.zeros(len(idx), dtype=bool))
        mask = mask & ~taken
        taken |= mask
        if mask.any():
            hits[(col, check)] = mask

    ranges: dict[str, tuple[float, float]] = {
        v.DRY_BULB: cfg.dry_bulb_range_c,
        v.DEW_POINT: cfg.dew_point_range_c,
        v.PRESSURE: cfg.pressure_range_pa,
        v.WIND_SPEED: cfg.wind_speed_range_ms,
        v.WIND_DIR: cfg.wind_dir_range_deg,
        v.TOTAL_SKY: cfg.sky_cover_range_tenths,
        v.OPAQUE_SKY: cfg.sky_cover_range_tenths,
    }
    arrays = {c: values[c].to_numpy(dtype=float) for c in cols}

    # 1. range
    upper: dict[str, np.ndarray] = {}
    if (v.GHI in cols or v.DNI in cols) and len(idx):
        sun = interval_sun(idx, site.lat, site.lon, site.elevation_m)
        upper[v.GHI] = cfg.ghi_etr_factor * sun["etr_horiz"].to_numpy() + cfg.ghi_margin_wm2
        upper[v.DNI] = sun["etr_dni"].to_numpy()
    for col in values.columns:
        x = arrays[col]
        lo_hi = ranges.get(col)
        with np.errstate(invalid="ignore"):
            if lo_hi is not None:
                bad = (x < lo_hi[0]) | (x > lo_hi[1])
            elif col in upper:
                bad = (x < 0.0) | (x > upper[col])
            else:
                continue
        record(col, "range", bad)
    # Later checks see range-cleaned data.
    clean = {c: arrays[c].copy() for c in cols}
    for (col, check), m in hits.items():
        if check == "range":
            clean[col][m] = np.nan

    # 2. step (spike vs both neighbours)
    for col, limit in (
        (v.DRY_BULB, cfg.step_dry_bulb_k),
        (v.DEW_POINT, cfg.step_dew_point_k),
        (v.PRESSURE, cfg.step_pressure_pa),
    ):
        if col in cols:
            record(col, "step", _spike(clean[col], limit))

    # 3. stuck
    for col in (v.DRY_BULB, v.DEW_POINT, v.WIND_SPEED):
        if col in cols:
            excl = cfg.stuck_excluded_wind_speed if col == v.WIND_SPEED else None
            record(col, "stuck", _stuck(clean[col], cfg, excl))

    # 4. consistency (on values that survived checks 1-3)
    if v.DRY_BULB in cols and v.DEW_POINT in cols:
        db = clean[v.DRY_BULB].copy()
        dp = clean[v.DEW_POINT].copy()
        db[claimed[v.DRY_BULB]] = np.nan
        dp[claimed[v.DEW_POINT]] = np.nan
        diff = dp - db
        with np.errstate(invalid="ignore"):
            above = diff > cfg.dp_correction_band_k + _BAND_TOL_K
            corrected = (diff > 0.0) & ~above
        record(v.DEW_POINT, "consistency", above)
        if corrected.any():
            hits[(v.DEW_POINT, "consistency_corrected")] = corrected
            values.loc[corrected, v.DEW_POINT] = db[corrected]

    # apply failures
    for col, mask in claimed.items():
        if mask.any():
            values.loc[mask, col] = np.nan
            flags.loc[mask, col] = np.uint8(Flag.MISSING)
            failed.loc[mask, col] = True

    rows = []
    for (col, check), mask in hits.items():
        frame = pd.DataFrame({"year": years[mask], "month": months[mask]})
        for (y, m), n in frame.groupby(["year", "month"]).size().items():
            rows.append((col, int(y), int(m), check, int(n)))
    counts = pd.DataFrame(rows, columns=["variable", "year", "month", "check", "count"])
    counts = counts.astype({"year": "int64", "month": "int64", "count": "int64"})
    counts = counts.sort_values(["variable", "year", "month", "check"], ignore_index=True)

    out = HourlyData(values=values, flags=flags, sources=dict(data.sources), qc_failed=failed)
    return out, QcStats(counts=counts)
