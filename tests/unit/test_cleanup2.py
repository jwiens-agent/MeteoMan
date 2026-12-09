"""Cleanup 2 (t_0907839a): W significant digits and enthalpy comment round-trip."""

from __future__ import annotations

import math
import re
from types import SimpleNamespace

import pytest

from meteoman.ddy import writer as w
from meteoman.ddy.model import DesignDay


def _w_text(ratio):
    return w._humidity_ratio_text(SimpleNamespace(humidity_ratio=ratio))


@pytest.mark.parametrize("ratio", [1.2345e-6, 2.3456e-9, 1e-10, 9.9999e-6, 3e-4, 0.0166, 0.03])
def test_w_has_four_significant_digits_in_fixed_notation(ratio):
    text = _w_text(ratio)
    assert re.fullmatch(r"[0-9]+\.[0-9]+", text), text
    assert float(text) != 0.0
    assert abs(float(text) - ratio) / ratio < 5e-4


def test_w_exact_zero_and_none():
    assert _w_text(0.0) == "0.0"
    assert _w_text(None) == ""


@pytest.mark.parametrize("ratio", [1e-4, 1.23456789e-4, 3e-4, 0.0166923456, 0.03])
def test_w_at_or_above_1e_4_is_unchanged_from_eight_places(ratio):
    assert _w_text(ratio) == w._num(ratio, 8)


def _day(h, max_db):
    return DesignDay(
        month=1,
        kind="Heating",
        metric="Enthalpy",
        percentile=99.6,
        max_db_c=max_db,
        daily_range_k=5.0,
        pressure_pa=98900.0,
        wind_speed_ms=3.9,
        wind_dir_deg=210.0,
        enthalpy_j_kg=h,
    )


@pytest.mark.parametrize(
    ("h", "max_db"),
    [(-1e-7, -10.0), (math.nextafter(130000.0, math.inf), 60.0), (-0.01, -10.0)],
)
def test_comment_enthalpy_round_trips_exactly(h, max_db):
    c = w.reencoding_comment(_day(h, max_db))
    got = float(re.search(r"Original enthalpy: (\S+) J/kg", c).group(1))
    assert got == h


def test_w_between_1e_5_and_1e_4_gets_one_extra_decimal():
    # the architect formula gives 9 places here (5 significant digits);
    # 8 would sit right at the 5e-4 error bound
    assert _w_text(1.23456789e-5) == "0.000012346"
    assert _w_text(1e-5) == "0.00001"
