"""Design-day statistics (PLAN §3.7, SPEC §4.5 D2, D3, D7).

Statistics only: monthly percentiles of dry bulb and enthalpy, the coincident
means with band widening, the prevailing coincident wind direction (PCWD), the
typical daily range, and the CSV export. Building design days is T24's job.

Conventions
-----------
* Months and days are local standard time (LST) calendar months/days. An hour
  belongs to the interval it covers, so hour 24 of the last day of a month counts
  in that month (same rule as ``HourlyData.fill_counts``).
* Heating rows carry the *level* as the percentile (99.6, 99.0), as in the
  design-day names; the quantile is ``(100 - p) / 100`` of the pooled hours.
  Cooling rows carry the exceedance percentage (0.4, 1.0, 2.0); the quantile is
  ``1 - p / 100``. Both use ``numpy.quantile(..., method="linear")``.
* Enthalpy is a plain number in J/kg dry air; negative values are kept.
* Dry bulb, dew point, wind speed and station pressure (the core variables) must
  all be eligible and finite for an hour to be used. Wet bulb and enthalpy are
  computed here with :mod:`meteoman.psychro` from those, not read from the frame.
* For an enthalpy row the "exceedance hours" of the daily range are the hours
  with enthalpy >= h_p (cooling) or <= h_p (heating); the range is still of dry
  bulb.
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

from meteoman import psychro
from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData

__all__ = [
    "CSV_COLUMNS",
    "DEFAULT_COOLING_PERCENTILES",
    "DEFAULT_HEATING_PERCENTILES",
    "OBSERVED_ONLY",
    "DesignStats",
    "DesignStatsRow",
    "Eligibility",
    "compute_design_stats",
    "flags_eligibility",
]

#: Exact CSV header (PLAN §3.7).
CSV_COLUMNS: tuple[str, ...] = (
    "month",
    "type",
    "metric",
    "percentile",
    "value",
    "coincident_db_c",
    "coincident_wb_c",
    "coincident_dp_c",
    "coincident_h_j_kg",
    "wind_speed_ms",
    "wind_dir_deg",
    "daily_range_k",
    "band",
    "n_coincident_hours",
    "n_hours",
    "n_years",
    "years",
    "excluded_months",
)

DEFAULT_COOLING_PERCENTILES: tuple[float, ...] = (0.4, 1.0, 2.0)
DEFAULT_HEATING_PERCENTILES: tuple[float, ...] = (99.6, 99.0)

#: Core variables that must be eligible (and finite) for an hour to be used (§3.4).
CORE_VARIABLES: tuple[str, ...] = (v.DRY_BULB, v.DEW_POINT, v.WIND_SPEED, v.PRESSURE)

BAND_DB_K = 0.5
BAND_ENTHALPY_J_KG = 1000.0
MIN_COINCIDENT_HOURS = 10
MAX_BAND_DOUBLINGS = 4
MIN_DAY_HOURS = 20
CALM_SPEED_MS = 0.5

#: An eligibility rule maps the data to a boolean frame (same index/columns as
#: ``values``): True where that value may be used. An hour is used only if every
#: core variable is eligible.
Eligibility = Callable[[HourlyData], pd.DataFrame]


def flags_eligibility(accepted: Collection[int]) -> Eligibility:
    """Rule accepting values whose provenance flag is in ``accepted``."""
    codes = frozenset(int(f) for f in accepted)

    def rule(data: HourlyData) -> pd.DataFrame:
        return data.flags.isin(codes)

    return rule


#: Default (D23): observed values only.
OBSERVED_ONLY: Eligibility = flags_eligibility({Flag.OBSERVED})


@dataclass(frozen=True)
class DesignStatsRow:
    """One CSV row: month x type x metric x percentile."""

    month: int
    type: Literal["cooling", "heating"]
    metric: Literal["DB", "Enthalpy"]
    percentile: float
    value: float  # degC for DB, J/kg for Enthalpy
    coincident_db_c: float
    coincident_wb_c: float
    coincident_dp_c: float
    coincident_h_j_kg: float
    wind_speed_ms: float
    wind_dir_deg: float  # PCWD (10 degree sector, north = 360); NaN if none
    daily_range_k: float  # NaN if no qualifying day
    band: float  # final band half-width (K for DB, J/kg for Enthalpy)
    n_coincident_hours: int
    n_hours: int
    n_years: int
    years: tuple[int, ...]
    excluded_months: tuple[tuple[int, int], ...]  # (year, month) excluded for this month
    band_widenings: int = 0  # not a CSV column; derivable from ``band``

    @property
    def band_widened(self) -> bool:
        return self.band_widenings > 0


def _fmt(x: float) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return ""
    return repr(float(x))


@dataclass
class DesignStats:
    rows: list[DesignStatsRow] = field(default_factory=list)

    def __iter__(self):
        return iter(self.rows)

    def __len__(self) -> int:
        return len(self.rows)

    def select(self, **where) -> list[DesignStatsRow]:
        """Rows whose attributes equal the given values, e.g. ``select(month=7)``."""
        return [r for r in self.rows if all(getattr(r, k) == val for k, val in where.items())]

    def to_csv(self, path: str | Path | None = None) -> str:
        """CSV text with exactly :data:`CSV_COLUMNS` (``\\n`` line ends). NaN is empty.

        ``years`` and ``excluded_months`` are ``;``-joined (``2019;2021`` and
        ``2020-07;2021-07``). Written to ``path`` too when given.
        """
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(CSV_COLUMNS)
        for r in self.rows:
            w.writerow(
                [
                    r.month,
                    r.type,
                    r.metric,
                    _fmt(r.percentile),
                    _fmt(r.value),
                    _fmt(r.coincident_db_c),
                    _fmt(r.coincident_wb_c),
                    _fmt(r.coincident_dp_c),
                    _fmt(r.coincident_h_j_kg),
                    _fmt(r.wind_speed_ms),
                    _fmt(r.wind_dir_deg),
                    _fmt(r.daily_range_k),
                    _fmt(r.band),
                    r.n_coincident_hours,
                    r.n_hours,
                    r.n_years,
                    ";".join(str(y) for y in r.years),
                    ";".join(f"{y:04d}-{m:02d}" for y, m in r.excluded_months),
                ]
            )
        text = buf.getvalue()
        if path is not None:
            Path(path).write_text(text, encoding="utf-8", newline="")
        return text


def pcwd(directions: np.ndarray, speeds: np.ndarray) -> float:
    """Prevailing coincident wind direction: modal 10 degree sector (ASHRAE PCWD).

    Only hours with speed > 0.5 m/s count. Sectors are centred on multiples of 10
    (sector k covers 10k-5 <= d < 10k+5); the result is the sector centre, with
    north reported as 360 (0 means calm in EPW). Ties go to the lowest sector
    (north first). NaN when no hour qualifies. Wind direction is eligible on its own
    flag, and an hour whose direction is ineligible still counts for all other statistics.
    """
    d = np.asarray(directions, dtype=float)
    s = np.asarray(speeds, dtype=float)
    ok = (s > CALM_SPEED_MS) & np.isfinite(d)
    if not ok.any():
        return float("nan")
    sector = np.floor((d[ok] % 360.0 + 5.0) / 10.0).astype(int) % 36
    k = int(np.argmax(np.bincount(sector, minlength=36)))
    return float(360 if k == 0 else 10 * k)


def _quantile_level(kind: str, percentile: float) -> float:
    q = 1.0 - percentile / 100.0 if kind == "cooling" else (100.0 - percentile) / 100.0
    return round(q, 12)


def _hour_table(
    data: HourlyData,
    tz_offset_h: float,
    eligibility: Eligibility,
) -> pd.DataFrame:
    """Eligible hours with LST year/month/day and the derived psychrometrics."""
    missing = [c for c in CORE_VARIABLES if c not in data.values.columns]
    if missing:
        raise ValueError(f"data lacks core variables: {', '.join(missing)}")
    vals = data.values[list(CORE_VARIABLES)].astype(float)
    ok_mask = eligibility(data)
    if not ok_mask.index.equals(data.values.index):
        raise ValueError("eligibility rule must return a frame indexed like data.values")
    ok = ok_mask[list(CORE_VARIABLES)].to_numpy(dtype=bool).all(axis=1)
    ok &= np.isfinite(vals.to_numpy()).all(axis=1)
    cols = {c: vals[c].to_numpy()[ok] for c in CORE_VARIABLES}
    # Direction votes only on its own eligibility flag; the hour itself stays in the pool.
    if v.WIND_DIR in data.values.columns and v.WIND_DIR in ok_mask.columns:
        wd_all = data.values[v.WIND_DIR].to_numpy(dtype=float)
        wd_ok = ok_mask[v.WIND_DIR].to_numpy(dtype=bool)
        wdir = np.where(wd_ok, wd_all, np.nan)[ok]
    else:
        wdir = np.full(int(ok.sum()), np.nan)
    # The hour covered by an interval ending at t: local time of (t - 1 h).
    idx = data.values.index[ok]
    local = idx.tz_convert("UTC").tz_localize(None) + pd.to_timedelta(tz_offset_h - 1.0, unit="h")
    w = psychro.w_from_dew_point(cols[v.DEW_POINT], cols[v.PRESSURE])
    return pd.DataFrame(
        {
            "year": local.year.to_numpy(),
            "month": local.month.to_numpy(),
            "day_key": local.normalize().to_numpy(),
            "db": cols[v.DRY_BULB],
            "dp": cols[v.DEW_POINT],
            "ws": cols[v.WIND_SPEED],
            "wd": wdir,
            "p": cols[v.PRESSURE],
            "w": w,
            "h": psychro.enthalpy(cols[v.DRY_BULB], w),
        }
    )


def _coincident(hours: pd.DataFrame, metric: str, value: float):
    """Hours within the (widening) band of ``value``. Returns (subset, band, widenings)."""
    col = "db" if metric == "DB" else "h"
    band = BAND_DB_K if metric == "DB" else BAND_ENTHALPY_J_KG
    x = hours[col].to_numpy()
    widenings = 0
    while True:
        sel = np.abs(x - value) <= band
        if sel.sum() >= MIN_COINCIDENT_HOURS or widenings >= MAX_BAND_DOUBLINGS:
            return hours[sel], band, widenings
        band *= 2.0
        widenings += 1


def _daily_range(hours: pd.DataFrame, metric: str, kind: str, value: float) -> float:
    col = "db" if metric == "DB" else "h"
    exceed = hours[col] >= value if kind == "cooling" else hours[col] <= value
    days = hours.loc[exceed, "day_key"].unique()
    if len(days) == 0:
        return float("nan")
    g = hours.groupby("day_key")["db"].agg(["max", "min", "count"])
    g = g.loc[g.index.isin(days) & (g["count"] >= MIN_DAY_HOURS)]
    if g.empty:
        return float("nan")
    return float((g["max"] - g["min"]).mean())


def compute_design_stats(
    data: HourlyData,
    tz_offset_h: float,
    *,
    cooling_percentiles: Iterable[float] = DEFAULT_COOLING_PERCENTILES,
    heating_percentiles: Iterable[float] = DEFAULT_HEATING_PERCENTILES,
    eligibility: Eligibility | Collection[int] = OBSERVED_ONLY,
    excluded_months: Iterable[tuple[int, int]] = (),
    years: Iterable[int] | None = None,
    months: Iterable[int] = range(1, 13),
) -> DesignStats:
    """Monthly design-day statistics from hourly history.

    ``tz_offset_h`` is the site's standard-time offset (``Site.tz_offset_h``).
    ``eligibility`` is a rule (see :data:`Eligibility`) or a collection of
    accepted flags; the default is observed values only (D23). ``excluded_months``
    are ``(year, month)`` pairs whose hours are dropped (e.g. months with too much
    filling); ``years`` restricts the years pooled (default: all in the data).
    Cooling percentiles are exceedance percentages, heating percentiles are
    levels (99.6 means the 0.4 % coldest value). Months with no eligible hours
    produce no rows. Wind direction is eligible on its own flag, and an hour whose
    direction is ineligible still counts for all other statistics.
    """
    rule: Eligibility = (
        eligibility if callable(eligibility) else flags_eligibility(eligibility)  # type: ignore[arg-type]
    )
    cooling = tuple(float(p) for p in cooling_percentiles)
    heating = tuple(float(p) for p in heating_percentiles)
    excluded = sorted({(int(y), int(m)) for y, m in excluded_months})
    table = _hour_table(data, tz_offset_h, rule)
    if years is not None:
        table = table[table["year"].isin(set(int(y) for y in years))]
    if excluded:
        ex = pd.MultiIndex.from_tuples(excluded, names=["year", "month"])
        key = pd.MultiIndex.from_arrays([table["year"], table["month"]])
        table = table[~key.isin(ex)]

    rows: list[DesignStatsRow] = []
    for month in sorted(int(m) for m in months):
        hours = table[table["month"] == month].reset_index(drop=True)
        if hours.empty:
            continue
        yrs = tuple(sorted(int(y) for y in hours["year"].unique()))
        ex_here = tuple((y, m) for y, m in excluded if m == month)
        for kind, pcts in (("cooling", cooling), ("heating", heating)):
            for metric in ("DB", "Enthalpy"):
                x = hours["db" if metric == "DB" else "h"].to_numpy()
                for p in pcts:
                    value = float(np.quantile(x, _quantile_level(kind, p), method="linear"))
                    co, band, widenings = _coincident(hours, metric, value)
                    n_co = len(co)
                    if n_co:
                        mean = co[["db", "dp", "ws", "h"]].mean()
                        wb = float(
                            np.mean(
                                psychro.wet_bulb_from_w(
                                    co["db"].to_numpy(), co["w"].to_numpy(), co["p"].to_numpy()
                                )
                            )
                        )
                        db_m, dp_m, ws_m, h_m = (
                            float(mean["db"]),
                            float(mean["dp"]),
                            float(mean["ws"]),
                            float(mean["h"]),
                        )
                        wd = pcwd(co["wd"].to_numpy(), co["ws"].to_numpy())
                    else:
                        wb = db_m = dp_m = ws_m = h_m = wd = float("nan")
                    rows.append(
                        DesignStatsRow(
                            month=month,
                            type=kind,  # type: ignore[arg-type]
                            metric=metric,  # type: ignore[arg-type]
                            percentile=p,
                            value=value,
                            coincident_db_c=db_m,
                            coincident_wb_c=wb,
                            coincident_dp_c=dp_m,
                            coincident_h_j_kg=h_m,
                            wind_speed_ms=ws_m,
                            wind_dir_deg=wd,
                            daily_range_k=_daily_range(hours, metric, kind, value),
                            band=band,
                            n_coincident_hours=n_co,
                            n_hours=len(hours),
                            n_years=len(yrs),
                            years=yrs,
                            excluded_months=ex_here,
                            band_widenings=widenings,
                        )
                    )
    return DesignStats(rows)
