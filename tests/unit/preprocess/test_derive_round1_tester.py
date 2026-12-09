"""Tester's round-1 checks for T17 (own script; independent of the developer's tests)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from meteoman import timegrid
from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.preprocess.derive import altimeter_to_station_pressure, derive
from meteoman.preprocess.ground import (
    SOIL_DIFFUSIVITY_M2_DAY,
    ground_temperature_layers,
)
from meteoman.solar import clear_sky

SITE = Site(lat=41.98, lon=-87.9, elevation_m=200.0, tz_offset_h=-6.0, name="T")


def _hist() -> HourlyData:
    grid = timegrid.lst_grid("2023-01-01", "2023-12-31", SITE.tz_offset_h)
    h = np.arange(len(grid))
    db = 10.0 - 15.0 * np.cos(2 * np.pi * (h / 24.0 - 15) / 365)
    cs = clear_sky(grid, SITE.lat, SITE.lon, SITE.elevation_m)
    vals = pd.DataFrame(
        {
            v.DRY_BULB: db,
            v.DEW_POINT: db - 5.0,
            v.PRESSURE: 99000.0,
            v.WIND_SPEED: 3.0,
            v.WIND_DIR: 90.0,
            v.TOTAL_SKY: 6.0,
            v.OPAQUE_SKY: 4.0,
            v.GHI: cs["ghi"].to_numpy() * 0.7,
            v.DNI: np.nan,
            v.DHI: np.nan,
        },
        index=grid,
    )
    flags = pd.DataFrame(np.uint8(Flag.OBSERVED), index=grid, columns=vals.columns)
    return HourlyData(
        values=vals,
        flags=flags,
        sources={c: "synthetic" for c in vals.columns},
        qc_failed=pd.DataFrame(False, index=grid, columns=vals.columns),
    )


N = 0.190284


def _forward_altimeter_hpa(p_hpa: float, h_m: float) -> float:
    c = 1013.25**N * 0.0065 / 288.0
    q = p_hpa - 0.3
    return q * (1.0 + c * h_m / q**N) ** (1.0 / N)


def test_altimeter_1015_at_200m_and_round_trip():
    c = 1013.25**N * 0.0065 / 288.0
    exp = ((1015.0**N - c * 200.0) ** (1 / N) + 0.3) * 100.0
    assert exp == pytest.approx(99146.02, abs=0.01)
    got = float(altimeter_to_station_pressure(101500.0, 200.0))
    assert got == pytest.approx(99146.02, abs=0.01)
    for a_hpa in (990.0, 1013.25, 1030.0):
        for h in (0.0, 200.0, 1500.0):
            p = float(altimeter_to_station_pressure(a_hpa * 100, h)) / 100
            assert _forward_altimeter_hpa(p, h) == pytest.approx(a_hpa, abs=1e-9)


def test_diffusivity_conversion():
    expect = 0.025 * 0.3048**2 * 24  # ft2/h -> m2/day
    assert expect == pytest.approx(0.0557418, abs=1e-7)
    assert SOIL_DIFFUSIVITY_M2_DAY == pytest.approx(expect, rel=1e-6)


def test_kusuda_two_depths_new_constant():
    monthly = [-4, -2, 3, 9, 15, 21, 24, 23, 18, 11, 4, -1.0]
    layers = {x.depth_m: x for x in ground_temperature_layers(monthly)}
    # Independent fit: least squares on month-mean of the sinusoid, then Kusuda at mid-month.
    edges = np.cumsum([0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
    w = 2 * math.pi / 365
    rows = []
    for a, b in zip(edges[:-1], edges[1:], strict=True):
        rows.append(
            [
                1,
                (math.sin(w * b) - math.sin(w * a)) / (w * (b - a)),
                (math.cos(w * a) - math.cos(w * b)) / (w * (b - a)),
            ]
        )
    tm, ca, sb = np.linalg.lstsq(np.array(rows), np.array(monthly), rcond=None)[0]
    amp = math.hypot(ca, sb)
    t0 = (math.atan2(-sb, -ca) / w) % 365
    alpha = 0.025 * 0.3048**2 * 24
    mid = (edges[:-1] + edges[1:]) / 2
    for z in (0.5, 4.0):
        damp = math.exp(-z * math.sqrt(math.pi / (365 * alpha)))
        lag = z / 2 * math.sqrt(365 / (math.pi * alpha))
        exp = [tm - amp * damp * math.cos(w * (t - t0 - lag)) for t in mid]
        assert list(layers[z].monthly_c) == pytest.approx(exp, abs=0.006)
    # New constant must differ visibly from the old one at 4 m.
    old = 0.25 * 0.3048**2
    d_old = math.exp(-4 * math.sqrt(math.pi / (365 * old)))
    d_new = math.exp(-4 * math.sqrt(math.pi / (365 * alpha)))
    assert abs(d_new - d_old) > 0.05


def _noon_hours(h):
    idx = h.values.index
    return idx[(idx.month == 6) & (idx.day == 21) & (idx.hour >= 17) & (idx.hour <= 19)]


def test_regression_a_ghi_observed_dni_dhi_modelled():
    h = _hist()
    hrs = _noon_hours(h)
    h.values.loc[hrs, v.GHI] = 700.0
    h.values[v.DNI] = np.nan
    h.values[v.DHI] = np.nan
    h.flags[v.DNI] = np.uint8(Flag.MISSING)
    h.flags[v.DHI] = np.uint8(Flag.MISSING)
    out = derive(h, SITE)
    assert (out.values.loc[hrs, v.GHI] == 700.0).all()
    assert (out.flags.loc[hrs, v.GHI] == np.uint8(Flag.OBSERVED)).all()
    assert out.values.loc[hrs, [v.DNI, v.DHI]].notna().all().all()
    assert (out.flags.loc[hrs, v.DNI] == np.uint8(Flag.MODELLED)).all()
    assert (out.flags.loc[hrs, v.DHI] == np.uint8(Flag.MODELLED)).all()


def test_regression_b_nan_split_flagged_missing():
    h = _hist()
    hrs = _noon_hours(h)
    h.values.loc[hrs, v.GHI] = np.nan
    h.values.loc[hrs, v.DNI] = 600.0
    h.values.loc[hrs, v.DHI] = 150.0
    h.flags[v.DNI] = np.uint8(Flag.OBSERVED)
    h.flags[v.DHI] = np.uint8(Flag.OBSERVED)
    out = derive(h, SITE)
    assert out.values.loc[hrs, [v.DNI, v.DHI]].isna().all().all()
    assert (out.flags.loc[hrs, v.DNI] == np.uint8(Flag.MISSING)).all()
    assert (out.flags.loc[hrs, v.DHI] == np.uint8(Flag.MISSING)).all()


def test_night_zeroing_derived_and_exact_zero_keeps_flag():
    h = _hist()
    idx = h.values.index
    nights = idx[(idx.month == 6) & (idx.day == 21) & (idx.hour == 7)]
    h.values.loc[nights, v.GHI] = 5.0
    h.values[v.DNI] = np.nan
    h.values[v.DHI] = np.nan
    h.values.loc[nights[0] + pd.Timedelta(hours=1), v.GHI] = 0.0
    h.flags.loc[nights[0] + pd.Timedelta(hours=1), v.GHI] = np.uint8(Flag.INTERPOLATED)
    out = derive(h, SITE)
    assert (out.values.loc[nights, v.GHI] == 0.0).all()
    assert (out.flags.loc[nights, v.GHI] == np.uint8(Flag.DERIVED)).all()
    t1 = nights[0] + pd.Timedelta(hours=1)
    assert out.flags.loc[t1, v.GHI] == np.uint8(Flag.INTERPOLATED)


@pytest.mark.parametrize("col", [v.DRY_BULB, v.DEW_POINT])
def test_missing_required_column_raises_naming_it(col):
    h = _hist()
    h = HourlyData(
        h.values.drop(columns=[col]),
        h.flags.drop(columns=[col]),
        h.sources,
        h.qc_failed.drop(columns=[col]),
    )
    with pytest.raises(ValueError, match=col):
        derive(h, SITE)
    assert col not in h.values.columns
