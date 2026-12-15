"""Tester tests for T35 round 1: missing-';' detection, non-finite and lossy numbers."""

from __future__ import annotations

import pytest

from meteoman.ddy import DdyParseError, read_ddy

BASE = [
    "Day A", "7", "21", "SummerDesignDay", "34.5", "10.2", "DefaultMultipliers", "",
    "WetBulb", "22.1", "", "", "", "", "98000", "4.5", "230", "No", "No", "No",
    "ASHRAEClearSky", "", "", "", "", "1.0", "", "FullResetAtBeginEnvironment",
]  # fmt: skip
LOC = "Site:Location,\n  Somewhere,\n  45.5,\n  -75.25,\n  -5,\n  120;\n"


def day(over=None, name=None, end=";"):
    vals = list(BASE)
    for i, v in (over or {}).items():
        vals[i] = v
    if name:
        vals[0] = name
    return "SizingPeriod:DesignDay,\n" + ",\n".join("  " + v for v in vals) + end + "\n"


def err(text):
    with pytest.raises(DdyParseError) as ei:
        read_ddy(text)
    return ei.value


def test_day_named_with_object_type_suffix_parses():
    p = read_ddy(LOC + day(name="Training Site:Location"))
    assert len(p.days) == 1
    assert p.days[0].fields["name"].value == "Training Site:Location"
    p = read_ddy(LOC + day(name="My SizingPeriod:DesignDay"))
    assert p.days[0].fields["name"].value == "My SizingPeriod:DesignDay"


def test_version_missing_semicolon_before_day_not_silent():
    text = "Version,26.2\n" + LOC + day()
    e = err(text)
    assert e.line == 1 and "no closing ';'" in e.message
    # inside an ignored object between two days: the Version line (line n)
    first = LOC + day()
    n = first.count("\n") + 1
    e = err(first + "Version,26.2\n" + day(name="Day B"))
    assert e.line == n and "Version" in e.message


def test_ignored_object_missing_semicolon_other_type():
    e = err(LOC + "Foo,\n  bar\n" + day())
    assert e.line == LOC.count("\n") + 1


def test_site_location_missing_semicolon_before_version():
    text = "Site:Location,\n  Somewhere,\n  45.5,\n  -75.25,\n  -5,\n  120\nVersion,26.2;\n" + day()
    e = err(text)
    assert e.line == 1 and "Site:Location has no closing" in e.message


def test_day_semicolon_deleted_before_next_day():
    text = LOC + day(end="") + day(name="Day B")
    e = err(text)
    assert e.line == LOC.count("\n") + 1
    assert "SizingPeriod:DesignDay has no closing" in e.message


def test_day_semicolon_typed_as_comma_before_next_day():
    text = LOC + day(end=",") + day(name="Day B")
    e = err(text)
    assert e.line == LOC.count("\n") + 1
    # and before a Site:Location
    e = err(day(end=",") + LOC)
    assert e.line == 1


def test_same_line_joined_text_is_not_flagged():
    # a comment-free single line with a space-separated name still parses
    assert read_ddy(LOC + day(name="Site:Location Day")).days[0].fields["name"].value


def test_unknown_next_object_keeps_extra_fields_error():
    text = LOC + day(end=",").rstrip("\n") + "\nFoo;\n"
    e = err(text)
    assert "no closing" not in e.message


@pytest.mark.parametrize("val", ["1e999", "-1e999", "inf", "nan", "Infinity"])
def test_month_nonfinite(val):
    e = err(LOC + day({1: val}))
    month_line = LOC.count("\n") + 3
    assert e.line == month_line
    assert "Month" in e.message


def test_range_nonfinite_real_field():
    e = err(LOC + day({5: "1e999"}))
    assert e.line == LOC.count("\n") + 7
    assert "Daily Dry-Bulb Temperature Range" in e.message
    assert "finite" in e.message


def test_latitude_nonfinite():
    e = err(LOC.replace("45.5", "1e999") + day())
    assert e.line == 3 and "Latitude" in e.message


def test_month_float_rounded_reads_as_seven():
    assert read_ddy(LOC + day({1: "7.0000000000000001"})).days[0].fields["month"].value == 7


def test_day_of_month_float_rounded_reads_as_21():
    p = read_ddy(LOC + day({2: "21.0000000000000001"}))
    assert p.days[0].fields["day_of_month"].value == 21


@pytest.mark.parametrize("val", ["7", "7.0", "0.7e1", "70e-1", "+7"])
def test_month_integral_forms_accepted(val):
    assert read_ddy(LOC + day({1: val})).days[0].fields["month"].value == 7


def test_fractional_month_still_rejected():
    assert err(LOC + day({1: "7.5"})).line == LOC.count("\n") + 3
