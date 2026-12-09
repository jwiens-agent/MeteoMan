"""Tester tests for Cleanup 1 (t_a3105fed): independent of the developer's test_cleanup1.py."""

from __future__ import annotations

import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from meteoman.ddy import writer as w
from meteoman.ddy.model import DesignDay
from meteoman.epw import to_hourly
from meteoman.epw.reader import read_epw
from meteoman.timegrid import epw_fields, from_lst, lst_grid, to_lst

ROOT = Path(__file__).parents[2]
GOLDEN = ROOT / "tests" / "fixtures" / "epw" / "golden_3row.epw"
OFFSETS = [1.13, 5.1, -9.3, 5.75, -3.5]


@pytest.mark.parametrize("tz", OFFSETS)
def test_full_year_round_trip_and_ns_exact(tz):
    g = lst_grid("2023-12-31", "2025-01-01", tz)
    lst = to_lst(g, tz)
    back = from_lst(lst, tz)
    assert str(back.tz) == "UTC"
    assert back.equals(g)
    assert (back.asi8 == g.asi8).all()  # no 1 ns drift
    assert (lst.asi8 % 3_600_000_000 == 0).all()  # whole LST hours


@pytest.mark.parametrize("tz", OFFSETS)
def test_epw_import_with_fractional_header_offset_is_accepted_by_epw_fields(tz):
    text = GOLDEN.read_text()
    lines = text.splitlines(keepends=True)
    i = next(n for n, ln in enumerate(lines) if ln.startswith("LOCATION"))
    parts = lines[i].rstrip("\r\n").split(",")
    assert float(parts[-2]) == -6.0
    parts[-2] = repr(tz)  # time zone field (before elevation)
    lines[i] = ",".join(parts) + "\n"
    epw = read_epw("".join(lines), check_rows=False)
    assert epw.header.location.time_zone == tz
    site, hourly = to_hourly(epw)
    assert site.tz_offset_h == tz
    y, m, d, h = epw_fields(hourly.values.index, tz)  # raised before the fix
    assert list(h) == [1, 2, 3]  # the golden's three rows are LST hours 1..3


@pytest.mark.parametrize("bad", [14.5, -14.5])
def test_from_lst_rejects_out_of_range_offset(bad):
    with pytest.raises(ValueError):
        from_lst(pd.date_range("2024-01-01", periods=2, freq="h"), bad)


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
    [(-0.01, -10.0), (-0.004, -10.0), (-0.04, -10.0), (130000.01, 60.0), (130000.04, 60.0)],
)
def test_comment_round_trips_sub_0_05_offsets(h, max_db):
    c = w.reencoding_comment(_day(h, max_db))
    got = float(re.search(r"Original enthalpy: (\S+) J/kg", c).group(1))
    assert abs(got - h) < 1e-6
    assert got != 0.0 and got != 130000.0


def test_in_range_enthalpy_field_formatting_unchanged():
    text = w.design_day_text(_day(78500.0, 20.0))
    assert "78500.0" in text and "Original enthalpy" not in text


def test_w_has_four_sig_figs_on_minus_40_day():
    d = _day(-39500.0, -40.0)
    exact = d.humidity_ratio
    assert exact is not None and exact < 1e-3
    text = w.design_day_text(d)
    m = re.search(r"^\s*([0-9.]+),\s*!- Humidity Ratio at Maximum", text, re.M)
    assert m
    shown = float(m.group(1))
    assert abs(shown - exact) / exact < 5e-4
    assert len(m.group(1).split(".")[1].lstrip("0")) >= 4


def _ini_filters(config):
    from _pytest.config import parse_warning_filter

    return [
        parse_warning_filter(f, escape=False)
        for f in config.getini("filterwarnings")
        if f.startswith("ignore:")
    ]


def _is_filtered(config, message, category, module):
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        for action, msg, cat, mod, lineno in _ini_filters(config):
            warnings.filterwarnings(action, msg, cat, mod, lineno)
        warnings.warn_explicit(message, category, "x.py", 1, module=module)
    return not seen


def test_third_party_pandas_deprecation_is_filtered(pytestconfig):
    from pandas.errors import Pandas4Warning

    msg = "DatetimeIndex.dayofyear is deprecated and will be removed"
    assert _is_filtered(pytestconfig, msg, Pandas4Warning, "pvlib.solarposition")


def test_same_pandas_deprecation_from_our_module_is_not_filtered(pytestconfig):
    from pandas.errors import Pandas4Warning

    msg = "DatetimeIndex.dayofyear is deprecated and will be removed"
    assert not _is_filtered(pytestconfig, msg, Pandas4Warning, "meteoman.timegrid")
    assert not _is_filtered(pytestconfig, "something else", Pandas4Warning, "pvlib.solarposition")


def test_python_multipart_notice_is_filtered_but_lookalikes_are_not(pytestconfig):
    msg = "Please use `import python_multipart` instead."
    assert _is_filtered(pytestconfig, msg, PendingDeprecationWarning, "importlib._bootstrap")
    assert not _is_filtered(pytestconfig, msg, PendingDeprecationWarning, "meteoman.api")
    assert not _is_filtered(pytestconfig, msg, DeprecationWarning, "importlib._bootstrap")


def test_no_warnings_from_our_own_import_paths():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        g = lst_grid("2024-01-01", "2024-01-02", 1.13)
        assert from_lst(to_lst(g, 1.13), 1.13).equals(g)
        np.testing.assert_array_equal(from_lst(to_lst(g, 5.1), 5.1).asi8, g.asi8)
