"""Tester probes for T9 round 2: architect's probe table and an independent 10 s SPA scan."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pvlib import solarposition

from meteoman.solar import interval_sun, split_irradiance
from meteoman.solar.position import HORIZON_TOL_DEG


def _utc(*stamps: str) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(list(stamps), tz="UTC")


def _scan_up(end: pd.Timestamp, lat: float, lon: float) -> tuple[bool, float]:
    """Independent truth: 10 s SPA samples over [end - 1 h, end], apparent zenith < 90."""
    t = pd.date_range(end - pd.Timedelta(hours=1), end, freq="10s")
    z = solarposition.get_solarposition(
        t, lat, lon, altitude=0.0, pressure=None, temperature=12.0, method="nrel_numpy"
    )
    return bool((z.apparent_zenith < 90).any()), float(z.apparent_zenith.min())


# Allowance for the 10 s scan step and probe-vs-scan maximum (tester round 3).
SCAN_ALLOW_DEG = 0.01

# (grid, lat, lon, expected sun_up) -- rows of the architect's table
TABLE = [
    (("2023-03-20 06:00",), 0.0, 2.0, True),
    (("2023-03-20 06:00", "2023-03-21 03:00"), 0.0, 2.0, True),
    (("2023-03-20 03:00",), 0.0, 2.0, False),
    (("2023-03-20 03:00", "2023-03-20 12:00"), 0.0, 2.0, False),
]


@pytest.mark.parametrize(("stamps", "lat", "lon", "expected"), TABLE)
def test_architect_table_rows(stamps, lat, lon, expected):
    grid = _utc(*stamps)
    res = interval_sun(grid, lat, lon)
    first = res.iloc[0]
    assert bool(first["sun_up"]) == expected
    assert bool(first["etr_dni"] > 1300) == expected
    if not expected:
        assert first["etr_dni"] == 0
    assert bool(first["sun_up"]) == _scan_up(grid[0], lat, lon)[0]


def test_architect_polar_row_contiguous_grid():
    grid = pd.date_range("2023-12-21 10:00", "2023-12-21 15:00", freq="h", tz="UTC")
    res = interval_sun(grid, 67.1303, -5.0)
    row = pd.Timestamp("2023-12-21 13:00", tz="UTC")
    assert bool(res.loc[row, "sun_up"])
    assert _scan_up(row, 67.1303, -5.0)[0]
    ghi = split_irradiance(grid, np.full(len(grid), 3.0), 67.1303, -5.0).ghi
    assert ghi.loc[row] == 3.0


@pytest.mark.parametrize(
    ("lat", "lon"),
    [
        (66.0, 20.0),  # polar, just misses the horizon (min zenith ~90.15)
        (66.3, 20.0),  # polar, grazes above the horizon (min zenith ~89.55)
        (66.5, 20.0),
        (66.2, -178.0),  # date line, west side
        (66.4, 179.5),  # date line, east side
        (45.0, 10.0),  # sunrise and sunset at mid-latitude
        (-33.9, 151.2),  # southern hemisphere
    ],
)
def test_sun_up_matches_10s_scan(lat, lon):
    grid = pd.date_range("2023-12-19", "2023-12-23 23:00", freq="h", tz="UTC")
    res = interval_sun(grid, lat, lon)
    # Round 3: no false night; a false day is allowed only within HORIZON_TOL_DEG.
    bad = []
    for end in grid:
        up, zmin = _scan_up(end, lat, lon)
        got = bool(res.loc[end, "sun_up"])
        if (up and not got) or (got and not up and zmin >= 90.0 + HORIZON_TOL_DEG + SCAN_ALLOW_DEG):
            bad.append(str(end))
    assert not bad, bad[:5]


@pytest.mark.parametrize(("lat", "lon"), [(45.0, 10.0), (66.3, 20.0), (0.0, 179.9)])
def test_rows_independent_of_random_neighbours(lat, lon):
    full = pd.date_range("2023-06-01", "2023-06-03 23:00", freq="h", tz="UTC")
    ref = interval_sun(full, lat, lon)
    rng = np.random.default_rng(7)
    for _ in range(5):
        keep = full[np.sort(rng.choice(len(full), size=12, replace=False))]
        sub = interval_sun(keep, lat, lon)
        assert (sub["sun_up"].to_numpy() == ref.loc[keep, "sun_up"].to_numpy()).all()
        assert np.allclose(sub["etr_dni"], ref.loc[keep, "etr_dni"])
