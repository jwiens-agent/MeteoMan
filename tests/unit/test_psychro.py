"""Tests for meteoman.psychro (psychrolib is used here only as a cross-check)."""

import numpy as np
import psychrolib
import pytest

from meteoman import psychro as ps

psychrolib.SetUnitSystem(psychrolib.SI)

TEMPS = np.arange(-40.0, 50.1, 5.0)
RHS = np.array([0.0, 10.0, 25.0, 50.0, 75.0, 90.0, 100.0])
PRESSURES = [101325.0, 79495.0, 54020.0]  # sea level, ~2000 m, ~5000 m


def _grid(p):
    t, rh = np.meshgrid(TEMPS, RHS, indexing="ij")
    return t.ravel(), rh.ravel(), np.full(t.size, p)


def _rel(a, b):
    return np.abs(a - b) / np.maximum(np.abs(b), 1e-12)


def test_sat_vapor_pressure_matches_psychrolib():
    ours = ps.sat_vapor_pressure(TEMPS)
    ref = np.array([psychrolib.GetSatVapPres(t) for t in TEMPS])
    assert np.all(_rel(ours, ref) < 1e-3)


@pytest.mark.parametrize("p", PRESSURES)
def test_w_from_rh_matches_psychrolib(p):
    t, rh, pr = _grid(p)
    ours = ps.w_from_rh(t, rh, pr)
    ref = np.array(
        [psychrolib.GetHumRatioFromRelHum(a, b / 100, p) for a, b in zip(t, rh, strict=True)]
    )
    mask = rh > 0
    assert np.all(_rel(ours[mask], ref[mask]) < 1e-3)
    assert np.all(ours[~mask] == 0.0)


@pytest.mark.parametrize("p", PRESSURES)
def test_rh_roundtrip_and_psychrolib(p):
    t, rh, pr = _grid(p)
    w = ps.w_from_rh(t, rh, pr)
    assert np.allclose(ps.rh_from_w(t, w, pr), rh, atol=1e-6)
    ref = np.array(
        [psychrolib.GetRelHumFromHumRatio(a, b, p) * 100 for a, b in zip(t, w, strict=True)]
    )
    m = rh > 0
    assert np.all(_rel(ps.rh_from_w(t, w, pr)[m], ref[m]) < 1e-3)


@pytest.mark.parametrize("p", PRESSURES)
def test_enthalpy_matches_psychrolib(p):
    t, rh, pr = _grid(p)
    w = ps.w_from_rh(t, rh, pr)
    ours = ps.enthalpy(t, w)
    ref = np.array([psychrolib.GetMoistAirEnthalpy(a, b) for a, b in zip(t, w, strict=True)])
    # Compare against the enthalpy span: h crosses zero near -40 C and dry air.
    assert np.all(np.abs(ours - ref) < 1e-3 * np.maximum(np.abs(ref), 1000.0))


@pytest.mark.parametrize("p", PRESSURES)
def test_wet_bulb_matches_psychrolib(p):
    t, rh, pr = _grid(p)
    ours = ps.wet_bulb_from_rh(t, rh, pr)
    w = ps.w_from_rh(t, rh, pr)
    ref = np.array([psychrolib.GetTWetBulbFromHumRatio(a, b, p) for a, b in zip(t, w, strict=True)])
    # 0.1 % of the value, with a floor of 0.01 K near 0 degC. Eqs. 33 and 35
    # do not join at 0 degC (W jumps), so for wet bulbs within 1 K of freezing
    # two roots exist (ice and water form) and either may be returned: allow
    # their separation (< 1 K) there.
    tol = np.maximum(1e-3 * np.abs(ref), 0.01)
    tol = np.where(np.abs(ref) < 1.0, 1.0, tol)
    assert np.all(np.abs(ours - ref) <= tol)
    far = np.abs(ref) >= 1.0
    assert far.sum() > 100


@pytest.mark.parametrize("p", PRESSURES)
def test_dew_point_matches_psychrolib(p):
    t, rh, pr = _grid(p)
    m = rh > 0
    w = ps.w_from_rh(t, rh, pr)[m]
    ours = ps.dew_point_from_w(w, pr[m])
    ref = np.array(
        [psychrolib.GetTDewPointFromHumRatio(a, b, p) for a, b in zip(t[m], w, strict=True)]
    )
    assert np.all(np.abs(ours - ref) <= np.maximum(1e-3 * np.abs(ref), 0.01))


@pytest.mark.parametrize("p", PRESSURES)
def test_roundtrip_dew_point(p):
    t, rh, pr = _grid(p)
    m = rh > 0
    dp = ps.dew_point_from_w(ps.w_from_rh(t, rh, pr)[m], pr[m])
    w = ps.w_from_dew_point(dp, pr[m])
    assert np.allclose(ps.dew_point_from_w(w, pr[m]), dp, atol=0.01)
    # And starting from (T, DP) pairs with DP <= T.
    tt, dd = np.meshgrid(TEMPS, np.arange(-45.0, 50.1, 5.0), indexing="ij")
    keep = dd <= tt
    tt, dd = tt[keep], dd[keep]
    pp = np.full(tt.shape, p)
    back = ps.dew_point_from_w(ps.w_from_dew_point(dd, pp), pp)
    assert np.allclose(back, dd, atol=0.01)


@pytest.mark.parametrize("p", PRESSURES)
def test_roundtrip_wet_bulb(p):
    tt, ww = np.meshgrid(TEMPS, np.arange(-45.0, 50.1, 5.0), indexing="ij")
    keep = ww <= tt
    tt, wb = tt[keep], ww[keep]
    pp = np.full(tt.shape, p)
    w = ps.w_from_wet_bulb(tt, wb, pp)
    ok = w > 0  # very low wet bulbs under a warm dry bulb are not physical
    tt, wb, pp, w = tt[ok], wb[ok], pp[ok], w[ok]
    assert ok.sum() > 50
    back = ps.wet_bulb_from_w(tt, w, pp)
    assert np.allclose(back, wb, atol=0.01)


def test_wet_bulb_never_exceeds_dry_bulb_and_saturation():
    t, rh, pr = _grid(101325.0)
    wb = ps.wet_bulb_from_rh(t, rh, pr)
    assert np.all(wb <= t + 1e-9)
    sat = rh == 100.0
    assert np.allclose(wb[sat], t[sat], atol=1e-6)


def test_wet_bulb_below_freezing_uses_ice_form():
    # -10 C, 50 % RH: ice-bulb wet bulb about -13.4 C; check against psychrolib.
    p = 101325.0
    w = ps.w_from_rh(-10.0, 50.0, p)
    wb = ps.wet_bulb_from_w(-10.0, w, p)
    assert wb < -10.0
    assert wb == pytest.approx(psychrolib.GetTWetBulbFromHumRatio(-10.0, w, p), abs=0.01)


@pytest.mark.parametrize("z", [0.0, 1000.0, 2000.0])
def test_standard_pressure_eq3(z):
    expected = 101325.0 * (1 - 2.25577e-5 * z) ** 5.2559
    assert ps.standard_pressure(z) == pytest.approx(expected, abs=1.0)
    assert ps.standard_pressure(0.0) == 101325.0


def test_standard_pressure_known_values():
    assert ps.standard_pressure(1000.0) == pytest.approx(89874.6, abs=1.0)
    assert ps.standard_pressure(2000.0) == pytest.approx(79495.2, abs=1.0)
    assert ps.standard_pressure(2000.0) == pytest.approx(
        psychrolib.GetStandardAtmPressure(2000.0), abs=1.0
    )


@pytest.mark.parametrize("p", PRESSURES)
def test_w_from_t_h_roundtrip(p):
    t, rh, pr = _grid(p)
    w = ps.w_from_rh(t, rh, pr)
    h = ps.enthalpy(t, w)
    assert np.allclose(ps.w_from_t_h(t, h), w, atol=1e-12)


def test_wet_bulb_from_dew_point_consistent():
    p = 101325.0
    assert ps.wet_bulb_from_dew_point(30.0, 20.0, p) == pytest.approx(
        ps.wet_bulb_from_w(30.0, ps.w_from_dew_point(20.0, p), p)
    )
    assert 20.0 < ps.wet_bulb_from_dew_point(30.0, 20.0, p) < 30.0


@pytest.mark.parametrize(
    "fn,args",
    [
        (ps.sat_vapor_pressure, (np.nan,)),
        (ps.standard_pressure, (np.nan,)),
        (ps.w_from_dew_point, (np.nan, 101325.0)),
        (ps.w_from_dew_point, (10.0, np.nan)),
        (ps.w_from_rh, (np.nan, 50.0, 101325.0)),
        (ps.w_from_rh, (20.0, np.nan, 101325.0)),
        (ps.rh_from_w, (20.0, np.nan, 101325.0)),
        (ps.w_from_wet_bulb, (20.0, np.nan, 101325.0)),
        (ps.enthalpy, (np.nan, 0.01)),
        (ps.enthalpy, (20.0, np.nan)),
        (ps.w_from_t_h, (20.0, np.nan)),
        (ps.dew_point_from_w, (np.nan, 101325.0)),
        (ps.wet_bulb_from_w, (np.nan, 0.01, 101325.0)),
        (ps.wet_bulb_from_w, (20.0, np.nan, 101325.0)),
        (ps.wet_bulb_from_w, (20.0, 0.01, np.nan)),
        (ps.wet_bulb_from_rh, (20.0, np.nan, 101325.0)),
        (ps.wet_bulb_from_dew_point, (20.0, np.nan, 101325.0)),
    ],
)
def test_nan_in_nan_out(fn, args):
    out = fn(*args)
    assert isinstance(out, float) and np.isnan(out)
    arrs = [np.array([a, a]) for a in args]
    assert np.all(np.isnan(fn(*arrs)))
    # Mixed arrays: a valid row stays finite, only the NaN row is NaN.
    mixed = [np.array([_plausible(fn, i), a]) for i, a in enumerate(args)]
    res = fn(*mixed)
    assert np.isfinite(res[0]) and np.isnan(res[1])


def _plausible(fn, i):
    name = fn.__name__
    if name in ("w_from_dew_point",):
        return (10.0, 101325.0)[i]
    if name in ("w_from_rh", "wet_bulb_from_rh"):
        return (20.0, 50.0, 101325.0)[i]
    if name == "rh_from_w":
        return (20.0, 0.008, 101325.0)[i]
    if name == "w_from_wet_bulb":
        return (20.0, 12.0, 101325.0)[i]
    if name == "enthalpy":
        return (20.0, 0.008)[i]
    if name == "w_from_t_h":
        return (20.0, 40000.0)[i]
    if name == "dew_point_from_w":
        return (0.008, 101325.0)[i]
    if name == "wet_bulb_from_w":
        return (20.0, 0.008, 101325.0)[i]
    if name == "wet_bulb_from_dew_point":
        return (20.0, 10.0, 101325.0)[i]
    return 10.0


def test_scalar_in_scalar_out_and_array_shape_preserved():
    assert isinstance(ps.wet_bulb_from_rh(20.0, 50.0, 101325.0), float)
    out = ps.wet_bulb_from_rh(np.full((3, 4), 20.0), 50.0, 101325.0)
    assert out.shape == (3, 4)
    assert ps.wet_bulb_from_rh(np.array([]), 50.0, 101325.0).shape == (0,)


def test_known_value_20c_50rh():
    p = 101325.0
    w = ps.w_from_rh(20.0, 50.0, p)
    assert w == pytest.approx(0.007262, rel=2e-3)
    assert ps.wet_bulb_from_w(20.0, w, p) == pytest.approx(13.8, abs=0.1)
    assert ps.dew_point_from_w(w, p) == pytest.approx(9.3, abs=0.1)
    assert ps.enthalpy(20.0, w) == pytest.approx(38_600.0, rel=3e-3)


def test_dry_air_and_negative_w_edge_cases():
    p = 101325.0
    assert np.isnan(ps.dew_point_from_w(0.0, p))  # undefined for bone-dry air
    assert np.isnan(ps.dew_point_from_w(-1.0, p))
    assert np.isnan(ps.wet_bulb_from_w(20.0, -0.001, p))
    assert np.isfinite(ps.wet_bulb_from_rh(20.0, 0.0, p))
    assert ps.dew_point_from_w(ps.w_from_rh(15.0, 100.0, p), p) == pytest.approx(15.0, abs=1e-6)
