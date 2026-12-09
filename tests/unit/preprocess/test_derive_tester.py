"""Tester's independent checks for T17 (own formulas, not the code under test).

Reference formulas:
* Kusuda (1965) / EnergyPlus Auxiliary Programs, CalcSoilSurfTemp:
  T(z,t) = Tm - As*exp(-z*sqrt(pi/(365*a)))*cos(2*pi/365*(t - t0 - z/2*sqrt(365/(pi*a))))
* Altimeter to station pressure (NWS): P = (A^n - K*H)^(1/n), n = 0.190284, K = 8.417286e-5
  (hPa, metres).
* Clark-Allen sky IR as in EnergyPlus weather converter.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from pvlib import solarposition

from meteoman import timegrid
from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.preprocess.derive import ALTIMETER, altimeter_to_station_pressure, derive
from meteoman.preprocess.ground import ground_temperature_layers, monthly_mean_dry_bulb
from meteoman.solar import clear_sky

SITE = Site(lat=41.98, lon=-87.9, elevation_m=200.0, tz_offset_h=-6.0, name="T")
ALPHA = 0.025 * 0.09290304 * 24


def _hist(extra=None) -> HourlyData:
    grid = timegrid.lst_grid("2023-01-01", "2023-12-31", SITE.tz_offset_h)
    n = len(grid)
    h = np.arange(n)
    db = 10.0 - 15.0 * np.cos(2 * np.pi * (h / 24.0 - 15) / 365) + 4 * np.sin(2 * np.pi * h / 24)
    cs = clear_sky(grid, SITE.lat, SITE.lon, SITE.elevation_m)
    k = 0.6 + 0.3 * np.sin(h / 29.0) ** 2
    vals = pd.DataFrame(
        {
            v.DRY_BULB: db,
            v.DEW_POINT: db - 5.0,
            v.PRESSURE: 99000.0,
            v.WIND_SPEED: 3.0,
            v.WIND_DIR: 90.0,
            v.TOTAL_SKY: 6.0,
            v.OPAQUE_SKY: 4.0,
            v.GHI: cs["ghi"].to_numpy() * k,
        },
        index=grid,
    )
    if extra:
        for c, x in extra.items():
            vals[c] = x
    flags = pd.DataFrame(np.uint8(Flag.OBSERVED), index=grid, columns=vals.columns)
    return HourlyData(
        values=vals,
        flags=flags,
        sources={c: "synthetic" for c in vals.columns},
        qc_failed=pd.DataFrame(False, index=grid, columns=vals.columns),
    )


@pytest.fixture(scope="module")
def pair():
    h = _hist()
    return h, derive(h, SITE)


def _pos(grid, offset_min):
    t = grid + pd.Timedelta(minutes=offset_min)
    return solarposition.get_solarposition(t, SITE.lat, SITE.lon, altitude=SITE.elevation_m)


def test_closure_every_daytime_hour_pvlib_zenith(pair):
    h, out = pair
    grid = h.values.index
    p = _pos(grid, -30)
    day = (p["apparent_zenith"] < 85.0).to_numpy()
    assert day.sum() > 3000
    cz = np.cos(np.radians(p["zenith"].to_numpy()))
    g, dn, dh = (out.values[c].to_numpy() for c in (v.GHI, v.DNI, v.DHI))
    resid = np.abs(g - (dn * cz + dh))[day]
    tol = np.maximum(0.05 * g[day], 10.0)
    assert (resid <= tol).all(), (resid / tol).max()
    assert (dn[day] >= 0).all() and (dh[day] >= 0).all()


def test_night_exactly_zero_pvlib(pair):
    h, out = pair
    grid = h.values.index
    app = np.vstack([_pos(grid, m)["apparent_zenith"].to_numpy() for m in (-60, -30, 0)])
    night = (app > 90.5).all(axis=0)
    assert night.sum() > 3000
    for c in (v.GHI, v.DNI, v.DHI, v.ETR_HORIZ, v.ETR_DNI, v.GH_ILLUM, v.DN_ILLUM, v.DH_ILLUM):
        assert (out.values[c].to_numpy()[night] == 0.0).all(), c


def test_kusuda_two_depths_independent():
    tm, a_s, t0 = 11.5, 14.0, 26.0
    mids = np.array(
        [15.5, 45.0, 74.5, 105.0, 135.5, 166.0, 196.5, 227.5, 258.0, 288.5, 319.0, 349.5]
    )
    edges = np.concatenate([[0], np.cumsum([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])])
    # monthly means of the surface sinusoid by fine integration
    surf = []
    for i in range(12):
        t = np.linspace(edges[i], edges[i + 1], 2001)
        surf.append(float(np.mean(tm - a_s * np.cos(2 * np.pi / 365 * (t - t0)))))
    layers = {x.depth_m: x for x in ground_temperature_layers(surf)}
    for z in (0.5, 4.0):
        damp = math.exp(-z * math.sqrt(math.pi / (365 * ALPHA)))
        lag = z / 2 * math.sqrt(365 / (math.pi * ALPHA))
        ref = tm - a_s * damp * np.cos(2 * np.pi / 365 * (mids - t0 - lag))
        assert np.max(np.abs(np.array(layers[z].monthly_c) - ref)) < 0.05


def test_monthly_mean_dry_bulb_matches_pandas():
    h = _hist()
    got = monthly_mean_dry_bulb(h, SITE.tz_offset_h)
    local = h.values.index.tz_convert(None) + pd.Timedelta(hours=SITE.tz_offset_h - 1)
    exp = h.values[v.DRY_BULB].groupby(local.month).mean()
    assert np.allclose(got, exp.to_numpy())


def test_station_pressure_from_altimeter_independent():
    a_hpa, h_m, n = 1015.0, 200.0, 0.190284
    c = 1013.25**n * 0.0065 / 288
    exp_pa = ((a_hpa**n - c * h_m) ** (1 / n) + 0.3) * 100.0
    assert exp_pa == pytest.approx(99146.02, abs=0.01)
    assert altimeter_to_station_pressure(101500.0, 200.0) == pytest.approx(exp_pa, rel=1e-9)
    grid = timegrid.lst_grid("2023-01-01", "2023-01-10", SITE.tz_offset_h)
    h = _hist({ALTIMETER: 101500.0})
    h.values[v.PRESSURE] = np.nan
    h.flags[v.PRESSURE] = np.uint8(Flag.MISSING)
    out = derive(h, SITE)
    assert out.values[v.PRESSURE].to_numpy() == pytest.approx(exp_pa, rel=1e-9)
    assert (out.flags[v.PRESSURE] == np.uint8(Flag.DERIVED)).all()
    assert len(grid) > 0


def test_ir_one_row_independent(pair):
    h, out = pair
    i = 5000
    td = h.values[v.DEW_POINT].iloc[i] + 273.15
    tdb = h.values[v.DRY_BULB].iloc[i] + 273.15
    n = out.values[v.OPAQUE_SKY].iloc[i]
    eps = (0.787 + 0.764 * math.log(td / 273.0)) * (1 + 0.0224 * n - 0.0035 * n**2 + 0.00028 * n**3)
    assert out.values[v.HORIZ_IR].iloc[i] == pytest.approx(eps * 5.6697e-8 * tdb**4, rel=1e-6)
    assert out.flags[v.HORIZ_IR].iloc[i] == np.uint8(Flag.DERIVED)


def test_derived_flags(pair):
    _, out = pair
    for c in (v.WET_BULB, v.HUMIDITY_RATIO, v.ENTHALPY, v.REL_HUMIDITY, v.HORIZ_IR):
        assert (out.flags[c] == np.uint8(Flag.DERIVED)).all(), c
    assert (out.flags[v.DRY_BULB] == np.uint8(Flag.OBSERVED)).all()


def test_core_complete(pair):
    _, out = pair
    core = [
        c
        for c in out.values.columns
        if c
        in (
            v.DRY_BULB,
            v.DEW_POINT,
            v.REL_HUMIDITY,
            v.PRESSURE,
            v.ETR_HORIZ,
            v.ETR_DNI,
            v.HORIZ_IR,
            v.GHI,
            v.DNI,
            v.DHI,
            v.GH_ILLUM,
            v.DN_ILLUM,
            v.DH_ILLUM,
            v.ZEN_LUM,
            v.WIND_DIR,
            v.WIND_SPEED,
            v.TOTAL_SKY,
            v.OPAQUE_SKY,
        )
    ]
    assert len(core) == 18
    assert not out.values[core].isna().any().any()
