"""Round-2 fixes for T9: per-row endpoints and the exact whole-interval (transit) test."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pvlib import solarposition

from meteoman.solar import decompose, interval_sun, split_irradiance
from meteoman.solar.position import _nearest_transit


def _utc(*stamps: str) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(list(stamps), tz="UTC")


@pytest.mark.parametrize(
    ("row", "extra"),
    [("2023-03-20 06:00", "2023-03-21 03:00"), ("2023-03-20 03:00", "2023-03-20 12:00")],
)
def test_row_independent_of_non_adjacent_rows(row, extra):
    alone = interval_sun(_utc(row), 0.0, 2.0)
    both = interval_sun(_utc(row, extra).sort_values(), 0.0, 2.0)
    a, b = alone.iloc[0], both.loc[pd.Timestamp(row, tz="UTC")]
    assert bool(a["sun_up"]) == bool(b["sun_up"])
    assert a["etr_dni"] == b["etr_dni"]
    # Row 05-06 UTC at the equator is sunrise (up); 02-03 is night.
    assert bool(a["sun_up"]) == (row.endswith("06:00"))


def test_polar_grazing_noon_row_kept_contiguous_grid():
    grid = pd.date_range("2023-12-21 10:00", "2023-12-21 15:00", freq="h", tz="UTC")
    sun = interval_sun(grid, 67.1303, -5.0)
    row = pd.Timestamp("2023-12-21 13:00", tz="UTC")
    assert bool(sun.loc[row, "sun_up"])
    res = split_irradiance(grid, np.full(len(grid), 5.0), 67.1303, -5.0)
    assert res.ghi.loc[row] == 5.0
    assert res.model.loc[row] != "night"


@pytest.mark.parametrize("lon", [179.9, -179.9, 180.0, -180.0])
def test_nearest_transit_across_date_line(lon):
    # Upper transit near +-180 deg lon is close to 00:00 UTC; the nearest one to a
    # midpoint just after midnight may be on the previous day (lon>0) or the next.
    mids = pd.DatetimeIndex(["2023-06-01 00:30", "2023-06-01 23:30", "2023-06-01 12:00"], tz="UTC")
    got = _nearest_transit(mids, lon)
    ref = solarposition.sun_rise_set_transit_spa(
        pd.date_range("2023-05-30", "2023-06-03", freq="D", tz="UTC"), 10.0, lon
    )["transit"]
    for m, g in zip(mids, got, strict=True):
        best = min(ref, key=lambda t: abs(t - m))
        assert abs((g - best).total_seconds()) < 120
        assert abs((g - m).total_seconds()) <= 12 * 3600


@pytest.mark.parametrize("lon", [179.9, -179.9])
def test_date_line_midday_rows_up_night_rows_down(lon):
    grid = pd.date_range("2023-03-20 00:00", periods=48, freq="h", tz="UTC")[1:]
    sun = interval_sun(grid, 0.0, lon)
    ref = solarposition.get_solarposition(
        pd.date_range("2023-03-19 23:00", "2023-03-21 23:00", freq="1min", tz="UTC"),
        0.0,
        lon,
        method="nrel_numpy",
    )["apparent_zenith"]
    for end, up in sun["sun_up"].items():
        window = ref[end - pd.Timedelta(hours=1) : end]
        assert up == bool((window < 90.0).any())


def test_pressure_dew_series_reversed_varying_alignment():
    grid = pd.date_range("2023-06-21 12:00", periods=6, freq="h", tz="UTC")
    sun = interval_sun(grid, 40.4, -3.7, 650.0)
    ghi = pd.Series([700.0, 720.0, 740.0, 730.0, 700.0, 650.0], index=grid)
    p = pd.Series(np.linspace(94000.0, 95000.0, 6), index=grid)
    td = pd.Series(np.linspace(5.0, 10.0, 6), index=grid)
    fwd = decompose(ghi, sun["zenith"], sun["etr_dni"], p, td)
    rev = decompose(ghi, sun["zenith"], sun["etr_dni"], p[::-1], td[::-1])
    np.testing.assert_allclose(fwd[0].to_numpy(), rev[0].to_numpy())
    assert list(fwd[1]) == list(rev[1])
