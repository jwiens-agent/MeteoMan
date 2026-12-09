"""Round-3 fixes for T9: conservative three-probe sun_up with HORIZON_TOL_DEG."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pvlib import solarposition

from meteoman.solar import interval_sun, split_irradiance
from meteoman.solar.position import _HOUR, HORIZON_TOL_DEG, _nearest_transit


def _probe_max_elevation(grid: pd.DatetimeIndex, lat: float, lon: float) -> np.ndarray:
    start = grid - _HOUR
    transit = _nearest_transit(grid - _HOUR / 2, lon)
    clamped = pd.DatetimeIndex(
        np.clip(
            transit.tz_localize(None).to_numpy(),
            start.tz_localize(None).to_numpy(),
            grid.tz_localize(None).to_numpy(),
        )
    ).tz_localize("UTC")
    best = np.full(len(grid), -90.0)
    for probe in (start, grid, clamped):
        pos = solarposition.get_solarposition(probe, lat, lon, method="nrel_numpy")
        best = np.maximum(best, 90.0 - pos["apparent_zenith"].to_numpy())
    return best


def test_tolerance_constant():
    assert HORIZON_TOL_DEG == 0.05


@pytest.mark.parametrize(
    ("lat", "stamp"),
    [(69.40905, "2024-01-15 13:00"), (88.74769, "2024-03-15 13:00")],
)
def test_architect_rows_keep_ghi(lat, stamp):
    grid = pd.DatetimeIndex([stamp], tz="UTC")
    assert bool(interval_sun(grid, lat, -5.0)["sun_up"].iloc[0])
    res = split_irradiance(grid, np.array([5.0]), lat, -5.0)
    assert res.ghi.iloc[0] == 5.0
    assert res.model.iloc[0] != "night"


def test_row_below_tolerance_is_still_night():
    lat, lon = 69.40905, -5.0
    grid = pd.date_range("2024-01-05 00:00", "2024-01-15 00:00", freq="h", tz="UTC")[1:]
    pmax = _probe_max_elevation(grid, lat, lon)
    cand = np.where((pmax < -0.06) & (pmax > -1.0))[0]
    assert len(cand) > 0
    row = grid[[cand[0]]]
    assert _probe_max_elevation(row, lat, lon)[0] < -0.06
    assert not bool(interval_sun(row, lat, lon)["sun_up"].iloc[0])
    res = split_irradiance(row, np.array([5.0]), lat, lon)
    assert res.ghi.iloc[0] == 0.0
    assert res.model.iloc[0] == "night"


@pytest.mark.parametrize(
    ("lat", "lon", "start", "end"),
    [
        (89.5, 179.5, "2024-03-10 01:00", "2024-03-25 00:00"),  # window crosses the horizon
        (88.74769, -5.0, "2024-03-14 01:00", "2024-03-17 00:00"),
    ],
)
def test_no_false_night_property(lat, lon, start, end):
    grid = pd.date_range(start, end, freq="h", tz="UTC")
    sun = interval_sun(grid, lat, lon)
    scan = pd.date_range(grid[0] - _HOUR, grid[-1], freq="60s")
    pos = solarposition.get_solarposition(scan, lat, lon, method="nrel_numpy")
    elev = pd.Series(90.0 - pos["apparent_zenith"].to_numpy(), index=scan)
    positive = [end for end in grid if elev.loc[end - _HOUR : end].max() > 0]
    assert positive, "independent scan found no positive-elevation hours"
    for end in positive:
        assert bool(sun.loc[end, "sun_up"]), end
