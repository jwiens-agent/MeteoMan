"""Split/closure/night-zeroing (T9, D12, section 3.5, P7)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pvlib import location, solarposition

from meteoman import timegrid
from meteoman.solar import closure_ok, decompose, interval_sun, split_irradiance

SITES = [(41.98, -87.9, -6.0, 200.0), (40.4, -3.7, 1.0, 650.0), (-33.9, 151.2, 10.0, 50.0)]
LINKE = 3.0


def _clear_midpoint(lat, lon, tz, elev, start, end):
    """pvlib Ineichen clear sky evaluated at the interval midpoints (instantaneous)."""
    grid = timegrid.lst_grid(start, end, tz)
    mid = grid - pd.Timedelta(minutes=30)
    cs = location.Location(lat, lon, "UTC", elev).get_clearsky(mid, linke_turbidity=LINKE)
    cs.index = grid
    return grid, cs


@pytest.mark.parametrize(("lat", "lon", "tz", "elev"), SITES)
@pytest.mark.parametrize("window", [("2023-03-15", "2023-03-25"), ("2023-06-15", "2023-06-25")])
def test_decomposition_of_clear_sky_ghi_recovers_dni_within_10_percent(lat, lon, tz, elev, window):
    """Acceptance: DIRINT/Erbs split of clear-sky GHI -> DNI within 10 % at zenith < 60."""
    grid, cs = _clear_midpoint(lat, lon, tz, elev, *window)
    res = split_irradiance(grid, cs["ghi"], lat, lon, elevation_m=elev)
    zen = solarposition.get_solarposition(grid - pd.Timedelta(minutes=30), lat, lon, altitude=elev)[
        "zenith"
    ].to_numpy()
    sel = (zen < 60) & (cs["dni"].to_numpy() > 50)
    assert sel.sum() > 15
    rel = res.dni.to_numpy()[sel] / cs["dni"].to_numpy()[sel] - 1
    rel = np.abs(rel)
    assert rel.max() < 0.10, rel.max()
    assert res.modelled[res.model != "night"].all()  # nothing was supplied, all modelled


@pytest.mark.parametrize(("lat", "lon", "tz", "elev"), SITES)
def test_closure_holds_after_split(lat, lon, tz, elev):
    grid, cs = _clear_midpoint(lat, lon, tz, elev, "2023-03-01", "2023-03-31")
    # also feed a cloudy-looking noisy GHI so the split is not only on clear days
    rng = np.random.default_rng(7)
    ghi = cs["ghi"] * rng.uniform(0.1, 1.0, len(cs))
    for series in (cs["ghi"], ghi):
        res = split_irradiance(grid, series, lat, lon, elevation_m=elev)
        z = res.sun["zenith"]
        assert closure_ok(res.ghi, res.dni, res.dhi, z).all()
        day = z < 85
        resid = (res.ghi - (res.dni * res.sun["cos_zenith"] + res.dhi))[day].abs()
        assert (resid <= np.maximum(0.05 * res.ghi[day], 10.0)).all()
        assert (res.dni >= 0).all() and (res.dhi >= 0).all()
        assert not res.frame().isna().any().any()


def test_night_is_zero_including_input_noise():
    grid = timegrid.lst_grid("2023-06-21", "2023-06-21", 1.0)
    ghi = pd.Series(50.0, index=grid)  # junk at night
    res = split_irradiance(grid, ghi, 40.4, -3.7, elevation_m=650.0)
    night = res.sun["sun_up_fraction"] == 0
    assert night.sum() >= 6
    for col in (res.ghi, res.dni, res.dhi):
        assert (col[night] == 0).all()
    assert (res.model[night] == "night").all()
    assert not res.modelled[night].any()


def test_good_power_values_are_kept_and_not_flagged():
    grid, cs = _clear_midpoint(40.4, -3.7, 1.0, 650.0, "2023-06-20", "2023-06-22")
    sun = interval_sun(grid, 40.4, -3.7, 650.0)
    # build a self-consistent triplet at the midpoint zenith (what POWER would supply)
    dni, dhi = cs["dni"], cs["dhi"]
    ghi = dni * sun["cos_zenith"].clip(lower=0) + dhi
    res = split_irradiance(grid, ghi, 40.4, -3.7, dni=dni, dhi=dhi, elevation_m=650.0, sun=sun)
    day = res.model != "night"
    assert (res.model[day] == "kept").all()
    assert not res.modelled.any()
    np.testing.assert_allclose(res.dni[day], dni[day])
    np.testing.assert_allclose(res.dhi[day], dhi[day])


def test_inconsistent_values_are_decomposed_and_flagged_modelled():
    grid, cs = _clear_midpoint(40.4, -3.7, 1.0, 650.0, "2023-06-20", "2023-06-22")
    sun = interval_sun(grid, 40.4, -3.7, 650.0)
    ghi = cs["ghi"].copy()
    bad_dni = cs["dni"] * 2.0  # breaks closure at every sunny hour
    res = split_irradiance(
        grid, ghi, 40.4, -3.7, dni=bad_dni, dhi=cs["dhi"], elevation_m=650.0, sun=sun
    )
    sunny = (sun["zenith"] < 85) & (ghi > 50)
    assert res.modelled[sunny].all()
    assert set(res.model[sunny]) <= {"dirint", "erbs"}
    assert closure_ok(res.ghi, res.dni, res.dhi, sun["zenith"]).all()


def test_missing_dni_or_dhi_triggers_decomposition_but_missing_ghi_stays_nan():
    grid, cs = _clear_midpoint(40.4, -3.7, 1.0, 650.0, "2023-06-20", "2023-06-21")
    ghi = cs["ghi"].copy()
    noon = grid[11]
    dni = cs["dni"].copy()
    dni[noon] = np.nan
    res = split_irradiance(grid, ghi, 40.4, -3.7, dni=dni, dhi=cs["dhi"], elevation_m=650.0)
    assert res.modelled[noon]
    ghi2 = ghi.copy()
    ghi2[noon] = np.nan
    res2 = split_irradiance(grid, ghi2, 40.4, -3.7, elevation_m=650.0)
    assert res2.model[noon] == "missing"
    assert np.isnan([res2.ghi[noon], res2.dni[noon], res2.dhi[noon]]).all()
    assert not res2.modelled[noon]


def test_sunrise_interval_with_midpoint_sun_below_horizon_is_all_diffuse():
    grid = timegrid.lst_grid("2023-06-21", "2023-06-21", 1.0)
    sun = interval_sun(grid, 40.4, -3.7, 650.0)
    partial = (sun["sun_up_fraction"] > 0) & (sun["cos_zenith"] <= 0)
    assert partial.any()
    ghi = pd.Series(5.0, index=grid)
    res = split_irradiance(grid, ghi, 40.4, -3.7, elevation_m=650.0, sun=sun)
    assert (res.dni[partial] == 0).all()
    np.testing.assert_allclose(res.dhi[partial], 5.0)


def test_closure_ok_tolerance_and_85_degree_cutoff():
    z = np.array([30.0, 30.0, 30.0, 88.0, 30.0])
    cosz = np.cos(np.radians(30.0))
    ghi = pd.Series([1000.0, 1000.0, 100.0, 100.0, np.nan])
    dni = pd.Series([800.0, 800.0, 80.0, 999.0, 800.0])
    dhi = pd.Series(
        [1000 - 800 * cosz + 49.0, 1000 - 800 * cosz + 51.0, 100 - 80 * cosz + 9.0, 0.0, 300.0]
    )
    ok = closure_ok(ghi, dni, dhi, z)
    # 49 W/m2 off is inside 5 % of 1000; 51 is outside; 9 off at GHI 100 is inside the
    # 10 Wh/m2 floor; zenith 88 is not checked; NaN GHI fails
    assert list(ok) == [True, False, True, True, False]


def test_decompose_falls_back_to_erbs_where_dirint_is_nan():
    grid = timegrid.lst_grid("2023-06-21", "2023-06-21", 1.0)
    sun = interval_sun(grid, 40.4, -3.7, 650.0)
    ghi = pd.Series(300.0, index=grid)
    dni, model = decompose(ghi, sun["zenith"], sun["etr_dni"])
    assert not dni.isna().any()
    assert set(model) <= {"dirint", "erbs"}
    assert (model == "erbs").any()  # first/last interval and low sun fall back


def test_dew_point_scalar_is_accepted_by_dirint():
    grid, cs = _clear_midpoint(40.4, -3.7, 1.0, 650.0, "2023-06-20", "2023-06-22")
    res = split_irradiance(grid, cs["ghi"], 40.4, -3.7, elevation_m=650.0, dew_point_c=8.0)
    assert closure_ok(res.ghi, res.dni, res.dhi, res.sun["zenith"]).all()
