"""Tester probes for T6 round 1 (architect's probes), derived in memory from the fixture."""

import time
from pathlib import Path

import pytest

from meteoman.epw.reader import epw_equal, read_epw
from meteoman.epw.validate import EpwValidationError
from meteoman.epw.writer import write_epw

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "epw" / "real_year_small.epw"


def _lines():
    return FIX.read_text().splitlines()


def _idx(lines, name):
    return next(i for i, ln in enumerate(lines) if ln.startswith(name))


def _read(lines, **kw):
    return read_epw("\n".join(lines) + "\n", **kw)


def _set(lines, row, col, val):
    ls = list(lines)
    parts = ls[row].split(",")
    parts[col] = val
    ls[row] = ",".join(parts)
    return ls


def _fails(lines, line_no, field, **kw):
    with pytest.raises(EpwValidationError) as ei:
        _read(lines, **kw)
    assert ei.value.line == line_no
    assert field in (ei.value.field or "")


def test_hour_1_5_rejected_with_line_and_field():
    ls = _lines()
    d = _idx(ls, "DATA PERIODS") + 1
    _fails(_set(ls, d + 1, 3, "1.5"), d + 2, "Hour")


def test_hour_1_0_accepted():
    ls = _lines()
    d = _idx(ls, "DATA PERIODS") + 1
    assert _read(_set(ls, d, 3, "1.0")) is not None


@pytest.mark.parametrize("val", ["1.5", "1e999", "-1e999", "nan", "inf"])
def test_records_per_hour_bad(val):
    ls = _lines()
    i = _idx(ls, "DATA PERIODS")
    _fails(_set(ls, i, 2, val), i + 1, "records per hour")


@pytest.mark.parametrize("val", ["1.5", "1e999"])
def test_period_count_bad(val):
    ls = _lines()
    i = _idx(ls, "DATA PERIODS")
    _fails(_set(ls, i, 1, val), i + 1, "number of data periods")


@pytest.mark.parametrize("val", ["1.5", "1e999"])
def test_ground_count_bad(val):
    ls = _lines()
    i = _idx(ls, "GROUND TEMPERATURES")
    _fails(_set(ls, i, 1, val), i + 1, "number of ground layers")


@pytest.mark.parametrize(
    "col,name", [(6, "latitude"), (7, "longitude"), (8, "time zone"), (9, "elevation")]
)
def test_location_inf_rejected(col, name):
    ls = _lines()
    _fails(_set(ls, 0, col, "1e999"), 1, name)


def test_year_overflow_rejected():
    ls = _lines()
    d = _idx(ls, "DATA PERIODS") + 1
    _fails(_set(ls, d, 0, "1e999"), d + 1, "Year", check_rows=False)


def test_400_period_header_fast():
    ls = _lines()
    i = _idx(ls, "DATA PERIODS")
    ls[i] = "DATA PERIODS,400,1," + ",".join(["Data,Sunday,1/1,12/31"] * 400)
    t = time.perf_counter()
    with pytest.raises(EpwValidationError) as ei:
        _read(ls)
    assert time.perf_counter() - t < 5
    assert ei.value.line == i + 1
    assert "more than one year" in str(ei.value)


def test_blank_soil_roundtrip_blanks():
    ls = _lines()
    i = _idx(ls, "GROUND TEMPERATURES")
    p = ls[i].split(",")
    p[3:6] = ["", "", ""]
    ls[i] = ",".join(p)
    epw = _read(ls)
    layer = epw.header.ground_temperatures[0]
    text = write_epw(epw)
    assert any(ln.startswith("GROUND TEMPERATURES,1,0.5,,,,") for ln in text.splitlines())
    assert epw_equal(epw, read_epw(text))
    assert (layer.conductivity, layer.density, layer.specific_heat) == (None, None, None)
