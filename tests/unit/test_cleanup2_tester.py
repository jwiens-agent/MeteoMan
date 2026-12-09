"""Independent checks for Cleanup 2: DDY W precision, comment round-trip, timegrid export."""

import math
import re
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from pvlib import solarposition

from meteoman import timegrid
from meteoman.ddy.writer import _humidity_ratio_text, _num, reencoding_comment
from meteoman.solar import interval_sun

FIXED = re.compile(r"^-?\d+\.\d+$")


def _w(value):
    return _humidity_ratio_text(SimpleNamespace(humidity_ratio=value))


@pytest.mark.parametrize("w", [1.2345e-6, 2.3456e-9, 7.7e-10, 3.3e-7, 4.4444e-5])
def test_small_w_nonzero_fixed_and_accurate(w):
    s = _w(w)
    assert FIXED.match(s), s
    assert float(s) != 0.0
    assert abs(float(s) - w) / w < 5e-4


def test_sweep_1e10_to_0p03_fixed_and_accurate():
    for w in np.logspace(-10, math.log10(0.03), 2500):
        w = float(w)
        s = _w(w)
        assert FIXED.match(s), (w, s)
        assert abs(float(s) - w) / w < 5e-4, (w, s)


@pytest.mark.parametrize("k", range(-10, -1))
def test_decade_boundaries_and_neighbours(k):
    for w in (
        10.0**k,
        np.nextafter(10.0**k, 0),
        np.nextafter(10.0**k, 1),
        9.9999 * 10.0 ** (k - 1),
    ):
        s = _w(float(w))
        assert FIXED.match(s), (w, s)
        assert abs(float(s) - w) / w < 5e-4, (w, s)


def test_zero_and_none():
    assert _w(0.0) == "0.0"
    assert _w(None) == ""


def test_w_at_or_above_1e4_is_unchanged_from_8_decimals():
    for w in np.linspace(1e-4, 0.03, 4000):
        assert _w(float(w)) == _num(float(w), 8)


def test_w_1e5_decade_gets_extra_digit_but_is_accurate():
    # documented deviation: 9 decimals for 1e-5 <= W < 1e-4
    assert _w(1.23456789e-5) == "0.000012346"


def _comment_number(h):
    d = SimpleNamespace(name="Day", enthalpy_j_kg=h, max_db_c=30.0)
    m = re.search(r"Original enthalpy: (\S+) J/kg", reencoding_comment(d))
    assert m
    return m.group(1)


@pytest.mark.parametrize(
    "h", [-1e-7, float(np.nextafter(130000.0, np.inf)), 123456.789012345, -39500.0, 0.0]
)
def test_comment_enthalpy_round_trips_exactly(h):
    assert float(_comment_number(h)) == h


def test_comment_enthalpy_accepts_numpy_scalar():
    h = np.float64(130000.0000000001)
    assert float(_comment_number(h)) == float(h)


def test_from_lst_exported():
    assert "from_lst" in timegrid.__all__
    ns: dict = {}
    exec("from meteoman.timegrid import *", ns)
    assert "from_lst" in ns


def test_owner_guide_manual_check_1_runs():
    code = (
        "from meteoman.timegrid import *; g=lst_grid('2024-01-01','2024-01-02',1.13); "
        "print((from_lst(to_lst(g,1.13),1.13)==g).all())"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "True"


@pytest.mark.parametrize(
    ("lat", "lon", "start", "end"),
    [
        (89.5, 179.5, "2024-03-12 01:00", "2024-03-22 00:00"),
        (89.0, 10.0, "2024-03-08 01:00", "2024-03-24 00:00"),
    ],
)
def test_no_false_night_own_windows(lat, lon, start, end):
    grid = pd.date_range(start, end, freq="h", tz="UTC")
    sun = interval_sun(grid, lat, lon)
    scan = pd.date_range(grid[0] - pd.Timedelta(hours=1), grid[-1], freq="60s")
    pos = solarposition.get_solarposition(scan, lat, lon, method="nrel_numpy")
    elev = pd.Series(90.0 - pos["apparent_zenith"].to_numpy(), index=scan)
    positive = [t for t in grid if elev.loc[t - pd.Timedelta(hours=1) : t].max() > 0]
    assert positive
    assert all(bool(sun.loc[t, "sun_up"]) for t in positive)
