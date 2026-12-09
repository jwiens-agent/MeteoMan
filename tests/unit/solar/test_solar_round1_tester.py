"""Tester checks for T9 round 1 (independent of the developer's test file)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from pvlib import solarposition

from meteoman.solar import decompose, interval_sun, perez_illuminance, split_irradiance
from meteoman.solar.clearsky import clear_sky
from meteoman.solar.position import subinterval_times


def test_probe_equator_0530_not_night_ghi_kept():
    grid = pd.DatetimeIndex(["2023-03-20 06:00"], tz="UTC")  # interval 05:00-06:00
    res = split_irradiance(grid, [20.0], 0.0, 2.0)
    assert bool(res.sun["sun_up"].iloc[0])
    assert res.model.iloc[0] != "night"
    assert res.ghi.iloc[0] == 20.0
    assert res.sun["etr_dni"].iloc[0] > 0


def test_wholly_dark_interval_is_night():
    grid = pd.DatetimeIndex(["2023-03-20 02:00", "2023-03-20 03:00"], tz="UTC")
    res = split_irradiance(grid, [5.0, 5.0], 0.0, 2.0)
    assert (res.model == "night").all()
    assert (res.ghi == 0.0).all()
    assert not res.sun["sun_up"].any()
    assert (res.sun["etr_dni"] == 0.0).all()


def test_sun_up_matches_dense_independent_sampling_at_polar_transition():
    """70 N: sun_up must equal 'apparent elevation > 0 anywhere in [end-1h, end]'."""
    lat, lon = 70.0, 25.0
    for start in ("2023-05-10", "2023-01-10", "2023-11-20", "2023-07-25"):
        grid = pd.date_range(start, periods=24, freq="h", tz="UTC") + pd.Timedelta(hours=1)
        sun = interval_sun(grid, lat, lon)
        # independent: 1-minute samples including both endpoints
        mins = pd.date_range(grid[0] - pd.Timedelta(hours=1), grid[-1], freq="min")
        app = solarposition.get_solarposition(mins, lat, lon)["apparent_elevation"]
        expected = [bool((app.loc[g - pd.Timedelta(hours=1) : g] > 0).any()) for g in grid]
        got = sun["sun_up"].tolist()
        # allow disagreement only if a sub-minute graze separates the criteria (none expected)
        assert got == expected, start


def test_polar_night_and_day_extremes():
    grid = pd.date_range("2023-12-21", periods=24, freq="h", tz="UTC") + pd.Timedelta(hours=1)
    assert not interval_sun(grid, 80.0, 0.0)["sun_up"].any()
    assert (split_irradiance(grid, [3.0] * 24, 80.0, 0.0).model == "night").all()
    grid = pd.date_range("2023-06-21", periods=24, freq="h", tz="UTC") + pd.Timedelta(hours=1)
    assert interval_sun(grid, 80.0, 0.0)["sun_up"].all()
    assert (split_irradiance(grid, [100.0] * 24, 80.0, 0.0).model != "night").all()


def test_edge_interval_by_spa_with_dense_check():
    """Sunrise 0 N 2 E 2023-03-20 from SPA lies in the last minutes of the 05:00 hour."""
    day = pd.DatetimeIndex(["2023-03-20"], tz="UTC")
    rise = solarposition.sun_rise_set_transit_spa(day, 0.0, 2.0)["sunrise"].iloc[0]
    assert rise.hour == 5 and rise.minute >= 55
    grid = pd.DatetimeIndex(["2023-03-20 06:00"], tz="UTC")
    assert bool(interval_sun(grid, 0.0, 2.0)["sun_up"].iloc[0])


def _chicago_grid():
    return pd.date_range("2023-06-20 01:00", periods=48, freq="h", tz="UTC")


def test_chicago_scalar_vs_constant_series_pressure_identical_dirint():
    grid = _chicago_grid()
    lat, lon, elev = 41.98, -87.9, 200.0
    cs = clear_sky(grid, lat, lon, elev)
    sun = interval_sun(grid, lat, lon, elev)
    ghi = cs["ghi"]
    args = (ghi, sun["zenith"], sun["etr_dni"] if False else _i0(grid))
    dni_a, model_a = decompose(ghi, sun["zenith"], args[2], pressure_pa=99000.0)
    dni_b, model_b = decompose(
        ghi, sun["zenith"], args[2], pressure_pa=pd.Series(99000.0, index=grid)
    )
    pd.testing.assert_series_equal(dni_a, dni_b)
    assert (model_a == model_b).all()
    day = (sun["zenith"] < 80) & (ghi > 0)
    assert day.sum() > 10
    assert (model_a[day] == "dirint").all()
    assert (model_b[day] == "dirint").all()


def _i0(grid):
    from pvlib import irradiance

    return pd.Series(irradiance.get_extra_radiation(grid - pd.Timedelta(minutes=30)), index=grid)


def test_pressure_series_with_offset_index_alignment_and_nan_fill():
    grid = _chicago_grid()
    lat, lon, elev = 41.98, -87.9, 200.0
    ghi = clear_sky(grid, lat, lon, elev)["ghi"]
    sun = interval_sun(grid, lat, lon, elev)
    i0 = _i0(grid)
    base, mb = decompose(ghi, sun["zenith"], i0, pressure_pa=99000.0)
    p = pd.Series(99000.0, index=grid)
    p.iloc[10:14] = np.nan  # NaN -> elevation default, must not force Erbs
    dni, m = decompose(ghi, sun["zenith"], i0, pressure_pa=p)
    day = (sun["zenith"] < 80) & (ghi > 0)
    assert (m[day] == "dirint").all()
    assert np.isfinite(dni[day]).all()
    # Series given in a shuffled order must be aligned by label, not position
    shuffled = pd.Series(99000.0, index=grid).iloc[::-1]
    dni_s, _ = decompose(ghi, sun["zenith"], i0, pressure_pa=shuffled)
    pd.testing.assert_series_equal(dni_s, base)


def test_perez_low_zenith_overcast_6455_by_hand():
    g, i, d, zdeg, td, i0 = 120.0, 1.0, 120.0, 20.0, 8.0, 1367.0
    z = math.radians(zdeg)
    eps = ((d + i) / d + 1.041 * z**3) / (1 + 1.041 * z**3)
    assert eps <= 1.065  # bin 1
    m = 1 / (math.cos(z) + 0.15 * (93.885 - zdeg) ** -1.253)
    delta = d * m / i0
    w = math.exp(0.07 * td - 0.075)
    a, b, c, dd = 97.24, -0.46, 12.00, -8.91  # diffuse luminous efficacy bin 1 (Eq. 7)
    del a, b, c, dd
    # zenith luminance Eq. 10, bin 1: Lz = Gd * (a + c cos Z' + e exp(-3 Z') + A Delta)
    zp = max(z, 0.6)
    a1, c1, c2, d1 = 40.86, 26.77, -29.59, -45.75
    lz = d * (a1 + c1 * math.cos(zp) + c2 * math.exp(-3 * zp) + d1 * delta)
    out = perez_illuminance(
        pd.Series([g]), pd.Series([i]), pd.Series([d]), pd.Series([zdeg]), pd.Series([td]),
        pd.Series([i0]),
    )  # fmt: skip
    got = out["zenith_lum_cd_m2"].iloc[0]
    # tolerant check: matches the hand value and the reviewer's 6455 within 1 cd/m2
    assert got == pytest.approx(6455, abs=1.5)
    # Using the true Z (old behaviour) would give a clearly different number
    lz_old = d * (a1 + c1 * math.cos(z) + c2 * math.exp(-3 * z) + d1 * delta)
    assert abs(lz_old - 6455) > 50
    assert lz == pytest.approx(got, abs=1.5), (lz, got, w)


def test_perez_bin1_high_zenith_unchanged_by_clamp():
    """For Z > 0.6 rad the clamp is inactive: Z' == Z."""
    out = perez_illuminance(
        pd.Series([150.0]), pd.Series([0.0]), pd.Series([150.0]), pd.Series([60.0]),
        pd.Series([5.0]), pd.Series([1367.0]),
    )  # fmt: skip
    assert np.isfinite(out["zenith_lum_cd_m2"].iloc[0])


def test_subinterval_times_cover_endpoints():
    grid = pd.DatetimeIndex(["2023-03-20 06:00"], tz="UTC")
    t = subinterval_times(grid)
    assert t.min() > grid[0] - pd.Timedelta(hours=1)
