"""Build an :class:`EpwFile` from the pipeline's :class:`HourlyData` (PLAN D3, D4, D15)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.epw import fields as f
from meteoman.epw.model import (
    DataPeriod,
    EpwFile,
    EpwHeader,
    EpwLocation,
    GroundTemperatureLayer,
    weekday_name,
)
from meteoman.timegrid import to_lst


def local_fields(index: pd.DatetimeIndex, tz_offset_h: float) -> pd.DataFrame:
    """EPW year, month, day, hour (1-24) of each interval-end instant (PLAN D3).

    Hour ``h`` of day ``d`` is the interval ending at ``d h:00`` local standard time, so the
    interval END minus one hour gives the (date, hour-1) the row belongs to.

    Private stand-in for ``timegrid.epw_fields`` (T4, not yet merged); to be replaced by it.
    """
    local = to_lst(index, tz_offset_h) - pd.Timedelta(hours=1)
    return pd.DataFrame(
        {
            f.YEAR: local.year.to_numpy(),
            f.MONTH: local.month.to_numpy(),
            f.DAY: local.day.to_numpy(),
            f.HOUR: local.hour.to_numpy() + 1,
        },
        index=index,
    )


def _pair_tables() -> dict[str, np.ndarray]:
    tables = {}
    for group in ("met", "rad", "ill"):
        t = np.full(256, "", dtype="<U2")
        for code in Flag:
            t[int(code)] = f.flag_pair(group, int(code))  # type: ignore[arg-type]
        tables[group] = t
    return tables


def build_flags(hourly: HourlyData) -> pd.Series:
    """The 44-character Data Source and Uncertainty Flags string of every row.

    A value that is NaN, or whose flag is ``MISSING``, is written ``?9`` whatever its flag says.
    A column MeteoMan does not have (or that is not in ``hourly``) is ``?9`` throughout.
    """
    tables = _pair_tables()
    n = len(hourly.values)
    pieces: list[np.ndarray] = []
    for group, col in f.FLAG_LAYOUT:
        if col is None or col not in hourly.values.columns:
            pieces.append(np.full(n, f.MISSING_PAIR, dtype="<U2"))
            continue
        codes = hourly.flags[col].to_numpy().astype(np.int64)
        pair = tables[group][np.clip(codes, 0, 255)]
        unknown = pair == ""
        if unknown.any():
            raise ValueError(f"unknown flag code {int(codes[unknown][0])} in column {col}")
        missing = np.isnan(hourly.values[col].to_numpy(dtype=float))
        pair = np.where(missing, f.MISSING_PAIR, pair)
        pieces.append(pair)
    joined = pieces[0].astype(object)
    for p in pieces[1:]:
        joined = joined + p.astype(object)
    return pd.Series(joined, index=hourly.values.index, dtype=object)


def derive_data_period(rows: pd.DataFrame, name: str = "Data") -> DataPeriod:
    """The data period spanned by ``rows`` (year/month/day columns): real start, end, weekday."""
    first, last = rows.iloc[0], rows.iloc[-1]
    y, m, d = int(first[f.YEAR]), int(first[f.MONTH]), int(first[f.DAY])
    return DataPeriod(
        start=(m, d),
        end=(int(last[f.MONTH]), int(last[f.DAY])),
        start_weekday=weekday_name(y, m, d),
        name=name,
    )


def from_hourly(
    site: Site,
    hourly: HourlyData,
    comments: tuple[str, str] = ("", ""),
    data_periods: Sequence[DataPeriod] | None = None,
    leap: bool | None = None,
    *,
    ground_temperatures: Sequence[GroundTemperatureLayer] = (),
    design_conditions_raw: str = "0",
    typical_extreme_raw: str = "0",
) -> EpwFile:
    """Assemble an EPW from hourly data on the site's LST grid.

    ``data_periods`` defaults to one period with the real first and last date and the weekday of
    the first date. ``leap`` defaults to "the data contains Feb 29" and becomes the
    HOLIDAYS/DAYLIGHT SAVINGS leap-year field. Fields MeteoMan has no data for are NaN, which the
    writer turns into the D15 missing codes; liquid-precipitation quantity is 1 h wherever a
    depth is present.
    """
    if len(hourly.values) == 0:
        raise ValueError("cannot build an EPW from zero rows")
    idx = hourly.values.index
    dates = local_fields(idx, site.tz_offset_h)
    if leap is None:
        leap = bool(((dates[f.MONTH] == 2) & (dates[f.DAY] == 29)).any())
    periods = list(data_periods) if data_periods is not None else [derive_data_period(dates)]

    out = pd.DataFrame(index=idx)
    for fld in f.FIELDS:
        c = fld.column
        if c in (f.YEAR, f.MONTH, f.DAY, f.HOUR):
            out[c] = dates[c].to_numpy()
        elif c == f.MINUTE:
            out[c] = f.MINUTE_VALUE
        elif c == f.DATA_FLAGS:
            out[c] = build_flags(hourly)
        elif c in hourly.values.columns:
            out[c] = hourly.values[c].to_numpy(dtype=float)
        elif c == f.PRECIP_QUANTITY:
            continue  # set after the loop, from depth
        elif fld.fmt == "str":
            out[c] = np.array([np.nan] * len(idx), dtype=object)
        else:
            out[c] = np.nan
    out[f.PRECIP_QUANTITY] = np.where(out[v.PRECIP].notna(), 1.0, np.nan)
    out = out[list(f.COLUMNS)].reset_index(drop=True)

    loc = EpwLocation(
        city=site.name,
        country=site.country or "-",
        wmo=site.wmo_id or "999999",
        latitude=site.lat,
        longitude=site.lon,
        time_zone=site.tz_offset_h,
        elevation=site.elevation_m,
    )
    header = EpwHeader(
        location=loc,
        data_periods=periods,
        leap_year_observed=leap,
        comments_1=comments[0],
        comments_2=comments[1],
        design_conditions_raw=design_conditions_raw,
        typical_extreme_raw=typical_extreme_raw,
        ground_temperatures=list(ground_temperatures),
    )
    return EpwFile(header=header, data=out)
