"""Horizontal IR (Clark and Allen, EnergyPlus Engineering Reference) and sky cover (T9, D13)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from meteoman.solar import horizontal_ir, oktas_to_tenths, sky_emissivity

SIGMA = 5.6697e-8  # W/(m2 K4), EnergyPlus value

# Hand calculation, EnergyPlus Engineering Reference "Infrared Radiation from the Sky":
#   eps = (0.787 + 0.764 ln(Tdp_K / 273)) * (1 + 0.0224 N - 0.0035 N^2 + 0.00028 N^3)
#   IR  = eps * sigma * Tdb_K^4,   T_K = T_C + 273.15, N = opaque sky cover in tenths
# (Tdb C, Tdp C, N tenths, Tdb K, Tdp K, ln term, clear factor, cloud factor, eps, IR)
HAND = [
    # 1: 0.764*ln(283.15/273)=0.764*0.036505=0.027890 -> 0.814890 ; cloud 1 ;
    #    Tdb^4=293.15^4=7.3852e9 ; sigma*T^4=418.716 ; IR=0.814890*418.716=341.21
    (20.0, 10.0, 0.0, 0.814890, 1.000000, 341.21),
    # 2: ln(278.15/273)=0.018689 -> 0.787+0.014278=0.801278 ; cloud 1+0.112-0.0875+0.035=1.0595 ;
    #    eps=0.848954 ; 288.15^4=6.8941e9 -> 390.872 ; IR=331.83
    (15.0, 5.0, 5.0, 0.801278, 1.059500, 331.83),
    # 3: ln(293.15/273)=0.071213 -> 0.787+0.054406=0.841406 ; cloud 1+0.224-0.35+0.28=1.154 ;
    #    eps=0.970983 ; 303.15^4=8.4456e9 -> 478.840 ; IR=464.94
    (30.0, 20.0, 10.0, 0.841406, 1.154000, 464.94),
    # 4: ln(268.15/273)=-0.017925 -> 0.787-0.013695=0.773305 ; cloud 1.04326 ;
    #    eps=0.806758 ; 273.15^4=5.5668e9 -> 315.620 ; IR=254.63
    (0.0, -5.0, 3.0, 0.773305, 1.043260, 254.63),
    # 5: ln(258.15/273)=-0.055931 -> 0.787-0.042731=0.744269 ; cloud 1.09856 ;
    #    eps=0.817624 ; 263.15^4=4.7953e9 -> 271.878 ; IR=222.29
    (-10.0, -15.0, 8.0, 0.744269, 1.098560, 222.29),
]


@pytest.mark.parametrize(("tdb", "tdp", "n", "clear", "cloud", "expected"), HAND)
def test_horizontal_ir_matches_hand_calculation_within_1_w_m2(tdb, tdp, n, clear, cloud, expected):
    # the intermediate factors are re-derived here so the arithmetic is visible in the test
    assert 0.787 + 0.764 * math.log((tdp + 273.15) / 273.0) == pytest.approx(clear, abs=2e-6)
    assert 1 + 0.0224 * n - 0.0035 * n**2 + 0.00028 * n**3 == pytest.approx(cloud, abs=1e-9)
    assert sky_emissivity(tdp, n) == pytest.approx(clear * cloud, abs=2e-6)
    assert horizontal_ir(tdb, tdp, n) == pytest.approx(expected, abs=1.0)


def test_horizontal_ir_series_nan_and_clipping():
    idx = pd.date_range("2023-01-01", periods=3, freq="h", tz="UTC")
    db = pd.Series([20.0, np.nan, 20.0], index=idx)
    dp = pd.Series([10.0, 10.0, 10.0], index=idx)
    n = pd.Series([0.0, 0.0, 12.0], index=idx)  # 12 tenths is clipped to 10
    ir = horizontal_ir(db, dp, n)
    assert isinstance(ir, pd.Series) and ir.index.equals(idx)
    assert ir.iloc[0] == pytest.approx(341.21, abs=1.0)
    assert np.isnan(ir.iloc[1])
    assert ir.iloc[2] == pytest.approx(horizontal_ir(20.0, 10.0, 10.0))


def test_more_cloud_means_more_ir():
    assert horizontal_ir(15.0, 5.0, 10.0) > horizontal_ir(15.0, 5.0, 0.0)


def test_oktas_to_tenths():
    assert oktas_to_tenths(0) == 0.0
    assert oktas_to_tenths(4) == 5.0
    assert oktas_to_tenths(8) == 10.0
    assert oktas_to_tenths(9) == 10.0  # sky obscured
    assert np.isnan(oktas_to_tenths(-1)) and np.isnan(oktas_to_tenths(10))
    out = oktas_to_tenths(pd.Series([0, 2, np.nan, 9], index=list("abcd"), name="x"))
    assert list(out.index) == list("abcd")
    np.testing.assert_allclose(out.to_numpy(), [0.0, 2.5, np.nan, 10.0])
    np.testing.assert_allclose(oktas_to_tenths([8, 1]), [10.0, 1.25])
