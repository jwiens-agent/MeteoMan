"""Cleanup 1: reverse EPW offset round trip, DDY comment/ratio precision, 89.5 N window."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
import pytest

from meteoman.ddy import writer as w
from meteoman.ddy.model import DesignDay
from meteoman.solar import interval_sun
from meteoman.timegrid import from_lst, lst_grid, to_lst

OFFSETS = [1.13, 5.1, -9.3, 5.75, -3.5]


@pytest.mark.parametrize("tz", OFFSETS)
def test_utc_lst_utc_round_trip_is_identical(tz):
    g = lst_grid("2023-12-31", "2024-01-01", tz)
    back = from_lst(to_lst(g, tz), tz)
    assert back.tz is not None and str(back.tz) == "UTC"
    assert (back == g).all()
    assert (to_lst(back, tz) == to_lst(back, tz).floor("h")).all()


@pytest.mark.parametrize("tz", OFFSETS)
def test_lst_utc_lst_round_trip_is_identical(tz):
    lst = pd.date_range("2024-03-01 01:00", periods=48, freq="h")
    assert (to_lst(from_lst(lst, tz), tz) == lst).all()


def _enthalpy_day(h, max_db):
    return DesignDay(
        month=7,
        kind="Cooling",
        metric="Enthalpy",
        percentile=0.4,
        max_db_c=max_db,
        daily_range_k=9.1,
        pressure_pa=98900.0,
        wind_speed_ms=3.9,
        wind_dir_deg=210.0,
        enthalpy_j_kg=h,
    )


@pytest.mark.parametrize(
    ("h", "max_db", "text"), [(-0.01, -10.0, "-0.01"), (130000.01, 60.0, "130000.01")]
)
def test_comment_keeps_sub_tenth_offsets(h, max_db, text):
    comment = w.reencoding_comment(_enthalpy_day(h, max_db))
    assert f"Original enthalpy: {text} J/kg" in comment
    m = re.search(r"Original enthalpy: (\S+) J/kg", comment)
    assert float(m.group(1)) == h


def test_humidity_ratio_keeps_four_significant_figures_on_a_cold_day():
    d = _enthalpy_day(-0.01, -40.0)  # W is tiny near -40 C
    text = w.design_day_text(d)
    assert d.humidity_ratio is not None
    shown = re.search(r"^\s*([0-9.]+),\s*!- Humidity Ratio at Maximum", text, re.M)
    assert shown is not None
    assert abs(float(shown.group(1)) - d.humidity_ratio) / d.humidity_ratio < 5e-4


def test_89_5_north_window_crossing_the_horizon_has_sun_hours():
    grid = pd.date_range("2024-03-10 01:00", "2024-03-25 00:00", freq="h", tz="UTC")
    sun = interval_sun(grid, 89.5, 179.5)
    up = sun["sun_up"].to_numpy()
    assert up.any() and not up.all()  # the window crosses the horizon
    assert np.count_nonzero(up) > 0
