"""Tests for the DDY model and writer (T7)."""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import pytest

from meteoman.core.model import Site
from meteoman.ddy import DdyFile, DesignDay, ddy_text, design_day_name, write_ddy
from meteoman.ddy import writer as w

from .canned import (
    ALL_DAYS,
    COOLING_DB,
    COOLING_ENTHALPY,
    GOLDEN_FILE,
    HEATING_DB,
    HEATING_ENTHALPY,
    SITE,
)

FIXTURES = Path(__file__).parents[2] / "fixtures" / "ddy"
IDD = FIXTURES / "designday_idd_26_2.txt"
GOLDEN = FIXTURES / "golden_four_days.ddy"


# ---- IDD parsing -------------------------------------------------------------------------


def idd_objects() -> dict[str, list[tuple[str, str]]]:
    """object name -> [(field name, units)] in IDD order, from the vendored extract."""
    objects: dict[str, list[tuple[str, str]]] = {}
    current: list[tuple[str, str]] | None = None
    for raw in IDD.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("!") or not line:
            continue
        if re.fullmatch(r"[A-Za-z][\w:]*,", line):
            current = objects.setdefault(line[:-1], [])
            continue
        m = re.match(r"[AN]\d+\s*[,;]\s*\\field (.+)$", line)
        if m and current is not None:
            current.append((m.group(1).strip(), ""))
            continue
        m = re.match(r"\\units (\S+)", line)
        if m and current:
            current[-1] = (current[-1][0], m.group(1))
    return objects


def parse_objects(text: str) -> list[tuple[str, list[tuple[str, str, str]]]]:
    """Parse IDF text -> [(object type, [(value, field name, units)])]."""
    result = []
    current: list[tuple[str, str, str]] | None = None
    for raw in text.splitlines():
        if not raw.strip() or raw.startswith("!"):
            continue
        if not raw.startswith(" "):
            current = []
            result.append((raw.strip().rstrip(","), current))
            continue
        m = re.match(r"\s+(.*?)[,;]\s+!- (.*?)(?: \{(.*)\})?$", raw)
        assert m, f"unparseable line {raw!r}"
        assert current is not None
        current.append((m.group(1), m.group(2), m.group(3) or ""))
    return result


def day_fields(d: DesignDay) -> dict[str, str]:
    (_, fields), *_ = parse_objects(w.design_day_text(d))[:1]
    return {name: value for value, name, _ in fields}


# ---- IDD conformance -----------------------------------------------------------------------


def test_idd_extract_has_source_header():
    head = IDD.read_text(encoding="utf-8").splitlines()[:6]
    text = "\n".join(head)
    assert "https://raw.githubusercontent.com/NREL/EnergyPlus/v26.2.0/idd/" in text
    assert "v26.2.0" in text


def test_idd_extract_design_day_has_28_fields():
    assert len(idd_objects()["SizingPeriod:DesignDay"]) == 28


def test_design_day_field_count_and_order_match_idd():
    idd = idd_objects()["SizingPeriod:DesignDay"]
    assert list(w.DESIGN_DAY_FIELDS) == idd  # names, order and units


def test_written_design_day_has_idd_fields_in_order():
    idd = idd_objects()["SizingPeriod:DesignDay"]
    for day in ALL_DAYS:
        ((otype, fields),) = parse_objects(w.design_day_text(day))
        assert otype == "SizingPeriod:DesignDay"
        assert [(n, u) for _, n, u in fields] == idd


def test_site_location_fields_are_idd_prefix():
    idd = idd_objects()["Site:Location"]
    assert len(idd) == 6
    assert list(w.SITE_LOCATION_FIELDS) == idd[:5]
    otype, fields = parse_objects(ddy_text(GOLDEN_FILE))[0]
    assert otype == "Site:Location"
    assert [(n, u) for _, n, u in fields] == idd[:5]


# ---- golden files --------------------------------------------------------------------------


def test_golden_file_matches_exactly():
    assert ddy_text(GOLDEN_FILE) == GOLDEN.read_text(encoding="utf-8")


def test_golden_file_has_four_days_in_expected_order():
    objs = parse_objects(GOLDEN.read_text(encoding="utf-8"))
    assert [o for o, _ in objs] == ["Site:Location"] + ["SizingPeriod:DesignDay"] * 4
    names = [f[0][0] for _, f in objs[1:]]
    assert names == [
        "MeteoMan Jul Cooling DB 0.4% MCWB",
        "MeteoMan Jul Cooling Enthalpy 0.4% MCDB",
        "MeteoMan Jan Heating DB 99.6% MCWB",
        "MeteoMan Jan Heating Enthalpy 99.6% MCDB",
    ]


def test_write_ddy_to_file(tmp_path):
    out = write_ddy(GOLDEN_FILE, tmp_path / "x.ddy")
    assert out.read_bytes() == GOLDEN.read_bytes()
    assert b"\r" not in out.read_bytes()


# ---- per-day field checks ------------------------------------------------------------------


def test_cooling_db_day_fields():
    f = day_fields(COOLING_DB)
    assert f["Day Type"] == "SummerDesignDay"
    assert f["Month"] == "7" and f["Day of Month"] == "21"
    assert f["Maximum Dry-Bulb Temperature"] == "33.3"
    assert f["Daily Dry-Bulb Temperature Range"] == "10.2"
    assert f["Dry-Bulb Temperature Range Modifier Type"] == "DefaultMultipliers"
    assert f["Humidity Condition Type"] == "WetBulb"
    assert f["Wetbulb or DewPoint at Maximum Dry-Bulb"] == "23.8"
    assert f["Enthalpy at Maximum Dry-Bulb"] == ""
    assert f["Humidity Ratio at Maximum Dry-Bulb"] == ""
    assert f["Solar Model Indicator"] == "ASHRAEClearSky"
    assert f["Sky Clearness"] == "1.0"


def test_cooling_enthalpy_day_fields():
    f = day_fields(COOLING_ENTHALPY)
    assert f["Day Type"] == "SummerDesignDay"
    assert f["Humidity Condition Type"] == "Enthalpy"
    assert f["Enthalpy at Maximum Dry-Bulb"] == "78500.0"
    assert f["Wetbulb or DewPoint at Maximum Dry-Bulb"] == ""
    assert f["Humidity Ratio at Maximum Dry-Bulb"] == ""
    assert f["Sky Clearness"] == "1.0"


def test_heating_db_day_fields_non_zero_range():
    f = day_fields(HEATING_DB)
    assert f["Day Type"] == "WinterDesignDay"
    assert f["Humidity Condition Type"] == "WetBulb"
    assert f["Wetbulb or DewPoint at Maximum Dry-Bulb"] == "-13.5"
    assert f["Enthalpy at Maximum Dry-Bulb"] == ""
    assert f["Daily Dry-Bulb Temperature Range"] == "8.4"  # not zero (owner decision)
    # day's minimum = max - range = T_p
    assert float(f["Maximum Dry-Bulb Temperature"]) - float(
        f["Daily Dry-Bulb Temperature Range"]
    ) == pytest.approx(-20.6)
    assert f["Solar Model Indicator"] == "ASHRAEClearSky"
    assert f["Sky Clearness"] == "0.0"


def test_heating_enthalpy_day_fields_negative_enthalpy():
    f = day_fields(HEATING_ENTHALPY)
    assert f["Day Type"] == "WinterDesignDay"
    assert f["Humidity Condition Type"] == "Enthalpy"
    assert f["Enthalpy at Maximum Dry-Bulb"] == "-9650.0"
    assert f["Wetbulb or DewPoint at Maximum Dry-Bulb"] == ""
    assert f["Sky Clearness"] == "0.0"


@pytest.mark.parametrize("day", ALL_DAYS)
def test_common_fields(day):
    f = day_fields(day)
    assert f["Rain Indicator"] == f["Snow Indicator"] == f["Daylight Saving Time Indicator"] == "No"
    assert f["Barometric Pressure"] == "98900.0"
    for blank in (
        "Dry-Bulb Temperature Range Modifier Day Schedule Name",
        "Humidity Condition Day Schedule Name",
        "Daily Wet-Bulb Temperature Range",
        "Beam Solar Day Schedule Name",
        "Diffuse Solar Day Schedule Name",
        "Maximum Number Warmup Days",
        "Begin Environment Reset Mode",
    ):
        assert f[blank] == ""


def test_site_location_values():
    otype, fields = parse_objects(ddy_text(GOLDEN_FILE))[0]
    assert [v for v, _, _ in fields] == [
        "Chicago Ohare Intl Ap",
        "41.98",
        "-87.92",
        "-6.0",
        "201.8",
    ]


def test_fractional_time_zone_and_name_sanitised():
    site = Site(lat=-33.5, lon=151.0, elevation_m=10, tz_offset_h=5.75, name="A, B; C!\nD")
    _, fields = parse_objects(ddy_text(DdyFile(site, ())))[0]
    assert [v for v, _, _ in fields] == ["A B C D", "-33.5", "151.0", "5.75", "10.0"]


def test_empty_design_day_list_still_has_site():
    objs = parse_objects(ddy_text(DdyFile(SITE, ())))
    assert [o for o, _ in objs] == ["Site:Location"]


def test_clearness_override_for_cooling():
    d = dataclasses.replace(COOLING_DB, sky_clearness=0.9)
    assert day_fields(d)["Sky Clearness"] == "0.9"


def test_heating_clearness_default_zero_and_cooling_default_one():
    assert HEATING_DB.sky_clearness == 0.0
    assert COOLING_DB.sky_clearness == 1.0


# ---- names ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("month", "kind", "metric", "p", "expected"),
    [
        (7, "Cooling", "DB", 0.4, "MeteoMan Jul Cooling DB 0.4% MCWB"),
        (1, "Heating", "DB", 99.6, "MeteoMan Jan Heating DB 99.6% MCWB"),
        (12, "Cooling", "DB", 1, "MeteoMan Dec Cooling DB 1% MCWB"),
        (8, "Cooling", "Enthalpy", 2.0, "MeteoMan Aug Cooling Enthalpy 2% MCDB"),
        (2, "Heating", "Enthalpy", 99.0, "MeteoMan Feb Heating Enthalpy 99% MCDB"),
    ],
)
def test_names(month, kind, metric, p, expected):
    assert design_day_name(month, kind, metric, p) == expected


# ---- validation ----------------------------------------------------------------------------


def test_duplicate_names_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        DdyFile(SITE, (COOLING_DB, COOLING_DB))


def test_humidity_value_must_match_metric():
    with pytest.raises(ValueError):
        dataclasses.replace(COOLING_DB, wet_bulb_c=None)
    with pytest.raises(ValueError):
        dataclasses.replace(COOLING_DB, enthalpy_j_kg=1000.0)
    with pytest.raises(ValueError):
        dataclasses.replace(COOLING_ENTHALPY, enthalpy_j_kg=None)
    with pytest.raises(ValueError):
        dataclasses.replace(COOLING_ENTHALPY, wet_bulb_c=20.0)


@pytest.mark.parametrize(
    "change",
    [
        {"month": 0},
        {"month": 13},
        {"day_of_month": 31, "month": 4},
        {"percentile": 0.0},
        {"percentile": 100.0},
        {"kind": "Warm"},
        {"metric": "RH"},
        {"max_db_c": 71.0},
        {"max_db_c": float("nan")},
        {"daily_range_k": -0.1},
        {"pressure_pa": 20000.0},
        {"wind_speed_ms": 41.0},
        {"wind_dir_deg": 361.0},
        {"sky_clearness": 1.3},
    ],
)
def test_invalid_values_rejected(change):
    with pytest.raises(ValueError):
        dataclasses.replace(COOLING_DB, **change)


def test_invalid_site_rejected():
    bad = Site(lat=91.0, lon=0.0, elevation_m=0.0, tz_offset_h=0.0, name="x")
    with pytest.raises(ValueError):
        DdyFile(bad, ())


def test_design_days_accepts_list():
    f = DdyFile(SITE, [COOLING_DB])
    assert isinstance(f.design_days, tuple)
