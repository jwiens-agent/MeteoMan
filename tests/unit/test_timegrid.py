"""T4 time grid tests (PLAN 3.1, 8 T4; SPEC P3, AC7 groundwork)."""

from __future__ import annotations

import datetime as dt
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
HOUR = pd.Timedelta(hours=1)


def year_grid(year: int, tz: float) -> pd.DatetimeIndex:
    return lst_grid(dt.date(year, 1, 1), dt.date(year, 12, 31), tz)


def utc(text: str) -> pd.Timestamp:
    return pd.Timestamp(text, tz="UTC")


@pytest.mark.parametrize("tz", OFFSETS)
@pytest.mark.parametrize(("year", "n"), [(2023, 8760), (2024, 8784), (2100, 8760), (2000, 8784)])
def test_grid_length_and_regularity(tz, year, n):
    g = year_grid(year, tz)
    assert len(g) == n
    assert str(g.tz) == "UTC"
    assert (g[1:] - g[:-1] == HOUR).all()
    assert g.is_unique


@pytest.mark.parametrize("tz", OFFSETS)
def test_first_last_epw_rows(tz):
    for year in (2023, 2024):
        g = year_grid(year, tz)
        y, m, d, h = epw_fields(g, tz)
        assert (y[0], m[0], d[0], h[0]) == (year, 1, 1, 1)
        assert (y[-1], m[-1], d[-1], h[-1]) == (year, 12, 31, 24)
        assert set(y) == {year}
        assert h.min() == 1 and h.max() == 24


@pytest.mark.parametrize("tz", OFFSETS)
def test_grid_instants_are_lst_minus_offset(tz):
    g = year_grid(2023, tz)
    assert g[0] == utc("2023-01-01 01:00") - pd.Timedelta(hours=tz)
    assert g[-1] == utc("2024-01-01 00:00") - pd.Timedelta(hours=tz)


def test_epw_fields_every_day_has_hours_1_to_24():
    y, m, d, h = epw_fields(year_grid(2024, 5.75), 5.75)
    hours = pd.DataFrame({"m": m, "d": d, "h": h}).groupby(["m", "d"])["h"].apply(list)
    assert len(hours) == 366
    assert all(x == list(range(1, 25)) for x in hours)


def test_multi_day_and_single_day_grids():
    assert len(lst_grid("2023-03-01", "2023-03-03", -6)) == 72
    assert len(lst_grid("2023-03-01", "2023-03-01", 0)) == 24
    with pytest.raises(ValueError):
        lst_grid("2023-03-02", "2023-03-01", 0)


@pytest.mark.parametrize("bad", [15, -14.5, float("nan"), float("inf")])
def test_offset_validation(bad):
    with pytest.raises(ValueError):
        lst_grid("2023-01-01", "2023-01-01", bad)


def test_epw_fields_rejects_misaligned_grid():
    g = pd.date_range("2023-01-01 00:30", periods=3, freq="h", tz="UTC")
    with pytest.raises(ValueError):
        epw_fields(g, 0)


def test_naive_or_non_utc_inputs_rejected():
    s = pd.Series([1.0], index=pd.DatetimeIndex(["2023-01-01 01:00"]))
    with pytest.raises(ValueError):
        align_interval(s, year_grid(2023, 0))
    with pytest.raises(ValueError):
        lst_grid(pd.Timestamp("2023-01-01", tz="UTC"), "2023-01-02", 0)
    with pytest.raises(ValueError):
        epw_fields(year_grid(2023, 0).tz_convert("Europe/Paris"), 0)


def test_duplicate_source_timestamps_rejected():
    idx = pd.DatetimeIndex(["2023-01-01 01:00", "2023-01-01 01:00"], tz="UTC")
    with pytest.raises(ValueError):
        align_instantaneous(pd.Series([1.0, 2.0], index=idx), idx[:1])


# ---- utc_years_needed -------------------------------------------------------


@pytest.mark.parametrize("tz", [1, 5.5, 5.75, 12, 14])
def test_utc_years_positive_offset_includes_previous_year(tz):
    assert utc_years_needed([2023], tz, keyed_by="interval_start") == [2022, 2023]


@pytest.mark.parametrize("tz", [-10, -6, -3.5])
def test_utc_years_negative_offset_includes_next_year(tz):
    assert utc_years_needed([2023], tz, keyed_by="interval_start") == [2023, 2024]


def test_utc_years_zero_offset_is_same_year_only():
    assert utc_years_needed([2023], 0, keyed_by="interval_start") == [2023]


def test_utc_years_multiple_years_merged_and_sorted():
    assert utc_years_needed([2023, 2021], -6, keyed_by="interval_start") == [2021, 2022, 2023, 2024]
    assert utc_years_needed([2021, 2022], 5.5, keyed_by="interval_start") == [2020, 2021, 2022]


@pytest.mark.parametrize("tz", OFFSETS)
def test_utc_years_cover_all_source_intervals_used(tz):
    """Every source interval used by the blend starts in a returned year, and no extras."""
    years = set(utc_years_needed([2023], tz, keyed_by="interval_start"))
    g = year_grid(2023, tz)
    u0 = g.floor("h")
    starts = set((u0 - HOUR).year)  # interval ending at u0
    frac = g != u0
    starts |= set(u0[frac].year)  # interval ending at u0+1h starts at u0
    assert starts == years


# ---- instantaneous alignment -----------------------------------------------


def test_instantaneous_whole_hour_is_exact_pick():
    idx = pd.date_range("2022-12-31", "2024-01-02", freq="h", tz="UTC")
    s = pd.Series(np.arange(len(idx), dtype=float), index=idx, name="t")
    g = year_grid(2023, -6)
    out = align_instantaneous(s, g)
    assert out.name == "t" and out.index.equals(g)
    assert (out.to_numpy() == s.reindex(g).to_numpy()).all()


@pytest.mark.parametrize("tz", [5.5, 5.75, -3.5])
def test_instantaneous_fractional_is_linear_in_time(tz):
    idx = pd.date_range("2022-12-30", "2024-01-03", freq="h", tz="UTC")
    s = pd.Series(2.0 * ((idx - idx[0]) / HOUR) + 3.0, index=idx)  # linear: exact
    g = year_grid(2023, tz)
    out = align_instantaneous(s, g)
    expect = 2.0 * np.asarray((g - idx[0]) / HOUR, dtype=float) + 3.0
    assert np.allclose(out.to_numpy(), expect, atol=1e-9)


def test_instantaneous_missing_neighbour_gives_nan_no_extrapolation():
    idx = pd.date_range("2023-01-01", periods=5, freq="h", tz="UTC")
    s = pd.Series([1.0, 2.0, np.nan, 4.0, 5.0], index=idx)
    g = pd.DatetimeIndex(
        ["2023-01-01 00:30", "2023-01-01 01:30", "2023-01-01 02:30", "2023-01-01 05:30"],
        tz="UTC",
    )
    out = align_instantaneous(s, g)
    assert out.iloc[0] == pytest.approx(1.5)
    assert out.iloc[1:].isna().all()


def test_whole_hour_ignores_missing_next_hour():
    s = pd.Series([7.0], index=pd.DatetimeIndex(["2023-01-01 01:00"], tz="UTC"))
    g = pd.DatetimeIndex(["2023-01-01 01:00"], tz="UTC")
    assert align_instantaneous(s, g).iloc[0] == 7.0


def test_dataframe_supported():
    idx = pd.date_range("2023-01-01", periods=6, freq="h", tz="UTC")
    df = pd.DataFrame({"a": np.arange(6.0), "b": np.arange(6.0) * 10}, index=idx)
    g = pd.DatetimeIndex(["2023-01-01 01:30", "2023-01-01 03:00"], tz="UTC")
    out = align_interval(df, g)
    assert out["a"].tolist() == [pytest.approx(1.5), 3.0]
    assert out["b"].tolist() == [pytest.approx(15.0), 30.0]


# ---- interval alignment ----------------------------------------------------


def _profile():
    """Smooth positive rate f(t) = 1 + 0.8 sin(2 pi (t-9)/24) and its exact hourly integrals."""
    w = 2 * math.pi / 24

    def antiderivative(t):
        return t - 0.8 * np.cos(w * (t - 9.0)) / w

    start = utc("2022-12-01")
    idx = pd.date_range(start + HOUR, utc("2024-02-01"), freq="h")  # interval ends
    t_end = np.asarray((idx - start) / HOUR, dtype=float)
    vals = antiderivative(t_end) - antiderivative(t_end - 1.0)
    return start, antiderivative, pd.Series(vals, index=idx, name="rad")


@pytest.mark.parametrize("tz", OFFSETS)
@pytest.mark.parametrize("how", ["mean", "sum"])
def test_interval_conserves_daily_sums(tz, how):
    start, antiderivative, s = _profile()
    g = year_grid(2023, tz)
    out = align_interval(s, g, how=how)
    assert not out.isna().any()
    _, month, day, _ = epw_fields(g, tz)
    keys = pd.MultiIndex.from_arrays([month, day])
    got = out.groupby(keys).sum()
    days = pd.to_datetime([f"2023-{m:02d}-{d:02d}" for m, d in got.index])
    day_start_utc = (days - pd.Timedelta(hours=tz)).tz_localize("UTC")
    t0 = np.asarray((day_start_utc - start) / HOUR, dtype=float)
    exact = antiderivative(t0 + 24.0) - antiderivative(t0)
    rel = np.abs(got.to_numpy() - exact) / exact
    assert len(got) == 365
    assert rel.max() < (1e-9 if float(tz).is_integer() else 0.01)


@pytest.mark.parametrize("tz", [-10, -6, 0, 1, 12, 14])
def test_whole_hour_interval_is_pure_relabel(tz):
    _, _, s = _profile()
    g = year_grid(2023, tz)
    assert (align_interval(s, g).to_numpy() == s.reindex(g).to_numpy()).all()


def test_fractional_interval_weights():
    idx = pd.date_range("2023-01-01 01:00", periods=4, freq="h", tz="UTC")
    s = pd.Series([10.0, 20.0, 30.0, 40.0], index=idx)  # interval ending 02:00 = 20, 03:00 = 30
    # target ends 02:15: covers [01:15, 02:15) = 0.75 h of the 20 interval + 0.25 h of the 30
    g = pd.DatetimeIndex(["2023-01-01 02:15"], tz="UTC")
    assert align_interval(s, g).iloc[0] == pytest.approx(0.75 * 20 + 0.25 * 30)
    assert align_interval(s, g, how="sum").iloc[0] == pytest.approx(0.75 * 20 + 0.25 * 30)


def test_interval_how_validated():
    s = pd.Series([1.0], index=pd.DatetimeIndex(["2023-01-01 01:00"], tz="UTC"))
    with pytest.raises(ValueError):
        align_interval(s, year_grid(2023, 0), how="max")  # type: ignore[arg-type]


# ---- POWER vs ERA5 labelling ------------------------------------------------


def test_power_stamp_to_interval_end():
    stamps = pd.DatetimeIndex(["2023-06-21 17:00", "2023-06-21 23:00"], tz="UTC")
    assert list(power_stamp_to_interval_end(stamps)) == [
        utc("2023-06-21 18:00"),
        utc("2023-06-22 00:00"),
    ]
    naive = power_stamp_to_interval_end(pd.DatetimeIndex(["2023-06-21 17:00"]))
    assert naive[0] == utc("2023-06-21 18:00")
    ser = power_stamp_to_interval_end(pd.Series(stamps, index=[5, 6], name="x"))
    assert list(ser.index) == [5, 6] and ser.name == "x"
    assert ser.iloc[1] == utc("2023-06-22 00:00")
    with pytest.raises(TypeError):
        power_stamp_to_interval_end([1, 2])  # type: ignore[arg-type]


@pytest.mark.parametrize("tz", OFFSETS)
def test_power_start_stamp_and_era5_end_label_land_in_same_epw_hour(tz):
    """The same physical hour [17:00, 18:00) UTC: POWER stamps it 17:00, ERA5 labels it 18:00."""
    hours = ["2023-06-21 16:00", "2023-06-21 17:00", "2023-06-21 18:00", "2023-06-21 19:00"]
    values = [1.0, 123.0, 5.0, 7.0]  # same physical hours in both sources
    power = pd.Series(values, index=pd.DatetimeIndex(hours, tz="UTC"))
    power.index = power_stamp_to_interval_end(power.index)
    era5 = pd.Series(values, index=pd.DatetimeIndex(hours, tz="UTC") + HOUR)
    assert power.index.equals(era5.index)
    g = pd.DatetimeIndex([utc("2023-06-21 18:00") + pd.Timedelta(hours=(-tz) % 1)])
    a, b = align_interval(power, g), align_interval(era5, g)
    assert a.iloc[0] == b.iloc[0]
    if float(tz).is_integer():
        assert a.iloc[0] == 123.0
        _, _, d, h = epw_fields(g, tz)
        lst_end = pd.Timestamp("2023-06-21 18:00") + pd.Timedelta(hours=tz)
        want_h = lst_end.hour or 24
        want_d = (lst_end - HOUR).day
        assert (d[0], h[0]) == (want_d, want_h)


def test_wrong_stamp_convention_would_shift_hour():
    """Guard: using the POWER stamp unshifted lands one EPW hour early (solar noon test)."""
    # Chicago-like, tz -6: solar noon ~17:53 UTC, so the peak stamp is 17.
    # Interval [17:00, 18:00) UTC ends 18:00 UTC = 12:00 LST -> EPW hour 12.
    stamp = pd.DatetimeIndex(["2023-06-21 17:00"], tz="UTC")
    end = power_stamp_to_interval_end(stamp)
    _, _, _, h_right = epw_fields(end, -6)
    _, _, _, h_wrong = epw_fields(stamp, -6)
    assert h_right[0] == 12 and h_wrong[0] == 11


# ---- utc_years_needed: valid_time keying (round 1) ---------------------------


@pytest.mark.parametrize(
    ("tz", "margin", "expected"),
    [
        (0, 0.0, [2023, 2024]),
        (1, 0.0, [2023]),
        (1, 0.5, [2022, 2023]),
        (-6, 0.0, [2023, 2024]),
        (5.75, 0.0, [2022, 2023]),
        (0.5, 0.0, [2023, 2024]),
        (14, 0.0, [2022, 2023]),
    ],
)
def test_utc_years_valid_time(tz, margin, expected):
    assert utc_years_needed([2023], tz, keyed_by="valid_time", margin_h=margin) == expected


@pytest.mark.parametrize("tz", [0, 5.75])
def test_valid_time_years_cover_instantaneous_alignment(tz):
    years = utc_years_needed([2023], tz, keyed_by="valid_time")
    idx = pd.date_range(f"{years[0]}-01-01", f"{years[-1] + 1}-01-01", freq="h", tz="UTC")[:-1]
    series = pd.Series(np.arange(len(idx), dtype=float), index=idx)
    out = align_instantaneous(series, year_grid(2023, tz))
    assert not out.isna().any()


@pytest.mark.parametrize("bad", ["start", "", None])
def test_utc_years_rejects_bad_keyed_by(bad):
    with pytest.raises(ValueError):
        utc_years_needed([2023], 0, keyed_by=bad)


@pytest.mark.parametrize("bad", [-0.5, math.nan, math.inf])
def test_utc_years_rejects_bad_margin(bad):
    with pytest.raises(ValueError):
        utc_years_needed([2023], 0, keyed_by="valid_time", margin_h=bad)


def test_utc_years_keyed_by_is_required():
    with pytest.raises(TypeError):
        utc_years_needed([2023], 0)  # type: ignore[call-arg]


@pytest.mark.parametrize("func", [align_instantaneous, align_interval])
def test_off_grid_source_index_raises(func):
    idx = pd.date_range("2023-01-01 00:30", periods=10, freq="h", tz="UTC")
    with pytest.raises(ValueError, match="whole UTC hours"):
        func(pd.Series(1.0, index=idx), year_grid(2023, 0))
