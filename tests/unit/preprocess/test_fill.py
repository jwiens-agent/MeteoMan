"""T16 gap filling acceptance tests (PLAN §8)."""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData
from meteoman.preprocess.fill import fill_gaps
from meteoman.timegrid import lst_grid

TZ = 0.0
COLS = (v.DRY_BULB, v.DEW_POINT, v.PRESSURE, v.WIND_SPEED, v.WIND_DIR, v.PRECIP, v.TOTAL_SKY)


def _hd(grid: pd.DatetimeIndex, **series: np.ndarray) -> HourlyData:
    hd = HourlyData.empty(grid, COLS)
    n = len(grid)
    base = {
        v.DRY_BULB: np.full(n, 10.0),
        v.DEW_POINT: np.full(n, 5.0),
        v.PRESSURE: np.full(n, 100000.0),
        v.WIND_SPEED: np.full(n, 4.0),
        v.WIND_DIR: np.full(n, 180.0),
        v.PRECIP: np.full(n, 0.5),
        v.TOTAL_SKY: np.full(n, 5.0),
    }
    base.update(series)
    for c, arr in base.items():
        hd.values[c] = arr
        hd.flags[c] = np.uint8(Flag.OBSERVED)
    return hd


def _era5(hd: HourlyData, **over: np.ndarray) -> pd.DataFrame:
    df = _hd(hd.values.index).values.copy()
    for c, arr in over.items():
        df[c] = arr
    return df


def _gap(hd: HourlyData, col: str, start: int, length: int) -> None:
    hd.values.iloc[start : start + length, hd.values.columns.get_loc(col)] = np.nan
    hd.flags.iloc[start : start + length, hd.flags.columns.get_loc(col)] = np.uint8(Flag.MISSING)


@pytest.fixture
def year_grid() -> pd.DatetimeIndex:
    return lst_grid("2023-01-01", "2023-12-31", TZ)


def test_six_hour_gap_interpolated_seven_hour_filled(year_grid):
    n = len(year_grid)
    ramp = np.linspace(0.0, 20.0, n)
    hd = _hd(year_grid, **{v.DRY_BULB: ramp})
    _gap(hd, v.DRY_BULB, 100, 6)
    _gap(hd, v.DRY_BULB, 300, 7)
    era = _era5(hd, **{v.DRY_BULB: ramp + 0.0})
    out, stats = fill_gaps(hd, era, TZ)
    fl = out.flags[v.DRY_BULB].to_numpy()
    assert (fl[100:106] == Flag.INTERPOLATED).all()
    assert (fl[300:307] == Flag.FILLED_REANALYSIS).all()
    np.testing.assert_allclose(out.values[v.DRY_BULB].to_numpy()[100:106], ramp[100:106], atol=1e-9)
    assert not out.values[v.DRY_BULB].isna().any()
    assert stats.n_interpolated == 6 and stats.n_reanalysis == 7


def test_additive_bias_recovered(year_grid):
    n = len(year_grid)
    rng = np.random.default_rng(1)
    truth = 10 + 8 * np.sin(np.arange(n) * 2 * np.pi / 24) + rng.normal(0, 0.5, n)
    hd = _hd(year_grid, **{v.DRY_BULB: truth})
    era_t = truth - 1.5 + rng.normal(0, 0.3, n)  # ERA5 is 1.5 K too cold
    _gap(hd, v.DRY_BULB, 4000, 48)
    out, stats = fill_gaps(hd, _era5(hd, **{v.DRY_BULB: era_t}), TZ)
    month = 6  # index 4000 -> Jun 16
    model = stats.bias_models[(v.DRY_BULB, month)]
    assert model.kind == "additive" and model.corrected
    assert model.value == pytest.approx(1.5, abs=0.05)
    filled = out.values[v.DRY_BULB].to_numpy()[4000:4048]
    np.testing.assert_allclose(filled, era_t[4000:4048] + model.value)


def test_wind_ratio_recovered(year_grid):
    n = len(year_grid)
    rng = np.random.default_rng(2)
    stn = rng.gamma(4.0, 1.0, n)
    era_w = stn / 1.2 + rng.normal(0, 0.05, n)  # station is 1.2x ERA5
    era_w = np.abs(era_w)
    hd = _hd(year_grid, **{v.WIND_SPEED: stn})
    _gap(hd, v.WIND_SPEED, 2000, 20)
    out, stats = fill_gaps(hd, _era5(hd, **{v.WIND_SPEED: era_w}), TZ)
    m = stats.bias_models[(v.WIND_SPEED, 3)]  # index 2000 -> Mar 25
    assert m.kind == "ratio" and m.corrected
    assert m.value == pytest.approx(1.2, rel=0.02)
    filled = out.values[v.WIND_SPEED].to_numpy()[2000:2020]
    np.testing.assert_allclose(filled, era_w[2000:2020] * m.value)


def test_insufficient_overlap_uncorrected_with_warning(caplog):
    grid = lst_grid("2023-01-01", "2023-01-31", TZ)  # 744 h < enough? one month, 744
    hd = _hd(grid)
    # leave only 100 valid DB hours: NaN everything else in a long block
    _gap(hd, v.DRY_BULB, 0, 600)
    _gap(hd, v.DRY_BULB, 700, 10)
    era = _era5(hd, **{v.DRY_BULB: np.full(len(grid), 20.0)})
    with caplog.at_level(logging.WARNING):
        out, stats = fill_gaps(hd, era, TZ, min_overlap_hours=240)
    model = stats.bias_models[(v.DRY_BULB, 1)]
    assert not model.corrected and model.n_overlap < 240
    assert (out.values[v.DRY_BULB].iloc[:600] == 20.0).all()  # uncorrected
    assert (out.flags[v.DRY_BULB].iloc[:600] == Flag.FILLED_REANALYSIS).all()
    assert any(w.code == "FILL_UNCORRECTED_REANALYSIS" for w in stats.warnings)
    assert any("without bias correction" in r.message for r in caplog.records)


def test_exactly_240_overlap_hours_is_corrected():
    grid = lst_grid("2023-01-01", "2023-01-31", TZ)
    hd = _hd(grid)
    _gap(hd, v.DRY_BULB, 0, 504)  # leaves 240 valid
    era = _era5(hd, **{v.DRY_BULB: np.full(len(grid), 8.0)})
    _, stats = fill_gaps(hd, era, TZ)
    m = stats.bias_models[(v.DRY_BULB, 1)]
    assert m.n_overlap == 240 and m.corrected and m.value == pytest.approx(2.0)


def test_wind_direction_interpolates_through_zero():
    grid = lst_grid("2023-01-01", "2023-01-02", TZ)
    d = np.full(len(grid), 350.0)
    d[10:] = 10.0
    hd = _hd(grid, **{v.WIND_DIR: d, v.WIND_SPEED: np.full(len(grid), 3.0)})
    d2 = d.copy()
    # gap of 3 hours between 350 (idx 8) and... make explicit bounds
    d2[:] = 350.0
    d2[13:] = 10.0
    hd.values[v.WIND_DIR] = d2
    _gap(hd, v.WIND_DIR, 9, 4)  # idx 9..12 between 350 (8) and 10 (13)
    out, _ = fill_gaps(hd, None, TZ)
    got = out.values[v.WIND_DIR].to_numpy()[9:13]
    dist = np.abs((got - 0.0 + 180) % 360 - 180)
    assert (dist <= 10.0).all()  # never swings through 180
    assert ((got <= 10.0) | (got >= 350.0)).all()
    # midpoint of the 5-step path (frac 0.5 not on grid): idx 10 and 11 symmetric about 0
    assert (out.flags[v.WIND_DIR].to_numpy()[9:13] == Flag.INTERPOLATED).all()
    mid = pd.Series(got)
    assert ((mid[1] + mid[2]) % 360 == pytest.approx(0.0, abs=1e-6)) or (
        mid[1] + mid[2] == pytest.approx(360.0, abs=1e-6)
    )


def test_precip_gap_interpolated_as_zero():
    grid = lst_grid("2023-01-01", "2023-01-02", TZ)
    hd = _hd(grid)
    _gap(hd, v.PRECIP, 5, 4)
    out, _ = fill_gaps(hd, None, TZ)
    assert (out.values[v.PRECIP].to_numpy()[5:9] == 0.0).all()
    assert (out.flags[v.PRECIP].to_numpy()[5:9] == Flag.INTERPOLATED).all()


def test_gap_at_edge_goes_to_era5_not_interpolated():
    grid = lst_grid("2023-01-01", "2023-01-02", TZ)
    hd = _hd(grid)
    _gap(hd, v.DEW_POINT, 0, 3)
    out, _ = fill_gaps(hd, _era5(hd, **{v.DEW_POINT: np.full(len(grid), 2.0)}), TZ)
    assert (out.flags[v.DEW_POINT].to_numpy()[:3] == Flag.FILLED_REANALYSIS).all()


def test_no_era5_leaves_long_gap_missing():
    grid = lst_grid("2023-01-01", "2023-01-02", TZ)
    hd = _hd(grid)
    _gap(hd, v.DRY_BULB, 5, 10)
    out, _ = fill_gaps(hd, None, TZ)
    assert out.values[v.DRY_BULB].iloc[5:15].isna().all()
    assert (out.flags[v.DRY_BULB].iloc[5:15] == Flag.MISSING).all()


def test_observed_never_overwritten_and_input_unchanged(year_grid):
    n = len(year_grid)
    hd = _hd(year_grid, **{v.DRY_BULB: np.linspace(0, 1, n)})
    _gap(hd, v.DRY_BULB, 50, 9)
    before = hd.values.copy()
    out, _ = fill_gaps(hd, _era5(hd, **{v.DRY_BULB: np.full(n, 99.0)}), TZ)
    pd.testing.assert_frame_equal(hd.values, before)
    obs = hd.flags[v.DRY_BULB] == Flag.OBSERVED
    pd.testing.assert_series_equal(out.values.loc[obs, v.DRY_BULB], hd.values.loc[obs, v.DRY_BULB])


def test_custom_short_gap_hours():
    grid = lst_grid("2023-01-01", "2023-01-02", TZ)
    hd = _hd(grid)
    _gap(hd, v.DRY_BULB, 5, 3)
    out, _ = fill_gaps(hd, _era5(hd), TZ, short_gap_hours=2)
    assert (out.flags[v.DRY_BULB].iloc[5:8] == Flag.FILLED_REANALYSIS).all()


@pytest.mark.parametrize(("share", "excluded"), [(0.25, True), (0.15, False)])
def test_month_exclusion(share, excluded):
    grid = lst_grid("2023-01-01", "2023-02-28", TZ)
    hd = _hd(grid)
    jan = int((grid < pd.Timestamp("2023-02-01", tz="UTC") + pd.Timedelta(hours=1)).sum())
    k = round(share * jan)
    for col in (v.DRY_BULB, v.DEW_POINT, v.WIND_SPEED, v.PRESSURE):
        hd.values.iloc[:k, hd.values.columns.get_loc(col)] = np.nan
        hd.flags.iloc[:k, hd.flags.columns.get_loc(col)] = np.uint8(Flag.MISSING)
    era = _era5(hd)
    out, stats = fill_gaps(hd, era, TZ)  # all filled from ERA5 -> still non-OBSERVED
    got = [(e.year, e.month) for e in stats.excluded_months]
    assert ((2023, 1) in got) is excluded
    assert (2023, 2) not in got
    assert stats.month_shares[(2023, 1)] == pytest.approx(k / jan)
    if excluded:
        assert stats.excluded_months[0].filled_share == pytest.approx(k / jan)
        assert any(w.code == "MONTH_EXCLUDED" for w in stats.warnings)
    assert out.values[v.DRY_BULB].notna().all()


def test_max_fill_share_configurable():
    grid = lst_grid("2023-01-01", "2023-01-31", TZ)
    hd = _hd(grid)
    _gap(hd, v.DRY_BULB, 0, 100)
    _, st = fill_gaps(hd, None, TZ, max_fill_share=0.02)
    assert [(e.year, e.month) for e in st.excluded_months] == [(2023, 1)]
    _, st = fill_gaps(hd, None, TZ)
    assert st.excluded_months == []


def test_non_core_variables_do_not_count_for_exclusion():
    grid = lst_grid("2023-01-01", "2023-01-31", TZ)
    hd = _hd(grid)
    _gap(hd, v.PRECIP, 0, 600)
    _, st = fill_gaps(hd, None, TZ)
    assert st.excluded_months == []


def test_counts_match_flags(year_grid):
    n = len(year_grid)
    hd = _hd(year_grid)
    _gap(hd, v.DRY_BULB, 10, 3)  # Jan interp
    _gap(hd, v.DRY_BULB, 40, 10)  # Jan era5
    _gap(hd, v.WIND_SPEED, 1500, 5)  # Mar interp
    _gap(hd, v.WIND_SPEED, 5000, 12)  # Jul era5
    out, stats = fill_gaps(hd, _era5(hd), TZ)
    flags = out.flags
    li, lm = _expected(flags, year_grid)
    for _, r in stats.counts.iterrows():
        assert r["count"] == li[(r["variable"], r["year"], r["month"], r["flag"])]
    assert len(stats.counts) == len(li)
    c = stats.counts.set_index(["variable", "month", "flag"])["count"]
    assert c[(v.DRY_BULB, 1, Flag.INTERPOLATED)] == 3
    assert c[(v.DRY_BULB, 1, Flag.FILLED_REANALYSIS)] == 10
    assert c[(v.WIND_SPEED, 3, Flag.INTERPOLATED)] == 5
    assert c[(v.WIND_SPEED, 7, Flag.FILLED_REANALYSIS)] == 12
    assert n == len(flags)


def _expected(flags: pd.DataFrame, grid: pd.DatetimeIndex):
    local = grid.tz_convert(None) - pd.Timedelta(hours=1)
    counts: dict[tuple, int] = {}
    for col in flags.columns:
        for f, y, m in zip(flags[col].to_numpy(), local.year, local.month, strict=True):
            if f in (Flag.INTERPOLATED, Flag.FILLED_REANALYSIS):
                key = (col, y, m, f)
                counts[key] = counts.get(key, 0) + 1
    return counts, None


def test_pressure_additive_and_sky_cover_uncorrected(year_grid):
    n = len(year_grid)
    hd = _hd(year_grid)
    _gap(hd, v.PRESSURE, 6000, 24)
    _gap(hd, v.TOTAL_SKY, 6000, 24)
    era = _era5(hd, **{v.PRESSURE: np.full(n, 99000.0), v.TOTAL_SKY: np.full(n, 8.0)})
    out, stats = fill_gaps(hd, era, TZ)
    np.testing.assert_allclose(out.values[v.PRESSURE].to_numpy()[6000:6024], 100000.0)
    assert (out.values[v.TOTAL_SKY].to_numpy()[6000:6024] == 8.0).all()
    assert stats.bias_models[(v.TOTAL_SKY, 9)].kind == "none"
    assert not stats.warnings or all(
        w.code != "FILL_UNCORRECTED_REANALYSIS" for w in stats.warnings
    )


def test_era5_index_must_be_utc():
    grid = lst_grid("2023-01-01", "2023-01-02", TZ)
    hd = _hd(grid)
    bad = hd.values.copy()
    bad.index = bad.index.tz_localize(None)
    with pytest.raises(ValueError, match="UTC"):
        fill_gaps(hd, bad, TZ)


# --- round 1: architect's required changes ---------------------------------------------


@pytest.mark.parametrize("variant", ["absent", "all_missing"])
def test_absent_core_column_counts_like_all_missing_column(variant):
    grid = lst_grid("2023-01-01", "2023-01-31", TZ)
    hd = _hd(grid)
    if variant == "absent":
        hd = HourlyData(
            values=hd.values.drop(columns=v.PRESSURE),
            flags=hd.flags.drop(columns=v.PRESSURE),
            sources=dict(hd.sources),
            qc_failed=hd.qc_failed.drop(columns=v.PRESSURE),
        )
    else:
        _gap(hd, v.PRESSURE, 0, len(grid))
    _, st = fill_gaps(hd, None, TZ)
    assert st.month_shares[(2023, 1)] == pytest.approx(0.25)
    assert [(e.year, e.month) for e in st.excluded_months] == [(2023, 1)]


@pytest.mark.parametrize("bad", [np.inf, -np.inf])
def test_non_finite_era5_excluded_from_bias_and_fill(bad, caplog):
    grid = lst_grid("2023-01-01", "2023-01-31", TZ)
    hd = _hd(grid)
    _gap(hd, v.DRY_BULB, 0, 504)  # leaves 240 observed hours
    era_db = np.full(len(grid), 8.0)
    era_db[600] = bad  # observed hour: pair must not enter the model
    era_db[100] = bad  # gap hour: must not be filled
    era = _era5(hd, **{v.DRY_BULB: era_db})
    with caplog.at_level(logging.WARNING):
        out, stats = fill_gaps(hd, era, TZ)
    m = stats.bias_models[(v.DRY_BULB, 1)]
    assert m.n_overlap == 239 and m.corrected is False
    assert np.isfinite(m.value)
    db = out.values[v.DRY_BULB].to_numpy()
    fl = out.flags[v.DRY_BULB].to_numpy()
    assert np.isnan(db[100]) and fl[100] == Flag.MISSING
    filled = np.delete(np.arange(504), 100)
    assert np.isfinite(db[filled]).all() and (db[filled] == 8.0).all()
    assert (fl[filled] == Flag.FILLED_REANALYSIS).all()
    assert any(w.code == "FILL_UNCORRECTED_REANALYSIS" for w in stats.warnings)


def test_nan_only_era5_gap_stays_missing():
    grid = lst_grid("2023-01-01", "2023-01-31", TZ)
    hd = _hd(grid)
    _gap(hd, v.DRY_BULB, 10, 20)
    era_db = np.full(len(grid), 10.0)
    era_db[10:30] = np.nan
    out, _ = fill_gaps(hd, _era5(hd, **{v.DRY_BULB: era_db}), TZ, short_gap_hours=0)
    assert out.values[v.DRY_BULB].iloc[10:30].isna().all()
    assert (out.flags[v.DRY_BULB].iloc[10:30] == Flag.MISSING).all()


def test_overflowing_ratio_result_is_not_written():
    grid = lst_grid("2023-01-01", "2023-01-31", TZ)
    hd = _hd(grid, **{v.WIND_SPEED: np.full(len(grid), 1e300)})
    _gap(hd, v.WIND_SPEED, 0, 20)
    era = _era5(hd, **{v.WIND_SPEED: np.full(len(grid), 1e-10)})
    era.iloc[:20, era.columns.get_loc(v.WIND_SPEED)] = 1e100
    out, st = fill_gaps(hd, era, TZ, short_gap_hours=0)
    assert st.bias_models[(v.WIND_SPEED, 1)].corrected
    assert out.values[v.WIND_SPEED].iloc[:20].isna().all()
    assert (out.flags[v.WIND_SPEED].iloc[:20] == Flag.MISSING).all()
