"""Tester tests for T35 round 2: extreme numbers in integer fields, all through read_ddy."""

from __future__ import annotations

from pathlib import Path

import pytest

from meteoman.ddy import DdyParseError, read_ddy

from .test_reader_tester_r1 import LOC, day

GOLDEN = Path(__file__).resolve().parents[2] / "fixtures" / "ddy" / "golden_four_days.ddy"
BASE_LINE = LOC.count("\n") + 2  # line of base-index 0 (day name); index i is BASE_LINE + i

EXTREME = [
    "1e-9999999999999999999", "0e9999999999999999999", "1e9999999999999999999",
    "-1e9999999999999999999", "1e300", "1e999", "-1e999", "1e-999", "0e-9999999999",
    "inf", "-inf", "nan", "Infinity", "9" * 400, "-" + "9" * 400, "9" * 400 + ".5",
    "0." + "0" * 400 + "1", "1e+9999999999999999999", "1E999999999999",
]  # fmt: skip


def _check(text, line, field):
    with pytest.raises(Exception) as ei:  # noqa: PT011 - the type is asserted next
        read_ddy(text)
    assert type(ei.value) is DdyParseError, repr(ei.value)
    assert ei.value.line == line
    assert field in ei.value.message


@pytest.mark.parametrize("val", EXTREME)
def test_month_extreme(val):
    _check(LOC + day({1: val}), BASE_LINE + 1, "Month")


@pytest.mark.parametrize("val", EXTREME)
def test_day_of_month_extreme(val):
    _check(LOC + day({2: val}), BASE_LINE + 2, "Day of Month")


@pytest.mark.parametrize("val", ["7.5", "7.0000001", "1e-3"])
def test_not_whole_number_message(val):
    with pytest.raises(DdyParseError) as ei:
        read_ddy(LOC + day({1: val}))
    assert "whole number" in ei.value.message and ei.value.line == BASE_LINE + 1


@pytest.mark.parametrize(
    ("val", "want"), [("7", 7), ("7.0", 7), ("0.7e1", 7), ("70e-1", 7), ("+7", 7),
                      ("7.0000000000000001", 7)],
)  # fmt: skip
def test_whole_numbers_still_read_as_int(val, want):
    v = read_ddy(LOC + day({1: val})).days[0].fields["month"].value
    assert v == want and type(v) is int


def test_golden_file_month_extremes():
    text = GOLDEN.read_text(encoding="utf-8")
    assert read_ddy(text).days
    lines = text.split("\n")
    idx = next(i for i, ln in enumerate(lines) if "!- Month" in ln)
    for val in ("1e-9999999999999999999", "0e9999999999999999999", "9" * 400):
        bad = lines.copy()
        bad[idx] = f"    {val},                       !- Month"
        with pytest.raises(Exception) as ei:  # noqa: PT011
            read_ddy("\n".join(bad))
        assert type(ei.value) is DdyParseError
        assert ei.value.line == idx + 1 and "Month" in ei.value.message


def test_reader_has_no_decimal_import():
    src = (Path(__file__).resolve().parents[3] / "src/meteoman/ddy/reader.py").read_text()
    assert "Decimal" not in src and "decimal" not in src.lower().replace("decimal point", "")
