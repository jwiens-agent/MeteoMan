"""T17 derived quantities (PLAN P6, P7, section 3.5)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from meteoman import psychro, timegrid
from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.preprocess import derive
from meteoman.preprocess.derive import (
    ALTIMETER,
    DEFAULT_SKY_TENTHS,
    SEA_LEVEL_PRESSURE,
    altimeter_to_station_pressure,
    sea_level_to_station_pressure,
)
from meteoman.solar import clear_sky, interval_sun

SITE = Site(lat=41.98, lon=-87.9, elevation_m=200.0, tz_offset_h=-6.0, name="Synthetic")
# Core EPW fields that must be complete after derive (D15 fields are optional and excluded).
CORE = [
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
    v.WET_BULB,
    v.HUMIDITY_RATIO,
    v.ENTHALPY,
]


def _history(start="2023-01-01", end="2023-12-31", site=SITE) -> HourlyData:
    """Gap-filled synthetic history: clear-sky-scaled solar, smooth temperatures."""
    grid = timegrid.lst_grid(start, end, site.tz_offset_h)
    n = len(grid)
    hours = np.arange(n)
    doy = hours / 24.0
    db = 10.0 - 15.0 * np.cos(2 * np.pi * (doy - 15) / 365) + 4.0 * np.sin(2 * np.pi * hours / 24)
    cs = clear_sky(grid, site.lat, site.lon, site.elevation_m)
    cloud = 0.55 + 0.4 * np.sin(hours / 37.0) ** 2
    ghi = cs["ghi"].to_numpy() * cloud
    values = pd.DataFrame(
        {
            v.DRY_BULB: db,
            v.DEW_POINT: db - 4.0,
            v.PRESSURE: np.where(hours % 5 == 0, np.nan, 99000.0 - 3.0 * hours % 700),
            v.WIND_SPEED: 3.0 + np.sin(hours / 11.0),
            v.WIND_DIR: (hours * 7.0) % 360,
            v.TOTAL_SKY: np.where(hours % 7 == 0, np.nan, 10 * cloud),
            v.OPAQUE_SKY: np.where(hours % 3 == 0, np.nan, 8 * cloud),
            v.GHI: ghi,
            # DNI/DHI: consistent (closure holds) for most hours, wrong for hours % 4 == 1.
            v.DNI: np.where(hours % 4 == 1, 900.0, cs["dni"].to_numpy() * cloud),
            v.DHI: np.where(hours % 4 == 1, 400.0, cs["dhi"].to_numpy() * cloud + 3.0),
        },
        index=grid,
    )
    # Make DNI/DHI exactly consistent with GHI at midpoint zenith where we keep them.
    sun = interval_sun(grid, site.lat, site.lon, site.elevation_m)
    ok = hours % 4 != 1
    cz = sun["cos_zenith"].clip(lower=0).to_numpy()
    values[v.DHI] = np.where(ok, ghi - values[v.DNI].to_numpy() * cz, values[v.DHI])
    values[v.DHI] = values[v.DHI].clip(lower=0)
    flags = pd.DataFrame(np.uint8(Flag.OBSERVED), index=grid, columns=values.columns)
    flags = flags.where(values.notna(), np.uint8(Flag.MISSING)).astype(np.uint8)
    return HourlyData(
        values=values,
        flags=flags,
        sources={c: "synthetic" for c in values.columns},
        qc_failed=pd.DataFrame(False, index=grid, columns=values.columns),
    )


@pytest.fixture(scope="module")
def history() -> HourlyData:
    return _history()


@pytest.fixture(scope="module")
def result(history) -> HourlyData:
    return derive(history, SITE)


@pytest.fixture(scope="module")
def sun(history) -> pd.DataFrame:
    return interval_sun(history.values.index, SITE.lat, SITE.lon, SITE.elevation_m)


def test_every_core_field_is_complete(result):
    nan_counts = result.values[CORE].isna().sum()
    assert nan_counts.sum() == 0, nan_counts[nan_counts > 0].to_dict()
    assert np.isfinite(result.values[CORE].to_numpy()).all()


def test_closure_holds_for_every_daytime_hour(result, sun):
    day = (sun["zenith"] < 85.0).to_numpy()
    assert day.sum() > 3000
    g, dn, dh = (result.values[c].to_numpy()[day] for c in (v.GHI, v.DNI, v.DHI))
    resid = np.abs(g - (dn * sun["cos_zenith"].to_numpy()[day] + dh))
    assert (resid <= np.maximum(0.05 * g, 10.0)).all(), resid.max()


def test_night_solar_is_exactly_zero(result, sun):
    night = ~sun["sun_up"].to_numpy()
    assert night.sum() > 3000
    for col in (v.GHI, v.DNI, v.DHI, v.ETR_DNI, v.ETR_HORIZ, v.GH_ILLUM, v.ZEN_LUM):
        assert (result.values[col].to_numpy()[night] == 0.0).all(), col
    # Whole-interval night implies the midpoint sun is below the horizon too.
    assert (sun["apparent_zenith"].to_numpy()[night] > 90.0).all()


def test_inconsistent_dni_dhi_are_modelled_and_consistent_ones_kept(history, result, sun):
    hours = np.arange(len(history.values))
    day = (sun["zenith"] < 85.0).to_numpy() & sun["sun_up"].to_numpy()
    bad = day & (hours % 4 == 1)
    good = day & (hours % 4 != 1) & (history.values[v.GHI].to_numpy() > 20)
    assert (result.flags[v.DNI].to_numpy()[bad] == Flag.MODELLED).all()
    assert (result.flags[v.DHI].to_numpy()[bad] == Flag.MODELLED).all()
    kept = result.values[v.DNI].to_numpy()[good] == history.values[v.DNI].to_numpy()[good]
    assert kept.mean() > 0.95
    assert (result.flags[v.DNI].to_numpy()[good][kept] == Flag.OBSERVED).all()


def test_derived_columns_are_flagged_derived(history, result):
    for col in (v.WET_BULB, v.HUMIDITY_RATIO, v.ENTHALPY, v.REL_HUMIDITY, v.HORIZ_IR):
        assert (result.flags[col] == Flag.DERIVED).all(), col
    for col in (v.ETR_HORIZ, v.ETR_DNI, v.GH_ILLUM, v.DN_ILLUM, v.DH_ILLUM, v.ZEN_LUM):
        assert (result.flags[col] == Flag.DERIVED).all(), col
    missing_p = history.values[v.PRESSURE].isna()
    assert (result.flags.loc[missing_p, v.PRESSURE] == Flag.DERIVED).all()
    assert (result.flags.loc[~missing_p, v.PRESSURE] == Flag.OBSERVED).all()
    assert (
        result.values.loc[~missing_p, v.PRESSURE] == history.values.loc[~missing_p, v.PRESSURE]
    ).all()
    for col in (v.TOTAL_SKY, v.OPAQUE_SKY):
        miss = history.values[col].isna()
        assert (result.flags.loc[miss, col] == Flag.DERIVED).all()
        assert (result.flags.loc[~miss, col] == Flag.OBSERVED).all()
    assert result.sources[v.WET_BULB] == "derived"


def test_psychrometrics_match_psychro_module(result):
    r = result.values
    w = psychro.w_from_dew_point(r[v.DEW_POINT], r[v.PRESSURE])
    np.testing.assert_allclose(r[v.HUMIDITY_RATIO], w)
    np.testing.assert_allclose(r[v.ENTHALPY], psychro.enthalpy(r[v.DRY_BULB], w))
    np.testing.assert_allclose(
        r[v.WET_BULB], psychro.wet_bulb_from_w(r[v.DRY_BULB], w, r[v.PRESSURE])
    )
    assert (r[v.WET_BULB] <= r[v.DRY_BULB] + 1e-9).all()
    assert r[v.REL_HUMIDITY].between(0, 100).all()
    rh = psychro.rh_from_w(r[v.DRY_BULB], w, r[v.PRESSURE])
    np.testing.assert_allclose(r[v.REL_HUMIDITY], rh)


def test_horizontal_ir_matches_clark_allen(result):
    r = result.values.iloc[4000]
    t_dp = r[v.DEW_POINT] + 273.15
    n = r[v.OPAQUE_SKY]
    eps = (0.787 + 0.764 * np.log(t_dp / 273.0)) * (
        1.0 + 0.0224 * n - 0.0035 * n**2 + 0.00028 * n**3
    )
    assert r[v.HORIZ_IR] == pytest.approx(eps * 5.6697e-8 * (r[v.DRY_BULB] + 273.15) ** 4)


def test_observed_ir_and_rh_are_kept():
    h = _history("2023-06-01", "2023-06-03")
    h.values[v.HORIZ_IR] = 123.0
    h.flags[v.HORIZ_IR] = np.uint8(Flag.OBSERVED)
    h.values[v.REL_HUMIDITY] = 50.0
    h.flags[v.REL_HUMIDITY] = np.uint8(Flag.OBSERVED)
    h.qc_failed[v.HORIZ_IR] = False
    h.qc_failed[v.REL_HUMIDITY] = False
    out = derive(h, SITE)
    assert (out.values[v.HORIZ_IR] == 123.0).all()
    assert (out.values[v.REL_HUMIDITY] == 50.0).all()
    assert (out.flags[v.REL_HUMIDITY] == Flag.OBSERVED).all()


def test_input_is_not_modified(history):
    before = history.values.copy()
    flags = history.flags.copy()
    derive(history, SITE)
    pd.testing.assert_frame_equal(history.values, before)
    pd.testing.assert_frame_equal(history.flags, flags)


def test_pressure_priority_altimeter_then_sea_level_then_elevation():
    h = _history("2023-06-01", "2023-06-02")
    n = len(h.values)
    h.values[v.PRESSURE] = np.nan
    h.values[ALTIMETER] = np.nan
    h.values[SEA_LEVEL_PRESSURE] = np.nan
    h.values.loc[h.values.index[:8], ALTIMETER] = 101500.0
    h.values.loc[h.values.index[4:12], SEA_LEVEL_PRESSURE] = 101000.0
    for c in (ALTIMETER, SEA_LEVEL_PRESSURE):
        h.flags[c] = np.uint8(Flag.OBSERVED)
        h.qc_failed[c] = False
    out = derive(h, SITE)
    p = out.values[v.PRESSURE]
    assert p.iloc[:8].tolist() == pytest.approx(
        [float(altimeter_to_station_pressure(101500.0, 200.0))] * 8
    )
    t = h.values[v.DRY_BULB].iloc[8:12]
    assert p.iloc[8:12].to_numpy() == pytest.approx(
        np.asarray(sea_level_to_station_pressure(101000.0, 200.0, t))
    )
    assert p.iloc[12:].to_numpy() == pytest.approx(float(psychro.standard_pressure(200.0)))
    assert len(p) == n
    assert (out.flags[v.PRESSURE] == Flag.DERIVED).all()


def _nws_forward(p_hpa: float, h_m: float) -> float:
    n = 0.190284
    c = 1013.25**n * 0.0065 / 288
    q = p_hpa - 0.3
    return q * (1 + c * h_m / q**n) ** (1 / n)


def test_altimeter_round_trip_through_forward_formula():
    for p_hpa, h in ((1000.0, 100.0), (950.0, 500.0), (840.0, 1500.0), (1013.25, 0.0)):
        a = _nws_forward(p_hpa, h)
        got = float(altimeter_to_station_pressure(a * 100.0, h))
        assert got == pytest.approx(p_hpa * 100.0, abs=1e-6)


@pytest.mark.parametrize("col", [v.DRY_BULB, v.DEW_POINT])
def test_missing_required_columns_raise(col):
    h = _history("2023-01-01", "2023-01-05")
    bad = HourlyData(
        values=h.values.drop(columns=[col]),
        flags=h.flags.drop(columns=[col]),
        sources=h.sources,
        qc_failed=h.qc_failed.drop(columns=[col]),
    )
    with pytest.raises(ValueError, match=col):
        derive(bad, SITE)


def _solar_case(ghi_nan: bool):
    h = _history("2023-06-20", "2023-06-22")
    idx = h.values.index
    noon = idx[idx.hour == 18][1]  # local noon, UTC-6
    vals, fl = h.values.copy(), h.flags.copy()
    if ghi_nan:
        vals.loc[noon, v.GHI] = np.nan
        fl.loc[noon, v.GHI] = np.uint8(Flag.MISSING)
        vals.loc[noon, [v.DNI, v.DHI]] = (600.0, 150.0)
    else:
        vals.loc[noon, [v.DNI, v.DHI]] = np.nan
        fl.loc[noon, [v.DNI, v.DHI]] = np.uint8(Flag.MISSING)
        vals.loc[noon, v.GHI] = 700.0
    h2 = HourlyData(values=vals, flags=fl, sources=h.sources, qc_failed=h.qc_failed)
    return noon, derive(h2, SITE)


def test_solar_flags_ghi_observed_dni_dhi_modelled():
    noon, out = _solar_case(ghi_nan=False)
    assert out.values.loc[noon, v.GHI] == 700.0
    assert out.flags.loc[noon, v.GHI] == Flag.OBSERVED
    assert out.flags.loc[noon, v.DNI] == Flag.MODELLED
    assert out.flags.loc[noon, v.DHI] == Flag.MODELLED


def test_solar_nan_split_is_flagged_missing():
    noon, out = _solar_case(ghi_nan=True)
    for col in (v.DNI, v.DHI):
        assert np.isnan(out.values.loc[noon, col])
        assert out.flags.loc[noon, col] == Flag.MISSING


def test_altimeter_formula_known_value():
    # NWS forward: A = (P-0.3)(1 + c H/(P-0.3)^n)^(1/n); P = 950 hPa at H = 500 m.
    a = _nws_forward(950.0, 500.0)
    assert altimeter_to_station_pressure(a * 100.0, 500.0) == pytest.approx(95000.0)
    assert float(altimeter_to_station_pressure(101500.0, 200.0)) == pytest.approx(
        99146.02, abs=0.01
    )
    assert altimeter_to_station_pressure(101325.0, 0.0) == pytest.approx(101355.0)  # +0.3 hPa
    # A standard-atmosphere altimeter setting at 1500 m gives about the standard pressure there.
    assert float(altimeter_to_station_pressure(101325.0, 1500.0)) == pytest.approx(
        float(psychro.standard_pressure(1500.0)), rel=2e-3
    )


def test_sea_level_reduction_matches_standard_atmosphere():
    p = float(sea_level_to_station_pressure(101325.0, 1000.0, 288.15 - 273.15 - 6.5))
    assert p == pytest.approx(float(psychro.standard_pressure(1000.0)), rel=2e-3)


def test_both_sky_covers_missing_use_default_and_copy_rules():
    h = _history("2023-06-01", "2023-06-02")
    h.values[v.TOTAL_SKY] = np.nan
    h.values[v.OPAQUE_SKY] = np.nan
    h.values.loc[h.values.index[:3], v.TOTAL_SKY] = 7.0
    h.values.loc[h.values.index[3:6], v.OPAQUE_SKY] = 2.0
    out = derive(h, SITE).values
    assert out[v.OPAQUE_SKY].iloc[:3].tolist() == [7.0] * 3
    assert out[v.TOTAL_SKY].iloc[3:6].tolist() == [2.0] * 3
    assert (out[v.TOTAL_SKY].iloc[6:] == DEFAULT_SKY_TENTHS).all()
    assert (out[v.OPAQUE_SKY].iloc[6:] == DEFAULT_SKY_TENTHS).all()


def test_missing_columns_are_created():
    h = _history("2023-06-01", "2023-06-02")
    bare = HourlyData.empty(h.values.index, (v.DRY_BULB, v.DEW_POINT, v.GHI))
    bare.values[v.DRY_BULB] = 20.0
    bare.values[v.DEW_POINT] = 10.0
    bare.values[v.GHI] = h.values[v.GHI]
    out = derive(bare, SITE)
    assert out.values[v.PRESSURE].notna().all()
    assert out.values[[v.WET_BULB, v.ENTHALPY, v.HORIZ_IR, v.DNI, v.DHI]].notna().all().all()


def test_ghi_missing_by_day_stays_nan_but_night_is_zero():
    h = _history("2023-06-01", "2023-06-02")
    h.values[v.GHI] = np.nan
    h.values[v.DNI] = np.nan
    h.values[v.DHI] = np.nan
    out = derive(h, SITE).values
    sun = interval_sun(h.values.index, SITE.lat, SITE.lon, SITE.elevation_m)
    night = ~sun["sun_up"].to_numpy()
    assert (out[v.GHI].to_numpy()[night] == 0.0).all()
    assert out[v.GHI].to_numpy()[~night].tolist() == pytest.approx(
        [np.nan] * (~night).sum(), nan_ok=True
    )
    assert out[v.GH_ILLUM].isna().to_numpy()[~night].all()
