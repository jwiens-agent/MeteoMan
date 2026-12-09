"""Tester round 3 for T9: independent SPA scans for false night, probe boundary."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pvlib import solarposition

from meteoman.solar import interval_sun, split_irradiance
from meteoman.solar.position import HORIZON_TOL_DEG

HOUR = pd.Timedelta(hours=1)


def _scan_elev(grid: pd.DatetimeIndex, lat: float, lon: float, step: str) -> pd.Series:
    scan = pd.date_range(grid[0] - HOUR, grid[-1], freq=step)
    pos = solarposition.get_solarposition(scan, lat, lon, method="nrel_numpy")
    return pd.Series(90.0 - pos["apparent_zenith"].to_numpy(), index=scan)


# Latitudes and dates not used by the developer tests (89.5N, 88.75N, Mar 14-16).
CASES = [
    (84.0, 30.0, "2024-02-20", "2024-02-26"),  # polar-night exit, 10 s
    (75.0, -100.0, "2024-01-25", "2024-01-31"),  # Arctic return of the sun
    (-80.0, 120.0, "2024-08-28", "2024-09-03"),  # southern polar transition
    (89.9, 0.0, "2024-09-21", "2024-09-25"),  # near-pole equinox, 60 s
]


@pytest.mark.parametrize(("lat", "lon", "d0", "d1"), CASES)
def test_no_false_night_independent_scan(lat, lon, d0, d1):
    grid = pd.date_range(f"{d0} 01:00", f"{d1} 00:00", freq="h", tz="UTC")
    step = "60s" if lat > 89 else "10s"
    elev = _scan_elev(grid, lat, lon, step)
    sun = interval_sun(grid, lat, lon)
    bad, false_day = [], []
    for end in grid:
        mx = elev.loc[end - HOUR : end].max()
        up = bool(sun.loc[end, "sun_up"])
        if mx > 0 and not up:
            bad.append((str(end), mx))
        if up and mx < -(HORIZON_TOL_DEG + 0.01):
            false_day.append((str(end), mx))
    assert not bad, bad[:5]
    assert not false_day, false_day[:5]


def test_night_row_below_tolerance_zeroed_ghi_via_scan():
    grid = pd.DatetimeIndex(["2024-01-05 12:00"], tz="UTC")
    lat, lon = 69.40905, -5.0
    assert _scan_elev(grid, lat, lon, "10s").max() < -0.06
    res = split_irradiance(grid, np.array([5.0]), lat, lon)
    assert res.ghi.iloc[0] == 0.0
    assert res.model.iloc[0] == "night"
