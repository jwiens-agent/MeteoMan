"""Tester's independent checks for T9 (scalar math, written from the cited sources)."""

import math

import numpy as np
import pandas as pd
import pytest

from meteoman.solar.illuminance import perez_illuminance
from meteoman.solar.position import solar_noon_lst_hour
from meteoman.solar.sky import horizontal_ir

# Engineering Reference: eps = (0.787 + 0.764 ln(Tdp/273)) (1 + 0.0224N - 0.0035N^2 + 0.00028N^3)
# IR = eps * 5.6697e-8 * Tdb^4 ; N in tenths, temperatures in K.


def _ir(tdb_c, tdp_c, n):
    tdb, tdp = tdb_c + 273.15, tdp_c + 273.15
    eps = (0.787 + 0.764 * math.log(tdp / 273.0)) * (
        1 + 0.0224 * n - 0.0035 * n**2 + 0.00028 * n**3
    )
    return eps * 5.6697e-8 * tdb**4


@pytest.mark.parametrize(
    ("tdb", "tdp", "n"),
    [(20.0, 10.0, 0.0), (20.0, 10.0, 10.0), (-5.0, -10.0, 5.0), (35.0, 25.0, 3.0)],
)
def test_ir_independent(tdb, tdp, n):
    assert horizontal_ir(tdb, tdp, n) == pytest.approx(_ir(tdb, tdp, n), abs=1e-6)


def test_ir_hand_value_clear_20_10():
    # Tdp/273 = 283.15/273 = 1.037179; ln = 0.036491; clear = 0.787+0.027879 = 0.814879
    # Tdb^4 = 293.15^4 = 7.3849e9 ; IR = 0.814879*5.6697e-8*7.3849e9 = 341.2
    assert horizontal_ir(20.0, 10.0, 0.0) == pytest.approx(341.2, abs=1.0)


def _perez(g, i, d, zdeg, td, i0):
    edges = [1.065, 1.23, 1.5, 1.95, 2.8, 4.5, 6.2]
    z = math.radians(zdeg)
    eps = ((d + i) / d + 1.041 * z**3) / (1 + 1.041 * z**3)
    k = next((j for j, e in enumerate(edges) if eps <= e), 7)
    m = 1 / (math.cos(z) + 0.15 * (93.885 - zdeg) ** -1.253)
    delta = d * m / i0
    w = math.exp(0.07 * td - 0.075)
    gc = [(96.63, -0.47, 11.50, -9.16), (107.54, 0.79, 1.79, -1.19), (98.73, 0.70, 4.40, -6.95),
          (92.72, 0.56, 8.36, -8.31), (86.73, 0.98, 7.10, -10.94), (88.34, 1.39, 6.06, -7.60),
          (78.63, 1.47, 4.93, -11.37), (99.65, 1.86, -4.46, -3.15)]  # fmt: skip
    a, b, c, dd = gc[k]
    return k, g * (a + b * w + c * math.cos(z) + dd * math.log(delta))


@pytest.mark.parametrize(
    ("g", "i", "d", "zdeg", "td", "i0"),
    [
        (800.0, 850.0, 100.0, 30.0, 12.0, 1367.0),  # clear
        (300.0, 100.0, 220.0, 50.0, 8.0, 1367.0),  # intermediate
        (150.0, 0.0, 150.0, 45.0, 5.0, 1367.0),  # overcast, bin 1
    ],
)
def test_perez_global_independent(g, i, d, zdeg, td, i0):
    k, expected = _perez(g, i, d, zdeg, td, i0)
    out = perez_illuminance(
        pd.Series([g]), pd.Series([i]), pd.Series([d]), pd.Series([zdeg]), pd.Series([td]),
        pd.Series([i0]),
    )  # fmt: skip
    assert out["gh_illum_lux"].iloc[0] == pytest.approx(expected, rel=1e-3)


def _noon_hour_ref(doy, lon, tz):
    # NOAA equation of time (Fourier series, Spencer 1971), minutes
    b = 2 * math.pi * (doy - 1) / 365
    eot = 229.18 * (0.000075 + 0.001868 * math.cos(b) - 0.032077 * math.sin(b)
                    - 0.014615 * math.cos(2 * b) - 0.040849 * math.sin(2 * b))  # fmt: skip
    return 12 - (lon - 15 * tz) / 15 - eot / 60


@pytest.mark.parametrize(("lon", "tz"), [(-87.9, -6), (-3.7, 1), (151.2, 10), (82.5, 5.5)])
def test_solar_noon_hour(lon, tz):
    doy = np.array([15, 80, 172, 266, 350])
    got = solar_noon_lst_hour(doy, lon, tz)
    ref = np.array([_noon_hour_ref(int(d), lon, tz) for d in doy])
    assert np.allclose(got, ref, atol=0.01)
    assert (np.floor(got) + 1 == np.floor(ref) + 1).all()
    assert np.all(np.abs(got - 12) < 1.5)
