"""Independent tester checks for T4, written from PLAN 3.1 and the T4 acceptance."""

from __future__ import annotations

import calendar
import math

import numpy as np
import pandas as pd
import pytest

from meteoman.timegrid import (
    align_instantaneous,
    align_interval,
    epw_fields,
    lst_grid,
    power_stamp_to_interval_end,
    utc_years_needed,
)

OFFSETS = [-10, -6, 0, 1, 5.5, 5.75, -3.5, 12, 14]
WHOLE = [-10, -6, 0, 1, 12, 14]
FRAC = [5.5, 5.75, -3.5]


def _year_grid(year: int, tz: float) -> pd.DatetimeIndex:
    return lst_grid(f"{year}-01-01", f"{year}-12-31", tz)


@pytest.mark.parametrize("tz", OFFSETS)
@pytest.mark.parametrize("year", [2023, 2024])
def test_length_first_last_rows(tz, year):
    g = _year_grid(year, tz)
    assert len(g) == (8784 if calendar.isleap(year) else 8760)
    assert str(g.tz) == "UTC"
    assert (g[1:] - g[:-1] == pd.Timedelta(hours=1)).all()
    y, m, d, h = epw_fields(g, tz)
    assert (y[0], m[0], d[0], h[0]) == (year, 1, 1, 1)
    assert (y[-1], m[-1], d[-1], h[-1]) == (year, 12, 31, 24)
    assert set(y) == {year}
    assert h.min() == 1 and h.max() == 24
    # every (month, day, hour) triple unique
    assert len(set(zip(m, d, h, strict=True))) == len(g)


@pytest.mark.parametrize("tz", OFFSETS)
def test_utc_instants_are_lst_minus_tz(tz):
    g = _year_grid(2023, tz)
    expected_first = pd.Timestamp("2023-01-01 01:00") - pd.Timedelta(hours=tz)
    assert g[0] == expected_first.tz_localize("UTC")


@pytest.mark.parametrize("tz", [1, 5.5, 5.75, 12, 14])
def test_utc_years_positive_includes_previous(tz):
    assert utc_years_needed([2023], tz, keyed_by="interval_start") == [2022, 2023]


@pytest.mark.parametrize("tz", [-10, -6, -3.5])
def test_utc_years_negative_includes_next(tz):
    assert utc_years_needed([2023], tz, keyed_by="interval_start") == [2023, 2024]


def test_utc_years_zero():
    assert utc_years_needed([2023], 0, keyed_by="interval_start") == [2023]


def _profile_hours(start, end):
    return pd.date_range(start, end, freq="h", tz="UTC")


def _f(t_hours):
    return 1.0 + 0.8 * np.sin(2 * np.pi * (t_hours - 9.0) / 24.0)


def _F(t):  # antiderivative of _f in hours
    return t - 0.8 * 24.0 / (2 * np.pi) * np.cos(2 * np.pi * (t - 9.0) / 24.0)


@pytest.mark.parametrize("tz", OFFSETS)
def test_daily_sum_conservation(tz):
    year = 2023
    epoch = pd.Timestamp("2022-12-25", tz="UTC")
    idx = pd.date_range("2022-12-25 01:00", "2024-01-05", freq="h", tz="UTC")
    t_end = ((idx - epoch) / pd.Timedelta(hours=1)).to_numpy()
    src = pd.Series(_F(t_end) - _F(t_end - 1.0), index=idx)  # exact hourly integrals
    grid = _year_grid(year, tz)
    out = align_interval(src, grid, "mean")
    assert not out.isna().any()
    y, m, d, h = epw_fields(grid, tz)
    df = pd.DataFrame(
        {"v": out.to_numpy(), "date": pd.to_datetime({"year": y, "month": m, "day": d})}
    )
    daily = df.groupby("date")["v"].sum()
    # exact integral of the LST day [00:00, 24:00) LST
    day_start_utc = (daily.index - pd.Timedelta(hours=tz)).tz_localize("UTC")
    a = ((day_start_utc - epoch) / pd.Timedelta(hours=1)).to_numpy()
    exact = _F(a + 24.0) - _F(a)
    rel = np.abs(daily.to_numpy() - exact) / exact
    tol = 1e-9 if tz in WHOLE else 0.01
    assert rel.max() < tol, rel.max()
    # sum mode identical for hourly sources
    assert align_interval(src, grid, "sum").equals(out)
    # annual total conserved too
    assert math.isclose(out.sum(), exact.sum(), rel_tol=tol)


@pytest.mark.parametrize("tz", OFFSETS)
def test_power_start_and_era5_end_same_epw_hour(tz):
    # one physical hour: 12:00-13:00 UTC on 2023-06-15, value 7
    idx_end = pd.DatetimeIndex(
        ["2023-06-15 12:00", "2023-06-15 13:00", "2023-06-15 14:00"], tz="UTC"
    )
    era5 = pd.Series([1.0, 7.0, 3.0], index=idx_end)  # ERA5 label 13:00 = end of hour
    power_start = pd.DatetimeIndex(["2023-06-15 11:00", "2023-06-15 12:00", "2023-06-15 13:00"])
    power = pd.Series([1.0, 7.0, 3.0], index=power_stamp_to_interval_end(power_start))
    assert power.index[1] == pd.Timestamp("2023-06-15 13:00", tz="UTC")
    grid = lst_grid("2023-06-14", "2023-06-16", tz)
    a = align_interval(era5, grid)
    b = align_interval(power, grid)
    pd.testing.assert_series_equal(a, b)
    if tz in WHOLE:
        hit = a[a == 7.0]
        assert len(hit) == 1
        y, m, d, h = epw_fields(hit.index, tz)
        lst_end = pd.Timestamp("2023-06-15 13:00") + pd.Timedelta(hours=tz)
        exp_h = lst_end.hour or 24
        exp_day = (lst_end - pd.Timedelta(hours=1)).normalize()
        assert (int(h[0]), int(d[0]), int(m[0])) == (exp_h, exp_day.day, exp_day.month)
    # shifting POWER by one hour would have been wrong (guard the helper's sign)
    assert (power_stamp_to_interval_end(power_start) - power_start.tz_localize("UTC")).unique()[
        0
    ] == pd.Timedelta(hours=1)


def test_fractional_weights_overlap():
    # tz +5.75: LST hour ends at UTC xx:15. Target [h-0.75.. ] i.e. ends 02:15 covers [01:15,02:15):
    # overlaps source ending 02:00 (covers 01-02) by 0.75h and source ending 03:00 by 0.25h.
    idx = pd.date_range("2023-01-01 01:00", periods=6, freq="h", tz="UTC")
    src = pd.Series([10.0, 20.0, 30.0, 40.0, 50.0, 60.0], index=idx)
    grid = pd.DatetimeIndex(["2023-01-01 02:15", "2023-01-01 03:45"], tz="UTC")
    out = align_interval(src, grid)
    assert out.iloc[0] == pytest.approx(0.75 * 20 + 0.25 * 30)
    # 03:45 covers [02:45,03:45): source ending 03:00 (30) by 0.25h, ending 04:00 (40) by 0.75h
    assert out.iloc[1] == pytest.approx(0.25 * 30 + 0.75 * 40)


def test_instantaneous_interp_and_missing():
    idx = pd.date_range("2023-01-01 00:00", periods=5, freq="h", tz="UTC")
    src = pd.Series([0.0, 10.0, np.nan, 30.0, 40.0], index=idx)
    grid = pd.DatetimeIndex(
        [
            "2023-01-01 00:30",
            "2023-01-01 01:00",
            "2023-01-01 01:30",
            "2023-01-01 03:30",
            "2023-01-01 04:30",
        ],
        tz="UTC",
    )
    out = align_instantaneous(src, grid)
    assert out.iloc[0] == pytest.approx(5.0)
    assert out.iloc[1] == 10.0
    assert math.isnan(out.iloc[2])
    assert out.iloc[3] == pytest.approx(35.0)
    assert math.isnan(out.iloc[4])  # beyond data: no extrapolation


@pytest.mark.parametrize("bad", [14.01, -14.5, float("nan"), float("inf")])
def test_bad_offset(bad):
    with pytest.raises(ValueError):
        lst_grid("2023-01-01", "2023-01-02", bad)
