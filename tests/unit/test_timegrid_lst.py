"""Shared UTC -> LST conversion: every consumer agrees with ``epw_fields`` (fractional offsets)."""

from __future__ import annotations

from collections import Counter

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.design.stats import CORE_VARIABLES, _hour_table
from meteoman.epw.build import local_fields
from meteoman.preprocess.fill import _local_year_month
from meteoman.preprocess.qc import QcConfig, qc
from meteoman.timegrid import epw_fields, lst_grid, to_lst
from meteoman.tmy.fs import daily_indices

OFFSETS = [5.1, -9.3, 5.75, -3.5, 12.75, 0.0, -6.0]
# (first LST date, last LST date): New Year boundary and a month boundary.
BOUNDARIES = [("2023-12-31", "2024-01-01"), ("2024-01-31", "2024-02-01")]
CASES = [pytest.param(tz, b, id=f"{tz}-{b[1]}") for tz in OFFSETS for b in BOUNDARIES]


def _expected(grid: pd.DatetimeIndex, tz: float) -> Counter:
    y, m, _d, _h = epw_fields(grid, tz)
    return Counter(zip(y.tolist(), m.tolist(), strict=True))


def _hourly(grid: pd.DatetimeIndex, cols: tuple[str, ...], value: float = 10.0) -> HourlyData:
    hd = HourlyData.empty(grid, cols)
    for c in cols:
        hd.values[c] = value
        hd.flags[c] = np.uint8(Flag.OBSERVED)
    return hd


@pytest.mark.parametrize(("tz", "bounds"), CASES)
def test_to_lst_is_exact_hour_ending(tz, bounds):
    grid = lst_grid(*bounds, tz)
    lst = to_lst(grid, tz)
    assert (lst == lst.floor("h")).all()
    assert lst[0] == pd.Timestamp(bounds[0]) + pd.Timedelta(hours=1)
    assert lst[-1] == pd.Timestamp(bounds[1]) + pd.Timedelta(days=1)


@pytest.mark.parametrize(("tz", "bounds"), CASES)
def test_qc_stats_match_epw_fields(tz, bounds):
    grid = lst_grid(*bounds, tz)
    hd = _hourly(grid, (v.DRY_BULB,), value=999.0)  # every value fails the range check
    site = Site(lat=40.0, lon=0.0, elevation_m=0.0, tz_offset_h=tz, name="t")
    _, stats = qc(hd, site, QcConfig())
    got = Counter()
    for r in stats.counts.itertuples():
        got[(r.year, r.month)] += r.count
    assert got == _expected(grid, tz)


@pytest.mark.parametrize(("tz", "bounds"), CASES)
def test_fill_counts_and_shares_match_epw_fields(tz, bounds):
    grid = lst_grid(*bounds, tz)
    hd = _hourly(grid, (v.DRY_BULB,))
    fc = hd.fill_counts(tz)
    got = Counter()
    for r in fc.itertuples():
        got[(r.year, r.month)] += r.count
    assert got == _expected(grid, tz)
    years, months = _local_year_month(grid, tz)
    assert Counter(zip(years.tolist(), months.tolist(), strict=True)) == _expected(grid, tz)


@pytest.mark.parametrize(("tz", "bounds"), CASES)
def test_design_stats_grouping_matches_epw_fields(tz, bounds):
    grid = lst_grid(*bounds, tz)
    hd = _hourly(grid, CORE_VARIABLES)
    hd.values[v.PRESSURE] = 100000.0
    hd.values[v.DEW_POINT] = 5.0

    def all_ok(data: HourlyData) -> pd.DataFrame:
        return pd.DataFrame(True, index=data.values.index, columns=data.values.columns)

    table = _hour_table(hd, tz, all_ok)
    assert Counter(zip(table["year"].tolist(), table["month"].tolist(), strict=True)) == _expected(
        grid, tz
    )


@pytest.mark.parametrize(("tz", "bounds"), CASES)
def test_tmy_daily_indices_match_epw_fields(tz, bounds):
    grid = lst_grid(*bounds, tz)
    hd = _hourly(grid, (v.DRY_BULB, v.DEW_POINT, v.WIND_SPEED, v.GHI, v.DNI))
    days = daily_indices(hd.values, tz)
    y, m, d, _h = epw_fields(grid, tz)
    expect = sorted({pd.Timestamp(year=a, month=b, day=c) for a, b, c in zip(y, m, d, strict=True)})
    assert list(days.index) == expect


@pytest.mark.parametrize(("tz", "bounds"), CASES)
def test_epw_build_local_fields_match_epw_fields(tz, bounds):
    grid = lst_grid(*bounds, tz)
    got = local_fields(grid, tz)
    exp = epw_fields(grid, tz)
    for col, arr in zip(got.columns, exp, strict=True):
        assert got[col].to_numpy().tolist() == arr.tolist()


@pytest.mark.parametrize("tz", OFFSETS)
def test_ground_monthly_mean_buckets_jan1_hour1_in_january(tz):
    from meteoman.preprocess.ground import monthly_mean_dry_bulb

    grid = lst_grid("2023-01-01", "2023-12-31", tz)
    hd = HourlyData.empty(grid, (v.DRY_BULB,))
    vals = np.zeros(len(grid))
    vals[0] = 744.0  # Jan 1 hour 1 sentinel: January mean 1.0, December mean 0.0
    hd.values[v.DRY_BULB] = vals
    monthly = monthly_mean_dry_bulb(hd, tz)
    assert monthly[0] == pytest.approx(1.0)
    assert monthly[11] == 0.0
