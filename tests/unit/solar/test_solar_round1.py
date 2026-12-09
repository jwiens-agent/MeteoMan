"""Round-1 fixes for T9: whole-interval night, pressure Series alignment, Perez Eq. (10)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from pvlib import location, solarposition

from meteoman.solar import decompose, interval_sun, perez_illuminance, split_irradiance

SITES = [(0.0, 2.0), (41.98, -87.9), (40.4, -3.7), (-33.9, 151.2)]


def _events(lat: float, lon: float, kind: str) -> list[pd.Timestamp]:
    """SPA sunrises in the last 5 min of an hour, or sunsets in the first 5 min."""
    days = pd.date_range("2023-01-01", periods=120, freq="D", tz="UTC")
    times = solarposition.sun_rise_set_transit_spa(days, lat, lon)[kind]
    minute = times.dt.minute + times.dt.second / 60.0
    # Stay 1.5 min away from the hour so SPA event and apparent-elevation edge agree.
    sel = (minute >= 55) & (minute < 58.5) if kind == "sunrise" else (minute > 1.5) & (minute < 5)
    return list(times[sel].iloc[:3])


@pytest.mark.parametrize(("lat", "lon"), SITES)
@pytest.mark.parametrize("kind", ["sunrise", "sunset"])
def test_sunrise_or_sunset_at_interval_edge_is_not_night_and_ghi_kept(lat, lon, kind):
    events = _events(lat, lon, kind)
    assert events, "no SPA event in the edge window for this site; pick another window"
    for ev in events:
        # sunrise at hh:5x belongs to the interval ending (hh+1):00; sunset at hh:0x as well
        end = ev.floor("h") + pd.Timedelta(hours=1)
        grid = pd.date_range(end - pd.Timedelta(hours=3), end + pd.Timedelta(hours=3), freq="h")
        ghi = pd.Series(20.0, index=grid)
        res = split_irradiance(grid, ghi, lat, lon)
        assert bool(res.sun.loc[end, "sun_up"]), (ev, "sun_up")
        assert res.model.loc[end] != "night", ev
        assert res.ghi.loc[end] == 20.0, ev
        assert res.sun.loc[end, "etr_dni"] > 0


def test_equatorial_equinox_probe_from_architect():
    grid = pd.DatetimeIndex(["2023-03-20 06:00"], tz="UTC")
    res = split_irradiance(grid, [20.0], 0.0, 2.0)
    assert res.model.iloc[0] != "night"
    assert res.ghi.iloc[0] == 20.0


def test_interval_wholly_dark_is_still_night():
    grid = pd.DatetimeIndex(["2023-03-20 02:00", "2023-03-20 03:00"], tz="UTC")
    res = split_irradiance(grid, [5.0, 5.0], 0.0, 2.0)
    assert (res.model == "night").all()
    assert (res.ghi == 0.0).all()
    assert not res.sun["sun_up"].any()
    assert (res.sun["etr_dni"] == 0).all()


def test_sun_up_covers_the_sample_based_fraction():
    grid = pd.date_range("2023-06-20 00:00", periods=48, freq="h", tz="UTC")
    sun = interval_sun(grid, 41.98, -87.9, 200.0)
    assert (sun["sun_up"] | (sun["sun_up_fraction"] == 0)).all()
    assert sun["sun_up"][sun["sun_up_fraction"] > 0].all()


def _chicago_clear(hours: int = 48):
    loc = location.Location(41.98, -87.9, "UTC", 200.0)
    grid = pd.date_range("2023-06-20 01:00", periods=hours, freq="h", tz="UTC")
    cs = loc.get_clearsky(grid - pd.Timedelta(minutes=30), linke_turbidity=3.0)
    ghi = pd.Series(cs["ghi"].to_numpy(), index=grid)
    sun = interval_sun(grid, 41.98, -87.9, 200.0)
    return grid, ghi, sun


def test_pressure_series_and_scalar_give_identical_dni_and_model():
    grid, ghi, sun = _chicago_clear()
    z, i0 = sun["zenith"], sun["etr_dni"]
    dni_s, model_s = decompose(ghi, z, i0, pressure_pa=99000.0)
    dni_v, model_v = decompose(ghi, z, i0, pressure_pa=pd.Series(99000.0, index=grid))
    day = ((ghi > 0) & (sun["zenith"] < 80)).to_numpy()
    assert day.sum() >= 20
    assert (model_s[day] == "dirint").all()
    assert (model_v[day] == "dirint").all()
    pd.testing.assert_series_equal(dni_s, dni_v)
    pd.testing.assert_series_equal(model_s, model_v)


def test_pressure_series_through_split_irradiance_matches_scalar():
    grid, ghi, _ = _chicago_clear()
    a = split_irradiance(grid, ghi, 41.98, -87.9, None, None, 200.0, pressure_pa=99000.0)
    b = split_irradiance(
        grid, ghi, 41.98, -87.9, None, None, 200.0, pressure_pa=pd.Series(99000.0, index=grid)
    )
    pd.testing.assert_series_equal(a.dni, b.dni)
    assert (b.model[b.sun["zenith"] < 80] == "dirint").all()


def test_pressure_series_nan_falls_back_to_default_not_erbs():
    grid, ghi, sun = _chicago_clear()
    p = pd.Series(99000.0, index=grid)
    p.iloc[10] = np.nan
    _, model = decompose(ghi, sun["zenith"], sun["etr_dni"], pressure_pa=p)
    assert (model[(sun["zenith"] < 80).to_numpy()] == "dirint").all()


def test_dew_point_series_is_aligned_to_the_grid():
    grid, ghi, sun = _chicago_clear()
    td_s = 10.0
    dni_s, _ = decompose(ghi, sun["zenith"], sun["etr_dni"], 99000.0, td_s)
    dni_v, _ = decompose(ghi, sun["zenith"], sun["etr_dni"], 99000.0, pd.Series(td_s, index=grid))
    pd.testing.assert_series_equal(dni_s, dni_v)


def test_perez_bin1_low_zenith_overcast_uses_zprime():
    """GHI/DNI/DHI = 120/1/120, Z = 20 deg, Td = 8 C, I0 = 1367 -> ~6455 cd/m2.

    eps: Z = 0.349066 rad, kappa Z^3 = 1.041 * 0.042534 = 0.044278;
    eps = ((120 + 1)/120 + 0.044278) / 1.044278 = 1.0080 -> bin 1 (<= 1.065).
    m = 1 / (cos 20 + 0.15 (93.885 - 20)^-1.253) = 1 / (0.939693 + 0.000684) = 1.06340,
    Delta = 120 * 1.06340 / 1367 = 0.093349.
    Table 4 bin 1: a = 40.86, c = 26.77, c' = -29.59, d = -45.75.
    Z' = max(0.349066, 0.6) = 0.6:  cos Z' = 0.825336, exp(-3 Z') = exp(-1.8) = 0.165299.
    Lz = 120 * (40.86 + 26.77 * 0.825336 - 29.59 * 0.165299 - 45.75 * 0.093349)
       = 120 * (40.86 + 22.0937 - 4.8912 - 4.2707) = 120 * 53.7918 = 6455.
    """
    z_rad = math.radians(20.0)
    eps = ((120 + 1) / 120 + 1.041 * z_rad**3) / (1 + 1.041 * z_rad**3)
    assert 1.0 <= eps <= 1.065
    m = 1 / (math.cos(z_rad) + 0.15 * (93.885 - 20.0) ** -1.253)
    delta = 120 * m / 1367.0
    zp = max(z_rad, 0.6)
    expected = 120 * (40.86 + 26.77 * math.cos(zp) - 29.59 * math.exp(-3 * zp) - 45.75 * delta)
    assert expected == pytest.approx(6455, abs=1)
    out = perez_illuminance(
        pd.Series([120.0]),
        pd.Series([1.0]),
        pd.Series([120.0]),
        pd.Series([20.0]),
        pd.Series([8.0]),
        pd.Series([1367.0]),
    )
    assert out["zenith_lum_cd_m2"].iloc[0] == pytest.approx(expected, rel=1e-9)
    assert out["zenith_lum_cd_m2"].iloc[0] == pytest.approx(6455, abs=1)
