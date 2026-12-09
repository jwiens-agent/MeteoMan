"""Round-1 fixes for T6: integral/finite numbers, bounded sequence check, blank soil = None.

Inputs are derived in memory from the hand-built fixture; no third-party file is stored.
"""

from pathlib import Path

import pytest

from meteoman.epw import GroundTemperatureLayer, write_epw
from meteoman.epw.reader import epw_equal, read_epw
from meteoman.epw.validate import EpwValidationError

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "epw" / "real_year_small.epw"


def _lines() -> list[str]:
    return FIX.read_text().splitlines()


def _read(lines: list[str], **kw):
    return read_epw("\n".join(lines) + "\n", **kw)


def _index(lines: list[str], name: str) -> int:
    return next(i for i, ln in enumerate(lines) if ln.startswith(name))


def _expect(lines, line_no, field, **kw):
    with pytest.raises(EpwValidationError) as ei:
        _read(lines, **kw)
    assert ei.value.line == line_no
    assert ei.value.field is not None and field in ei.value.field
    return ei.value


# --- 1. integral and finite numbers -------------------------------------------------------


@pytest.mark.parametrize(
    ("col", "value", "field"),
    [
        (1, "1.5", "2 (Month)"),
        (2, "1.5", "3 (Day)"),
        (3, "1.5", "4 (Hour)"),
        (4, "0.5", "5 (Minute)"),
    ],
)
def test_fractional_time_fields_are_rejected_with_line_and_field(col, value, field):
    lines = _lines()
    row = lines[9].split(",")
    row[col] = value
    lines[9] = ",".join(row)
    _expect(lines, 10, field, check_rows=False)


def test_year_overflow_is_rejected_with_line_and_field():
    lines = _lines()
    row = lines[8].split(",")
    row[0] = "1e999"
    lines[8] = ",".join(row)
    _expect(lines, 9, "1 (Year)", check_rows=False)


def test_whole_valued_floats_are_accepted_in_time_fields():
    lines = _lines()
    row = lines[8].split(",")
    row[3] = "1.0"
    lines[8] = ",".join(row)
    assert _read(lines)  # hour "1.0" == hour 1


def test_dry_bulb_infinite_is_rejected():
    lines = _lines()
    row = lines[8].split(",")
    row[6] = "1e999"
    lines[8] = ",".join(row)
    _expect(lines, 9, "7 (Dry Bulb", check_rows=False)


@pytest.mark.parametrize("bad", ["1.5", "1e999"])
def test_records_per_hour_not_integral_or_finite(bad):
    lines = _lines()
    i = _index(lines, "DATA PERIODS")
    parts = lines[i].split(",")
    parts[2] = bad
    lines[i] = ",".join(parts)
    _expect(lines, i + 1, "records per hour")


@pytest.mark.parametrize("bad", ["1.5", "1e999"])
def test_period_count_not_integral_or_finite(bad):
    lines = _lines()
    i = _index(lines, "DATA PERIODS")
    parts = lines[i].split(",")
    parts[1] = bad
    lines[i] = ",".join(parts)
    _expect(lines, i + 1, "number of data periods")


@pytest.mark.parametrize("bad", ["1.5", "1e999"])
def test_ground_layer_count_not_integral_or_finite(bad):
    lines = _lines()
    i = _index(lines, "GROUND TEMPERATURES")
    parts = lines[i].split(",")
    parts[1] = bad
    lines[i] = ",".join(parts)
    _expect(lines, i + 1, "number of ground layers")


def test_integral_float_counts_are_accepted():
    lines = _lines()
    for name in ("GROUND TEMPERATURES", "DATA PERIODS"):
        i = _index(lines, name)
        parts = lines[i].split(",")
        parts[1] += ".0"
        if name == "DATA PERIODS":
            parts[2] += ".0"
        lines[i] = ",".join(parts)
    assert _read(lines)


@pytest.mark.parametrize(
    ("idx", "field"), [(6, "latitude"), (7, "longitude"), (8, "time zone"), (9, "elevation")]
)
def test_location_numbers_must_be_finite(idx, field):
    lines = _lines()
    parts = lines[0].split(",")
    parts[idx] = "1e999"
    lines[0] = ",".join(parts)
    _expect(lines, 1, field)


def test_ground_value_must_be_finite():
    lines = _lines()
    i = _index(lines, "GROUND TEMPERATURES")
    parts = lines[i].split(",")
    parts[6] = "1e999"
    lines[i] = ",".join(parts)
    _expect(lines, i + 1, "ground layer 1")


# --- 2. bounded sequence check ----------------------------------------------------------


def test_many_periods_fail_fast_naming_the_data_periods_line():
    lines = _lines()
    i = _index(lines, "DATA PERIODS")
    n = 400
    parts = ["DATA PERIODS", str(n), "1"] + ["Data", "Sunday", "1/1", "12/31"] * n
    lines[i] = ",".join(parts)
    err = _expect(lines, i + 1, "data periods")
    assert "more than one year" in err.detail


def test_two_full_year_periods_are_rejected():
    lines = _lines()
    i = _index(lines, "DATA PERIODS")
    lines[i] = "DATA PERIODS,2,1,A,Sunday,1/1,12/31,B,Sunday,1/1,12/31"
    err = _expect(lines, i + 1, "data periods")
    assert "more than one year" in err.detail


# --- 3. blank soil properties are None ---------------------------------------------------


def test_blank_soil_properties_read_as_none_and_round_trip_blank():
    lines = _lines()
    i = _index(lines, "GROUND TEMPERATURES")
    lines[i] = lines[i].replace("0.5,1.4,1800.0,1200.0", ".5,,,", 1)
    a = _read(lines)
    layer = a.header.ground_temperatures[0]
    assert (layer.conductivity, layer.density, layer.specific_heat) == (None, None, None)
    text = write_epw(a)
    ground = next(ln for ln in text.splitlines() if ln.startswith("GROUND"))
    assert ground.startswith("GROUND TEMPERATURES,1,0.5,,,,")
    assert epw_equal(read_epw(text), a)


def test_explicit_soil_properties_round_trip_as_numbers():
    a = read_epw(FIX.read_bytes())
    layer = a.header.ground_temperatures[0]
    assert (layer.conductivity, layer.density, layer.specific_heat) == (1.4, 1800.0, 1200.0)
    text = write_epw(a)
    assert "GROUND TEMPERATURES,1,0.5,1.4,1800.0,1200.0," in text
    assert epw_equal(read_epw(text), a)


def test_layer_accepts_none_fields():
    layer = GroundTemperatureLayer(0.5, None, None, None, tuple(range(12)))
    assert layer.conductivity is None
