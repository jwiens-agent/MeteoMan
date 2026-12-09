"""Perez et al. (1990) illuminance and zenith luminance, hand-computed cases (T9, D14).

Source: Perez, Ineichen, Seals, Michalsky, Stewart, Solar Energy 44(5) 271-289, 1990,
Table 1 (epsilon bins), Table 4 (coefficients), eqns (1)-(10).
The coefficients below are copied from Table 4 by hand into each case, not read from
the implementation, so a typo in the module's tables would show up here.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from meteoman.solar import perez_illuminance
from meteoman.solar.illuminance import clearness_bin

I0 = 1367.0
COLS = ["gh_illum_lux", "dn_illum_lux", "dh_illum_lux", "zenith_lum_cd_m2"]

# Each case: inputs (G, I, Dh [W/m2], Z [deg], Td [C]), the Table 4 row used (bin k), and the
# hand-computed intermediates and results.
CASES = {
    # Case A, overcast: G=120, I=1, Dh=120, Z=60 deg, Td=8 C
    #  Z = 1.047198 rad, 1.041 Z^3 = 1.195464
    #  eps = ((120+1)/120 + 1.195464) / (1 + 1.195464) = 1.00380 -> bin 1 (<= 1.065)
    #  m = 1/(cos60 + 0.15 (93.885-60)^-1.253) = 1.99276 ; Delta = 120*1.99276/1367 = 0.17493
    #  W = exp(0.07*8 - 0.075) = 1.62418
    #  Table 4 bin 1: global (96.63,-0.47,11.50,-9.16) ; direct (57.20,-4.55,-2.98,117.12) ;
    #                 diffuse (97.24,-0.46,12.00,-8.91) ; zenith (40.86,26.77,-29.59,-45.75)
    #  Kg = 96.63 - 0.47*1.62418 + 11.50*0.5 - 9.16*ln(0.17493) = 117.586 -> g = 14110 lux
    #  Kd = 97.24 - 0.46*1.62418 + 12.00*0.5 - 8.91*ln(0.17493) = 118.026 -> dh = 14163 lux
    #  Ki = 57.20 - 4.55*1.62418 - 2.98*exp(5.73*1.047198-5) + 117.12*0.17493 = 62.19 -> 62.19 lux
    #  Lz = 120*(40.86 + 26.77*0.5 - 29.59*exp(-3*1.047198) - 45.75*0.17493) = 5395.6 cd/m2
    "A": dict(
        inp=(120.0, 1.0, 120.0, 60.0, 8.0),
        k=1,
        expected=(14110.3, 62.19, 14163.2, 5395.6),
    ),
    # Case B, intermediate: G=450, I=350, Dh=150, Z=55 deg, Td=12 C
    #  Z = 0.959931, 1.041 Z^3 = 0.920812
    #  eps = ((150+350)/150 + 0.920812) / 1.920812 = 2.21476 -> bin 5
    #  m = 1.73881 ; Delta = 150*1.73881/1367 = 0.19080 ; W = exp(0.84-0.075) = 2.14899
    #  Table 4 bin 5: global (86.73,0.98,7.10,-10.94) ; direct (106.36,-3.97,-1.75,-6.16) ;
    #                 diffuse (100.71,5.94,-22.75,-23.74) ; zenith (14.47,-5.09,160.09,9.13)
    #  Kg = 86.73+0.98*2.14899+7.10*cos55-10.94*ln(0.19080) = 111.031 -> g = 49964 lux
    #  Ki = 106.36-3.97*2.14899-1.75*exp(5.73*0.959931-5)-6.16*0.19080 = 93.767 -> i = 32818 lux
    #  Kd = 100.71+5.94*2.14899-22.75*cos55-23.74*ln(0.19080) = 139.752 -> dh = 20963 lux
    #  Lz = 150*(14.47-5.09*cos55+160.09*exp(-3*0.959931)+9.13*0.19080) = 3342.1 cd/m2
    "B": dict(
        inp=(450.0, 350.0, 150.0, 55.0, 12.0),
        k=5,
        expected=(49963.9, 32818.4, 20962.8, 3342.1),
    ),
    # Case C, clear: G=900, I=900, Dh=80, Z=25 deg, Td=15 C
    #  Z = 0.436332, 1.041 Z^3 = 0.086477 ; eps = ((80+900)/80+0.086477)/1.086477 = 11.3546 -> bin 8
    #  m = 1.10247 ; Delta = 80*1.10247/1367 = 0.06452 ; W = exp(1.05-0.075) = 2.65117
    #  Table 4 bin 8: global (99.65,1.86,-4.46,-3.15) ; direct (101.18,1.58,-1.10,-8.29) ;
    #                 diffuse (152.23,0.35,-45.27,-7.98) ; zenith (42.91,-19.62,130.80,-164.08)
    #  Kg = 99.65+1.86*2.65117-4.46*cos25-3.15*ln(0.06452) = 109.173 -> g = 98255 lux
    #  Ki = 101.18+1.58*2.65117-1.10*exp(5.73*0.436332-5)-8.29*0.06452 = 104.744 -> i = 94269 lux
    #  Kd = 152.23+0.35*2.65117-45.27*cos25-7.98*ln(0.06452) = 134.001 -> dh = 10720 lux
    #  Lz = 80*(42.91-19.62*cos25+130.80*exp(-3*0.436332)-164.08*0.06452) = 3989.6 cd/m2
    "C": dict(
        inp=(900.0, 900.0, 80.0, 25.0, 15.0),
        k=8,
        expected=(98255.3, 94269.3, 10720.1, 3989.6),
    ),
}


def _hand(case):
    """Re-do the arithmetic of a case with coefficients typed in from Table 4."""
    G, Irr, Dh, Zd, Td = case["inp"]
    Z = math.radians(Zd)
    eps = ((Dh + Irr) / Dh + 1.041 * Z**3) / (1 + 1.041 * Z**3)
    m = 1 / (math.cos(Z) + 0.15 * (93.885 - Zd) ** -1.253)
    delta = Dh * m / I0
    W = math.exp(0.07 * Td - 0.075)
    return eps, delta, W, Z


COEF = {
    1: dict(
        g=(96.63, -0.47, 11.50, -9.16),
        i=(57.20, -4.55, -2.98, 117.12),
        d=(97.24, -0.46, 12.00, -8.91),
        z=(40.86, 26.77, -29.59, -45.75),
    ),
    5: dict(
        g=(86.73, 0.98, 7.10, -10.94),
        i=(106.36, -3.97, -1.75, -6.16),
        d=(100.71, 5.94, -22.75, -23.74),
        z=(14.47, -5.09, 160.09, 9.13),
    ),
    8: dict(
        g=(99.65, 1.86, -4.46, -3.15),
        i=(101.18, 1.58, -1.10, -8.29),
        d=(152.23, 0.35, -45.27, -7.98),
        z=(42.91, -19.62, 130.80, -164.08),
    ),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_perez_illuminance_matches_hand_computed_table_cases_within_2_percent(name):
    case = CASES[name]
    G, Irr, Dh, Zd, Td = case["inp"]
    eps, delta, W, Z = _hand(case)
    k = case["k"]
    assert int(clearness_bin(eps)) + 1 == k  # the hand-picked bin is the right one
    a, b, c, d = COEF[k]["g"]
    g = G * (a + b * W + c * math.cos(Z) + d * math.log(delta))
    a, b, c, d = COEF[k]["i"]
    i = max(0.0, Irr * (a + b * W + c * math.exp(5.73 * Z - 5) + d * delta))
    a, b, c, d = COEF[k]["d"]
    dh = Dh * (a + b * W + c * math.cos(Z) + d * math.log(delta))
    a, c, cp, d = COEF[k]["z"]
    zl = Dh * (
        a + c * math.cos(Z) + cp * math.exp(-3 * max(Z, 0.6) if k == 1 else -3 * Z) + d * delta
    )
    # the hand arithmetic agrees with the numbers worked out on paper above
    np.testing.assert_allclose([g, i, dh, zl], case["expected"], rtol=2e-3)

    out = perez_illuminance(
        pd.Series([G]),
        pd.Series([Irr]),
        pd.Series([Dh]),
        pd.Series([Zd]),
        pd.Series([Td]),
        pd.Series([I0]),
    )
    assert list(out.columns) == COLS
    np.testing.assert_allclose(out.iloc[0].to_numpy(), [g, i, dh, zl], rtol=0.02)
    np.testing.assert_allclose(out.iloc[0].to_numpy(), case["expected"], rtol=0.02)


def test_bin_edges_are_right_closed():
    assert clearness_bin(1.0) == 0
    assert clearness_bin(1.065) == 0
    assert clearness_bin(1.0651) == 1
    assert clearness_bin(6.2) == 6
    assert clearness_bin(6.21) == 7
    assert clearness_bin(50.0) == 7


def test_night_and_missing_handling():
    idx = pd.date_range("2023-06-21", periods=4, freq="h", tz="UTC")
    ghi = pd.Series([0.0, 500.0, 500.0, np.nan], index=idx)
    dni = pd.Series([0.0, 600.0, 600.0, np.nan], index=idx)
    dhi = pd.Series([0.0, 100.0, 100.0, np.nan], index=idx)
    zen = pd.Series([100.0, 40.0, 95.0, 40.0], index=idx)
    td = pd.Series([10.0, 10.0, 10.0, 10.0], index=idx)
    i0 = pd.Series(I0, index=idx)
    out = perez_illuminance(ghi, dni, dhi, zen, td, i0)
    assert out.index.equals(idx)
    assert (out.iloc[0] == 0).all()  # sun down
    assert (out.iloc[2] == 0).all()  # zenith past horizon, whatever the irradiance
    assert (out.iloc[1] > 0).all()
    assert out.iloc[3].isna().all()  # missing GHI stays missing
    # missing dew point: unknown by day, still zero at night
    out2 = perez_illuminance(ghi, dni, dhi, zen, pd.Series(np.nan, index=idx), i0)
    assert out2.iloc[1].isna().all() and (out2.iloc[0] == 0).all()


def test_zero_diffuse_and_zero_beam_stay_finite_and_nonnegative():
    out = perez_illuminance(
        np.array([300.0, 300.0]),
        np.array([0.0, 300.0]),
        np.array([0.0, 0.0]),
        np.array([50.0, 50.0]),
        np.array([5.0, 5.0]),
        np.array([I0, I0]),
    )
    assert np.isfinite(out.to_numpy()).all()
    assert (out.to_numpy() >= 0).all()
    assert (out["dn_illum_lux"].iloc[0]) == 0.0


def test_luminous_efficacy_is_physically_plausible():
    idx = pd.RangeIndex(3)
    out = perez_illuminance(
        pd.Series([120.0, 450.0, 900.0], index=idx),
        pd.Series([1.0, 350.0, 900.0], index=idx),
        pd.Series([120.0, 150.0, 80.0], index=idx),
        pd.Series([60.0, 55.0, 25.0], index=idx),
        pd.Series([8.0, 12.0, 15.0], index=idx),
        pd.Series(I0, index=idx),
    )
    eff = out["gh_illum_lux"] / pd.Series([120.0, 450.0, 900.0], index=idx)
    assert ((eff > 90) & (eff < 130)).all()
