"""AC7 at unit level, solar position, extraterrestrial radiation and sun-up fraction (T9)."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest
from pvlib import solarposition

from meteoman import timegrid
from meteoman.solar import clear_sky, interval_sun, solar_noon_lst_hour, solar_position
from meteoman.solar.position import interval_midpoints, subinterval_times

# (label, lat, lon, tz offset): the three AC7 longitudes plus a fractional-offset zone.
SITES = [
    ("chicago", 41.98, -87.9, -6.0),
    ("madrid", 40.4, -3.7, 1.0),
    ("sydney", -33.9, 151.2, 10.0),
    ("india", 20.0, 82.5, 5.5),
]
DAYS = ["2023-01-15", "2023-03-20", "2023-06-21", "2023-09-23", "2023-12-21"]


def _transit_lst_hour(day: str, lat: float, lon: float, tz: float) -> float:
    """Independent solar-noon time from the SPA transit, as LST clock hours."""
    zone = dt.timezone(dt.timedelta(hours=tz))
    times = pd.DatetimeIndex([day]).tz_localize(zone)
    transit = solarposition.sun_rise_set_transit_spa(times, lat, lon)["transit"].iloc[0]
    lst = transit.tz_convert("UTC").tz_localize(None) + pd.Timedelta(hours=tz)
    return lst.hour + lst.minute / 60 + lst.second / 3600


@pytest.mark.parametrize(("name", "lat", "lon", "tz"), SITES)
@pytest.mark.parametrize("day", DAYS)
def test_ac7_peak_ghi_hour_contains_solar_noon_lst(name, lat, lon, tz, day):
    """AC7: on a clear day the max-GHI EPW hour is the hour containing solar noon (LST)."""
    grid = timegrid.lst_grid(day, day, tz)
    ghi = clear_sky(grid, lat, lon, 100.0)["ghi"]
    _, _, _, hour = timegrid.epw_fields(grid, tz)
    peak_hour = int(hour[int(np.argmax(ghi.to_numpy()))])

    noon = _transit_lst_hour(day, lat, lon, tz)
    assert peak_hour == int(np.floor(noon)) + 1, (name, day, noon, peak_hour)

    # the closed-form helper agrees with SPA to within 3 minutes
    doy = pd.Timestamp(day).day_of_year
    assert abs(float(solar_noon_lst_hour(doy, lon, tz)[0]) - noon) * 60 < 3.0


def test_ac7_sites_are_not_all_at_hour_13():
    """Guard against a vacuous test: the sites land in different EPW hours."""
    hours = set()
    for _, _, lon, tz in SITES:
        hours.add(int(np.floor(solar_noon_lst_hour(80, lon, tz)[0])) + 1)
    assert len(hours) >= 3


def test_interval_midpoints_and_substeps():
    grid = timegrid.lst_grid("2023-03-20", "2023-03-20", -6.0)
    assert (grid - interval_midpoints(grid) == pd.Timedelta(minutes=30)).all()
    sub = subinterval_times(grid[:2], 6)
    assert len(sub) == 12
    assert sub[0] == grid[0] - pd.Timedelta(minutes=55)
    assert sub[5] == grid[0] - pd.Timedelta(minutes=5)
    assert sub[6] == grid[1] - pd.Timedelta(minutes=55)


def test_solar_position_at_midpoint_matches_pvlib():
    grid = timegrid.lst_grid("2023-06-21", "2023-06-21", 1.0)
    pos = solar_position(grid, 40.4, -3.7, 650.0)
    ref = solarposition.get_solarposition(
        grid - pd.Timedelta(minutes=30), 40.4, -3.7, altitude=650.0, method="nrel_numpy"
    )
    assert pos.index.equals(grid)
    np.testing.assert_allclose(pos["zenith"], ref["zenith"])
    np.testing.assert_allclose(pos["azimuth"], ref["azimuth"])


def test_interval_sun_rejects_non_utc_grid():
    with pytest.raises(ValueError, match="UTC"):
        interval_sun(pd.date_range("2023-01-01", periods=3, freq="h"), 0.0, 0.0)


def test_etr_horizontal_and_normal():
    grid = timegrid.lst_grid("2023-03-20", "2023-03-20", 0.0)
    sun = interval_sun(grid, 0.0, 0.0)  # equator, equinox, Greenwich
    # I0 in March is near 1367 * 1.008 (Spencer); equator equinox noon sun is overhead
    noon = sun.loc[grid[11]]  # interval 11:00-12:00, centred 11:30
    assert noon["etr_dni"] == pytest.approx(1367 * 1.0084, rel=0.01)
    assert noon["etr_horiz"] <= noon["etr_dni"]
    assert noon["etr_horiz"] == pytest.approx(noon["etr_dni"] * 0.97, rel=0.03)
    # night: nothing
    night = sun.iloc[0]  # 00:00-01:00
    assert night["sun_up_fraction"] == 0 and night["etr_dni"] == 0 and night["etr_horiz"] == 0
    # daily ETR horizontal at the equator on the equinox ~ I0 * 24/pi = 10 530 Wh/m2
    assert sun["etr_horiz"].sum() == pytest.approx(1367 * 1.0084 * 24 / np.pi, rel=0.02)


def test_sun_up_fraction_partial_at_sunrise_and_never_negative():
    grid = timegrid.lst_grid("2023-06-21", "2023-06-21", 1.0)
    sun = interval_sun(grid, 40.4, -3.7, 650.0)
    frac = sun["sun_up_fraction"]
    assert ((frac >= 0) & (frac <= 1)).all()
    assert ((frac > 0) & (frac < 1)).sum() >= 2  # sunrise and sunset hours
    assert (sun["etr_horiz"] >= 0).all()
    # an interval with the sun up for part of it has ETR horizontal even if the
    # midpoint sun is below the horizon
    partial = sun[(frac > 0) & (sun["zenith"] > 90)]
    if len(partial):
        assert (partial["etr_horiz"] >= 0).all() and (partial["etr_dni"] > 0).all()


def test_polar_night_has_no_sun_and_midnight_sun_has_all():
    grid = timegrid.lst_grid("2023-12-21", "2023-12-21", 1.0)
    assert (interval_sun(grid, 78.0, 15.0)["sun_up_fraction"] == 0).all()
    grid = timegrid.lst_grid("2023-06-21", "2023-06-21", 1.0)
    assert (interval_sun(grid, 78.0, 15.0)["sun_up_fraction"] == 1).all()


def test_clear_sky_basic_properties():
    grid = timegrid.lst_grid("2023-06-21", "2023-06-21", -6.0)
    cs = clear_sky(grid, 41.98, -87.9, 200.0)
    assert list(cs.columns) == ["ghi", "dni", "dhi"]
    assert (cs >= 0).all().all()
    assert cs["ghi"].max() > 800
    assert cs["ghi"].iloc[:3].sum() == 0  # LST 01-03h
    # closure of the Ineichen output itself, at the midpoint zenith
    sun = interval_sun(grid, 41.98, -87.9, 200.0)
    resid = cs["ghi"] - (cs["dni"] * sun["cos_zenith"].clip(lower=0) + cs["dhi"])
    day = sun["zenith"] < 80
    assert (resid[day].abs() < 0.06 * cs["ghi"][day]).all()
    # a higher Linke turbidity lowers the beam
    hazy = clear_sky(grid, 41.98, -87.9, 200.0, linke_turbidity=6.0)
    assert hazy["dni"].max() < cs["dni"].max()
