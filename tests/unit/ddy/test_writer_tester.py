"""Tester checks for T7: independent parse of the written DDY against the vendored IDD extract."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from meteoman.ddy.model import DdyFile, DesignDay
from meteoman.ddy.writer import ddy_text, write_ddy

from .canned import SITE

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "ddy"
IDD = (FIXTURES / "designday_idd_26_2.txt").read_text(encoding="utf-8")


def _idd_object(name: str) -> list[tuple[str, str]]:
    """(field name, units) for each field of ``name`` in the vendored IDD extract."""
    lines = IDD.split("\n")
    start = lines.index(f"{name},")
    out: list[list[str]] = []
    for line in lines[start + 1 :]:
        if line and not line[0].isspace() and not line.startswith("!"):
            break
        m = re.match(r"\s+[AN]\d+\s*[,;]\s*\\field (.*)", line)
        if m:
            out.append([m.group(1).strip(), ""])
        m = re.match(r"\s+\\units (\S+)", line)
        if m and out:
            out[-1][1] = m.group(1)
    return [(a, b) for a, b in out]


def _objects(text: str) -> list[list[tuple[str, str]]]:
    """Parse IDF text into objects: list of (type, [(value, comment)])."""
    objs = []
    cur = None
    for line in text.split("\n"):
        if not line.strip() or line.startswith("!"):
            continue
        if not line.startswith(" "):
            cur = [(line.rstrip(","), "")]
            objs.append(cur)
            continue
        m = re.match(r"\s{4}(.*?)([,;])\s+!- (.*)$", line)
        assert m, line
        cur.append((m.group(1), m.group(3)))
    return objs


def _written_days(days: list[DesignDay]) -> list[list[tuple[str, str]]]:
    text = ddy_text(DdyFile(SITE, tuple(days)))
    return [o for o in _objects(text) if o[0][0] == "SizingPeriod:DesignDay"]


def _day(**kw) -> DesignDay:
    base = dict(
        month=7,
        kind="Cooling",
        metric="DB",
        percentile=0.4,
        max_db_c=33.0,
        daily_range_k=10.0,
        pressure_pa=98000.0,
        wind_speed_ms=3.0,
        wind_dir_deg=180.0,
        wet_bulb_c=22.0,
    )
    base.update(kw)
    return DesignDay(**base)


def test_idd_extract_has_28_design_day_fields_and_6_site_fields():
    assert len(_idd_object("SizingPeriod:DesignDay")) == 28
    assert len(_idd_object("Site:Location")) == 6


def test_idd_extract_header_records_source_and_tag():
    head = IDD.split("\n")[:6]
    joined = "\n".join(head)
    assert (
        "https://raw.githubusercontent.com/NREL/EnergyPlus/v26.2.0/idd/Energy%2B.idd.in" in joined
    )
    assert "v26.2.0" in joined


@pytest.mark.parametrize(
    "kind,metric", [(k, m) for k in ("Cooling", "Heating") for m in ("DB", "Enthalpy")]
)
def test_written_field_names_and_units_equal_idd(kind, metric):
    kw = {"wet_bulb_c": 10.0} if metric == "DB" else {"wet_bulb_c": None, "enthalpy_j_kg": 50000.0}
    (obj,) = _written_days([_day(kind=kind, metric=metric, **kw)])
    idd = _idd_object("SizingPeriod:DesignDay")
    assert len(obj) - 1 == len(idd)
    for (_value, comment), (name, units) in zip(obj[1:], idd, strict=True):
        assert comment == (f"{name} {{{units}}}" if units else name)


def test_site_location_fields_are_idd_prefix():
    site_obj = [o for o in _objects(ddy_text(DdyFile(SITE, ()))) if o[0][0] == "Site:Location"][0]
    idd = _idd_object("Site:Location")
    for (_v, comment), (name, units) in zip(site_obj[1:], idd, strict=False):
        assert comment == (f"{name} {{{units}}}" if units else name)


def test_object_terminated_by_single_semicolon_at_last_field():
    text = ddy_text(DdyFile(SITE, (_day(),)))
    dd = text[text.index("\nSizingPeriod:DesignDay,") :]
    body = "\n".join(line.split("!-")[0] for line in dd.split("\n"))
    assert body.count(";") == 1
    assert re.search(r"^\s+;\s+!- Begin Environment Reset Mode$", dd, re.M)


@pytest.mark.parametrize("month", range(1, 13))
@pytest.mark.parametrize("kind", ["Cooling", "Heating"])
def test_names_all_months(month, kind):
    abbr = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[month - 1]
    d = _day(month=month, kind=kind, percentile=0.4 if kind == "Cooling" else 99.6)
    p = "0.4" if kind == "Cooling" else "99.6"
    assert d.name == f"MeteoMan {abbr} {kind} DB {p}% MCWB"


def test_name_enthalpy_and_integer_percentiles():
    d = _day(metric="Enthalpy", wet_bulb_c=None, enthalpy_j_kg=70000.0, percentile=1.0)
    assert d.name == "MeteoMan Jul Cooling Enthalpy 1% MCDB"
    d = _day(kind="Heating", percentile=99.0)
    assert d.name == "MeteoMan Jul Heating DB 99% MCWB"


def test_db_day_humidity_fields():
    (o,) = _written_days([_day()])
    v = [x[0] for x in o[1:]]
    assert v[8] == "WetBulb" and v[9] == "22.0"
    assert v[10] == v[11] == v[12] == v[13] == ""


def test_enthalpy_day_humidity_fields():
    (o,) = _written_days([_day(metric="Enthalpy", wet_bulb_c=None, enthalpy_j_kg=65432.1)])
    v = [x[0] for x in o[1:]]
    assert v[8] == "Enthalpy" and v[12] == "65432.1"
    assert v[9] == v[10] == v[11] == v[13] == ""


def test_solar_fields_cooling_and_heating():
    cool, heat = _written_days([_day(), _day(kind="Heating", percentile=99.6, max_db_c=-5.0)])
    for o, clear in ((cool, 1.0), (heat, 0.0)):
        v = [x[0] for x in o[1:]]
        assert v[20] == "ASHRAEClearSky"
        assert float(v[25]) == clear
        assert v[21] == v[22] == v[23] == v[24] == ""
        assert v[17:20] == ["No", "No", "No"]


def test_cooling_clearness_override_is_written():
    (o,) = _written_days([_day(sky_clearness=0.9)])
    assert o[26][0] == "0.9"


def test_day_types_and_day_of_month():
    cool, heat = _written_days([_day(), _day(kind="Heating", percentile=99.6, max_db_c=-5.0)])
    assert [cool[4][0], heat[4][0]] == ["SummerDesignDay", "WinterDesignDay"]
    assert cool[3][0] == heat[3][0] == "21"


def test_heating_range_nonzero_and_minimum_is_percentile():
    t_p, rng = -20.6, 8.4
    d = _day(kind="Heating", percentile=99.6, max_db_c=t_p + rng, daily_range_k=rng)
    (o,) = _written_days([d])
    assert float(o[5][0]) == pytest.approx(-12.2)
    assert float(o[6][0]) == pytest.approx(8.4)
    assert float(o[5][0]) - float(o[6][0]) == pytest.approx(t_p)
    assert o[7][0] == "DefaultMultipliers"


def test_golden_days_match_expected_field_values():
    golden = (FIXTURES / "golden_four_days.ddy").read_text(encoding="utf-8")
    days = [o for o in _objects(golden) if o[0][0] == "SizingPeriod:DesignDay"]
    expected = {
        "MeteoMan Jul Cooling DB 0.4% MCWB": (
            "SummerDesignDay",
            "33.3",
            "10.2",
            "WetBulb",
            "23.8",
            "",
            "1.0",
        ),
        "MeteoMan Jul Cooling Enthalpy 0.4% MCDB": (
            "SummerDesignDay",
            "30.5",
            "9.1",
            "Enthalpy",
            "",
            "78500.0",
            "1.0",
        ),
        "MeteoMan Jan Heating DB 99.6% MCWB": (
            "WinterDesignDay",
            "-12.2",
            "8.4",
            "WetBulb",
            "-13.5",
            "",
            "0.0",
        ),
        "MeteoMan Jan Heating Enthalpy 99.6% MCDB": (
            "WinterDesignDay",
            "-13.7",
            "8.4",
            "HumidityRatio",
            "",
            "",
            "0.0",
        ),
    }
    assert [o[1][0] for o in days] == list(expected)
    for o in days:
        v = [x[0] for x in o[1:]]
        assert len(v) == 28
        got = (v[3], v[4], v[5], v[8], v[9], v[12], v[25])
        assert got == expected[v[0]]
        assert v[10] == v[13] == ""
        assert v[11] == ("0.00166923" if v[8] == "HumidityRatio" else "")


def test_write_ddy_roundtrip_bytes(tmp_path):
    days = (_day(), _day(kind="Heating", percentile=99.6, max_db_c=-5.0))
    f = DdyFile(SITE, days)
    p = write_ddy(f, tmp_path / "x.ddy")
    raw = p.read_bytes()
    assert raw == ddy_text(f).encode("utf-8")
    assert b"\r" not in raw
