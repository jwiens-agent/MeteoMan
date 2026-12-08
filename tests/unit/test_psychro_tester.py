"""Independent tester checks for T3 psychrometrics (PLAN section 8, T3)."""

import math

import numpy as np
import psychrolib
import pytest

from meteoman import psychro as ps

psychrolib.SetUnitSystem(psychrolib.SI)
PRESSURES = [101325.0, 79495.0, 54020.0]
TEMPS = np.arange(-40.0, 50.1, 5.0)
RHS = [0.0, 10.0, 25.0, 50.0, 75.0, 100.0]


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-12)


@pytest.mark.parametrize("p", PRESSURES)
def test_w_enthalpy_dewpoint_vs_psychrolib(p):
    for t in TEMPS:
        for rh in RHS:
            w_ref = psychrolib.GetHumRatioFromRelHum(float(t), rh / 100, p)
            w = float(ps.w_from_rh(float(t), rh, p))
            if rh > 0:  # psychrolib floors W at 1e-7 for RH 0
                assert rel(w, w_ref) < 1e-3, (t, rh, p)
                h_ref = psychrolib.GetMoistAirEnthalpy(float(t), w_ref)
                h = float(ps.enthalpy(float(t), w_ref))
                assert abs(h - h_ref) <= 1e-3 * max(abs(h_ref), 1000.0)
                dp_ref = psychrolib.GetTDewPointFromHumRatio(float(t), w_ref, p)
                dp = float(ps.dew_point_from_w(w_ref, p))
                assert abs(dp - dp_ref) < 0.05, (t, rh, p, dp, dp_ref)


@pytest.mark.parametrize("p", PRESSURES)
def test_wet_bulb_vs_psychrolib_away_from_zero(p):
    for t in TEMPS:
        for rh in RHS:
            w = psychrolib.GetHumRatioFromRelHum(float(t), rh / 100, p)
            wb_ref = psychrolib.GetTWetBulbFromHumRatio(float(t), w, p)
            if abs(wb_ref) < 1.0:
                continue
            wb = float(ps.wet_bulb_from_w(float(t), w, p))
            assert abs(wb - wb_ref) < 0.02, (t, rh, p, wb, wb_ref)


@pytest.mark.parametrize("p", PRESSURES)
def test_roundtrips(p):
    for t in np.arange(-30.0, 45.1, 5.0):
        for d in (0.0, 2.0, 5.0, 10.0, 20.0):
            dp = float(t) - d
            w = float(ps.w_from_dew_point(dp, p))
            assert abs(float(ps.dew_point_from_w(w, p)) - dp) < 0.01, (t, dp, p)
            wb = float(t) - d
            w = float(ps.w_from_wet_bulb(float(t), wb, p))
            if not w > 0:  # depression too small for this T: W undefined
                continue
            back = float(ps.wet_bulb_from_w(float(t), w, p))
            if abs(wb) > 1.0:
                assert abs(back - wb) < 0.01, (t, wb, p, back)


@pytest.mark.parametrize("p", PRESSURES)
def test_ice_below_freezing_hand_values(p):
    w = float(ps.w_from_rh(-10.0, 50.0, 101325.0))
    assert w == pytest.approx(0.00080, abs=2e-5)
    assert float(ps.wet_bulb_from_w(-10.0, w, 101325.0)) == pytest.approx(-11.6, abs=0.1)
    assert float(ps.dew_point_from_w(w, 101325.0)) == pytest.approx(-17.6, abs=0.1)
    # wet bulb never exceeds dry bulb, dew point never exceeds wet bulb
    for t in (-35.0, -20.0, -5.0):
        wv = float(ps.w_from_rh(t, 60.0, p))
        wb = float(ps.wet_bulb_from_w(t, wv, p))
        dp = float(ps.dew_point_from_w(wv, p))
        assert dp <= wb + 1e-6 <= t + 1e-6


def test_w_from_t_h_inverse():
    for t in (-20.0, 0.0, 25.0):
        for w in (0.0, 0.002, 0.01):
            h = float(ps.enthalpy(t, w))
            assert float(ps.w_from_t_h(t, h)) == pytest.approx(w, abs=1e-9)


def test_standard_pressure_eq3():
    for z in (0.0, 1000.0, 2000.0):
        assert abs(float(ps.standard_pressure(z)) - 101325 * (1 - 2.25577e-5 * z) ** 5.2559) < 1.0


FUNCS = [
    (ps.sat_vapor_pressure, 1),
    (ps.w_from_dew_point, 2),
    (ps.w_from_rh, 3),
    (ps.rh_from_w, 3),
    (ps.w_from_wet_bulb, 3),
    (ps.enthalpy, 2),
    (ps.w_from_t_h, 2),
    (ps.dew_point_from_w, 2),
    (ps.wet_bulb_from_w, 3),
    (ps.wet_bulb_from_rh, 3),
    (ps.wet_bulb_from_dew_point, 3),
    (ps.standard_pressure, 1),
]
GOOD = [10.0, 0.005, 101325.0]
GOODS = {
    ps.w_from_dew_point: [5.0, 101325.0],
    ps.w_from_rh: [10.0, 50.0, 101325.0],
    ps.rh_from_w: [10.0, 0.005, 101325.0],
    ps.w_from_wet_bulb: [10.0, 5.0, 101325.0],
    ps.enthalpy: [10.0, 0.005],
    ps.w_from_t_h: [10.0, 30000.0],
    ps.dew_point_from_w: [0.005, 101325.0],
    ps.wet_bulb_from_w: [10.0, 0.005, 101325.0],
    ps.wet_bulb_from_rh: [10.0, 50.0, 101325.0],
    ps.wet_bulb_from_dew_point: [10.0, 5.0, 101325.0],
    ps.sat_vapor_pressure: [10.0],
    ps.standard_pressure: [500.0],
}


@pytest.mark.parametrize("fn", [f for f, _ in FUNCS], ids=lambda f: f.__name__)
def test_nan_scalar_and_array(fn):
    good = GOODS[fn]
    assert not math.isnan(float(fn(*good)))
    for i in range(len(good)):
        args = list(good)
        args[i] = float("nan")
        out = fn(*args)
        assert isinstance(out, float) and math.isnan(out)
        arrs = [np.array([g, g, g]) for g in good]
        arrs[i] = np.array([good[i], np.nan, good[i]])
        res = fn(*arrs)
        assert res.shape == (3,)
        assert np.isnan(res[1]) and not np.isnan(res[0]) and not np.isnan(res[2])


def test_array_matches_scalar_and_2d_shape():
    t = np.linspace(-30, 40, 12).reshape(3, 4)
    w = ps.w_from_rh(t, 60.0, 79495.0)
    assert w.shape == (3, 4)
    wb = ps.wet_bulb_from_w(t, w, 79495.0)
    assert wb.shape == (3, 4)
    for i in range(3):
        for j in range(4):
            assert wb[i, j] == pytest.approx(
                float(ps.wet_bulb_from_w(float(t[i, j]), float(w[i, j]), 79495.0))
            )
