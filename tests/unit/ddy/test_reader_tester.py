"""Tester tests for T35: reader edge cases, every §12.3 error class with its line, IDD tables.

Written independently of test_reader.py / test_fields.py (own IDD parser, own expected values).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from meteoman.core.errors import MeteoManError
from meteoman.ddy import DESIGN_DAY_FIELDS, SITE_LOCATION_FIELDS, DdyParseError, read_ddy

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "ddy"

# ---------------------------------------------------------------- helpers

# 28 fields: name, month, day, day_type, max_db, range, mod type, mod sched, hum type, hum value,
# hum sched, hum ratio, enthalpy, wb range, pressure, wind speed, wind dir, rain, snow, dst,
# solar model, beam, diffuse, taub, taud, clearness, warmup, reset
BASE = [
    "Day A", "7", "21", "SummerDesignDay", "34.5", "10.2", "DefaultMultipliers", "",
    "WetBulb", "22.1", "", "", "", "", "98000", "4.5", "230", "No", "No", "No",
    "ASHRAEClearSky", "", "", "", "", "1.0", "", "FullResetAtBeginEnvironment",
]  # fmt: skip
KEYS = [f.key for f in DESIGN_DAY_FIELDS]
LOC = "Site:Location,\n  Somewhere,\n  45.5,\n  -75.25,\n  -5,\n  120;\n"


def day(over: dict[int, str] | None = None, n: int | None = None) -> str:
    vals = list(BASE)
    for i, v in (over or {}).items():
        vals[i] = v
    if n is not None:
        vals = vals[:n]
    return "SizingPeriod:DesignDay,\n" + ",\n".join("  " + v for v in vals) + ";\n"


def err(text: str | bytes) -> DdyParseError:
    with pytest.raises(DdyParseError) as ei:
        read_ddy(text)
    return ei.value


def vals(parsed, i=0):
    d = parsed.days[i]
    return {k: (f.value, f.is_default) for k, f in d.fields.items()}


PLAIN = LOC + day()
PLAIN_VALS = vals(read_ddy(PLAIN))


# ---------------------------------------------------------------- tables vs IDD


def parse_idd(path: Path) -> dict[str, list[dict]]:
    objs: dict[str, list[dict]] = {}
    cur: list[dict] | None = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if not s or s.startswith("!"):
            continue
        m = re.match(r"^([A-Za-z][\w:]*)\s*,\s*$", s)
        if m and not s.startswith("\\"):
            cur = objs.setdefault(m.group(1), [])
            continue
        m = re.match(r"^[AN]\d+\s*[,;]\s*\\field\s+(.*)$", s)
        if m and cur is not None:
            cur.append({"name": m.group(1).strip(), "choices": [], "req": False, "excl": False})
            continue
        if cur and s.startswith("\\") and cur and cur[-1:]:
            f = cur[-1]
            tag, _, rest = s[1:].partition(" ")
            rest = rest.strip()
            if tag == "units":
                f["units"] = rest
            elif tag == "type":
                f["type"] = rest
            elif tag == "default":
                f["default"] = rest
            elif tag == "minimum":
                f["min"] = float(rest)
            elif tag in ("maximum", "maximum<"):
                f["max"] = float(rest)
                f["excl"] = tag == "maximum<"
            elif tag == "key":
                f["choices"].append(rest)
            elif tag == "required-field":
                f["req"] = True
    return objs


IDD = parse_idd(FIX / "designday_idd_26_2.txt")


@pytest.mark.parametrize(
    ("obj", "table"),
    [("Site:Location", SITE_LOCATION_FIELDS), ("SizingPeriod:DesignDay", DESIGN_DAY_FIELDS)],
)
def test_tables_equal_idd(obj, table):
    idd = IDD[obj]
    assert len(idd) == len(table)
    for i, spec in zip(idd, table, strict=True):
        assert spec.idd_name == i["name"]
        assert spec.units == i.get("units")
        assert spec.minimum == i.get("min")
        assert spec.maximum == i.get("max")
        assert spec.maximum_exclusive == i["excl"]
        assert list(spec.choices) == i["choices"]
        assert spec.required == i["req"]
        d = i.get("default")
        if d is None:
            assert spec.default is None, spec.idd_name
        elif spec.kind in ("real", "integer"):
            assert spec.default == float(d)
        else:
            assert spec.default == d


def test_table_sizes_and_elevation():
    assert (len(SITE_LOCATION_FIELDS), len(DESIGN_DAY_FIELDS)) == (6, 28)
    el = next(f for f in SITE_LOCATION_FIELDS if f.key == "elevation")
    assert (el.minimum, el.maximum, el.maximum_exclusive) == (-300.0, 8900.0, True)
    assert sum(f.maximum_exclusive for f in SITE_LOCATION_FIELDS + DESIGN_DAY_FIELDS) == 1


# ---------------------------------------------------------------- fixtures


def test_golden_and_synthetic_in_file_order():
    g = read_ddy((FIX / "golden_four_days.ddy").read_bytes())
    assert [d.line for d in g.days] == [11, 41, 71, 103]
    assert [d.index for d in g.days] == [0, 1, 2, 3]
    for d in g.days:
        for i, k in enumerate(KEYS):
            assert d.fields[k].line is None or d.fields[k].line == d.line + 1 + i
    s = read_ddy((FIX / "ashrae_style_synthetic.ddy").read_bytes())
    assert len(s.days) == 14
    assert [d.line for d in s.days] == sorted(d.line for d in s.days)
    types = {d.fields["humidity_condition_type"].value for d in s.days}
    assert {"WetBulb", "DewPoint", "Enthalpy", "HumidityRatio"} <= types
    assert {d.fields["solar_model"].value for d in s.days} >= {"ASHRAETau", "ASHRAEClearSky"}
    assert [t for t, _ in s.ignored] == [
        "RunPeriodControl:DaylightSavingTime",
        "Schedule:Day:Hourly",
    ]
    assert len(s.notes) == 1 and "Ignored 2 other object(s)" in s.notes[0]
    assert s.location is not None


def test_golden_first_day_values():
    g = read_ddy((FIX / "golden_four_days.ddy").read_bytes())
    f = g.days[0].fields
    for k in ("name", "month", "max_dry_bulb", "pressure", "wind_speed", "wind_direction"):
        assert f[k].text is not None and f[k].is_default is False
    assert isinstance(f["month"].value, int)
    assert f["humidity_condition_type"].value in (
        "WetBulb",
        "DewPoint",
        "Enthalpy",
        "HumidityRatio",
    )


def test_writer_roundtrip():
    from meteoman.ddy import ddy_text

    from .canned import GOLDEN_FILE

    p = read_ddy(ddy_text(GOLDEN_FILE))
    assert len(p.days) == len(GOLDEN_FILE.design_days)
    assert [d.fields["max_dry_bulb"].value for d in p.days] == pytest.approx(
        [d.max_db_c for d in GOLDEN_FILE.design_days]
    )
    assert p.location is not None and p.location.latitude == pytest.approx(GOLDEN_FILE.site.lat)


# ---------------------------------------------------------------- variations


def test_plain_values():
    assert PLAIN_VALS["max_dry_bulb"] == (34.5, False)
    assert PLAIN_VALS["month"] == (7, False)
    assert PLAIN_VALS["day_type"] == ("SummerDesignDay", False)
    assert PLAIN_VALS["rain"] == ("No", False)
    assert PLAIN_VALS["pressure"] == (98000.0, False)
    assert PLAIN_VALS["max_warmup_days"][1] is True or PLAIN_VALS["max_warmup_days"][0] is None


@pytest.mark.parametrize("eol", ["\n", "\r\n", "\r"])
def test_line_endings(eol):
    t = PLAIN.replace("\n", eol)
    p = read_ddy(t)
    assert vals(p) == PLAIN_VALS
    assert read_ddy(t.encode()).days[0].line == read_ddy(PLAIN).days[0].line
    assert [f.line for f in p.days[0].fields.values()] == [
        f.line for f in read_ddy(PLAIN).days[0].fields.values()
    ]


def test_mixed_line_endings():
    parts = PLAIN.split("\n")
    seps = ["\n", "\r\n", "\r"]
    t = "".join(p + seps[i % 3] for i, p in enumerate(parts[:-1])) + parts[-1]
    assert vals(read_ddy(t)) == PLAIN_VALS


def test_bom_bytes_and_str():
    assert vals(read_ddy(b"\xef\xbb\xbf" + PLAIN.encode())) == PLAIN_VALS
    assert vals(read_ddy("\ufeff" + PLAIN)) == PLAIN_VALS
    assert read_ddy(b"\xef\xbb\xbf" + PLAIN.encode()).notes == ()


def test_cp1252_name_with_note():
    t = (LOC + day({0: "Caf\u00e9 \u201cX\u201d"})).encode("cp1252")
    p = read_ddy(t)
    assert p.days[0].name == "Caf\u00e9 \u201cX\u201d"
    assert len(p.notes) == 1 and "cp1252" in p.notes[0]
    assert vals(p).items() >= {("max_dry_bulb", (34.5, False))}


def test_latin1_fallback_note():
    p = read_ddy((LOC + day({0: "A\x81B"})).encode("latin-1"))
    assert len(p.notes) == 1 and "latin-1" in p.notes[0]


def test_utf8_no_note():
    assert read_ddy((LOC + day({0: "Caf\u00e9"})).encode()).notes == ()


def test_lowercase_keys():
    t = PLAIN.replace("SizingPeriod:DesignDay", "sizingperiod:designday").replace(
        "Site:Location", "SITE:LOCATION"
    )
    t = t.replace("SummerDesignDay", "summerdesignday").replace("WetBulb", "WETBULB")
    p = read_ddy(t)
    assert p.days[0].fields["day_type"].value == "SummerDesignDay"
    assert p.days[0].fields["day_type"].text == "summerdesignday"
    assert p.days[0].fields["humidity_condition_type"].value == "WetBulb"
    assert p.location is not None


def test_tabs():
    t = PLAIN.replace("  ", "\t").replace(",\n", "\t,\t\n")
    assert vals(read_ddy(t)) == PLAIN_VALS


def test_comments_between_fields():
    lines = PLAIN.split("\n")
    t = "\n".join(
        ln.replace(",", ", ! a, b; c") if ln.startswith("  ") and ln.endswith(",") else ln
        for ln in lines
    )
    t = "! top, comment;\n" + t
    p = read_ddy(t)
    assert vals(p) == PLAIN_VALS
    assert p.days[0].line == read_ddy(PLAIN).days[0].line + 1


def test_inline_field_comments_ignore_delimiters():
    t = "SizingPeriod:DesignDay, ! x;\n" + ",\n".join(BASE[:1] + BASE[1:]) + ";"
    assert vals(read_ddy(t)) == PLAIN_VALS


def test_several_objects_and_fields_on_one_line():
    one = LOC.replace("\n", " ") + " " + day().replace("\n", " ")
    p = read_ddy(one)
    assert vals(p) == PLAIN_VALS
    assert p.location.line == 1 and p.days[0].line == 1
    two = day().replace("\n", " ") + day({0: "Day B"}).replace("\n", " ")
    p2 = read_ddy(two)
    assert [d.name for d in p2.days] == ["Day A", "Day B"]
    assert [d.line for d in p2.days] == [1, 1]


def test_field_alone_on_line_line_numbers():
    t = "\n\nSizingPeriod:DesignDay,\n" + ",\n\n".join(BASE) + ";\n"
    p = read_ddy(t)
    assert p.days[0].line == 3
    assert p.days[0].fields["name"].line == 4
    assert p.days[0].fields["month"].line == 6
    assert p.days[0].fields["wind_speed"].line == 4 + 2 * 15


@pytest.mark.parametrize(
    ("txt", "num"),
    [(".4", 0.4), ("-1.5", -1.5), ("+7", 7.0), ("1.", 1.0), ("2e1", 20.0), ("1.5E+02", 150.0)],
)
def test_number_formats(txt, num):
    p = read_ddy(LOC.replace("-75.25", txt) + day())
    assert p.location.longitude == num


def test_integer_written_with_decimal():
    f = read_ddy(LOC + day({1: "7.0"})).days[0].fields["month"]
    assert f.value == 7 and isinstance(f.value, int) and f.text == "7.0"


def test_omitted_trailing_and_blank_defaults():
    p = read_ddy(LOC + day({17: ""}, n=17))
    f = p.days[0].fields
    assert f["rain"].is_default and f["rain"].value == "No" and f["rain"].text is None
    assert f["rain"].line is None
    assert f["solar_model"].value == "ASHRAEClearSky" and f["solar_model"].is_default
    b = read_ddy(LOC + day({6: ""})).days[0].fields["dry_bulb_range_modifier_type"]
    assert b.is_default and b.value == "DefaultMultipliers" and b.line is not None


def test_site_location_values_and_optional_tail():
    p = read_ddy(PLAIN)
    assert p.location.name == "Somewhere"
    assert (p.location.latitude, p.location.longitude) == (45.5, -75.25)
    assert (p.location.time_zone, p.location.elevation) == (-5.0, 120.0)
    assert p.location.fields["keep_site_location"].value == "No"


# ---------------------------------------------------------------- errors


def test_error_type():
    e = err("")
    assert isinstance(e, MeteoManError) and str(e) == f"line {e.line}: {e.message}"


def test_unterminated_at_eof():
    e = err(LOC + "\n\n" + day().rstrip().rstrip(";"))
    assert e.line == 9 and "';'" in e.message


def test_unterminated_next_object_starts():
    t = LOC + "SizingPeriod:DesignDay,\n  Day A,\n  7,\n  SizingPeriod:DesignDay,\n  B;\n"
    e = err(t)
    assert e.line == 7 and "';'" in e.message


def test_stray_text_after_last_semicolon():
    e = err(PLAIN + "\n\nSite:Location, X")
    assert "';'" in e.message and e.line == 38


@pytest.mark.parametrize("bad", ["hot", "1e", "--2", "nan", "inf", "0x10", "1_0", "4 5", "m/s"])
def test_non_numeric(bad):
    e = err(LOC + day({15: bad}))
    assert e.line == 7 + 1 + 15  # day starts line 7; field i is on line start+1+i
    assert "Wind Speed" in e.message and "not a number" in e.message and "m/s" in e.message


def test_non_numeric_in_site():
    e = err(LOC.replace("45.5", "north"))
    assert e.line == 3 and "Latitude" in e.message


@pytest.mark.parametrize(
    ("idx", "idd"),
    [
        (3, "Day Type"),
        (8, "Humidity Condition Type"),
        (20, "Solar Model Indicator"),
        (17, "Rain Indicator"),
    ],
)
def test_unknown_choice(idx, idd):
    e = err(LOC + day({idx: "Bogus"}))
    assert e.line == 7 + 1 + idx and idd in e.message
    assert "Bogus" in e.message


def test_choice_message_lists_choices():
    assert "SummerDesignDay" in err(LOC + day({3: "Nope"})).message


def test_out_of_range_exact_text():
    e = err(LOC + day({4: "95"}))
    assert e.line == 12
    assert e.message == "Maximum Dry-Bulb Temperature 95 is above the EnergyPlus maximum of 70 C"
    e = err(LOC + day({5: "-1"}))
    assert (
        e.message
        == "Daily Dry-Bulb Temperature Range -1 is below the EnergyPlus minimum of 0 deltaC"
    )


def test_elevation_exclusive_max():
    e = err(LOC.replace("120", "8900"))
    assert e.line == 6
    assert "Elevation 8900 is not below the EnergyPlus maximum of 8900 m" == e.message
    assert read_ddy(LOC.replace("120", "8899.9") + day()).location.elevation == 8899.9
    assert err(LOC.replace("120", "-300.1")).line == 6
    assert read_ddy(LOC.replace("120", "-300") + day()).location.elevation == -300.0


def test_inclusive_boundaries():
    read_ddy(LOC + day({4: "70"}))
    read_ddy(LOC + day({1: "12", 2: "31"}))
    assert err(LOC + day({1: "13"})).line == 9


@pytest.mark.parametrize(
    ("idx", "v", "name"), [(1, "7.5", "Month"), (26, "2.5", "Maximum Number Warmup Days")]
)
def test_integer_with_fraction(idx, v, name):
    e = err(LOC + day({idx: v}))
    assert e.line == 7 + 1 + idx and name in e.message


@pytest.mark.parametrize(("m", "d"), [(6, 31), (2, 30), (2, 29), (4, 31), (9, 31), (11, 31)])
def test_bad_day_of_month(m, d):
    e = err(LOC + day({1: str(m), 2: str(d)}))
    assert e.line == 7 + 1 + 2 and "Day of Month" in e.message


@pytest.mark.parametrize(("m", "d"), [(1, 31), (2, 28), (12, 31), (6, 30)])
def test_good_day_of_month(m, d):
    read_ddy(LOC + day({1: str(m), 2: str(d)}))


@pytest.mark.parametrize(
    ("idx", "name"),
    [
        (0, "Name"),
        (1, "Month"),
        (2, "Day of Month"),
        (3, "Day Type"),
        (15, "Wind Speed"),
        (16, "Wind Direction"),
    ],
)
def test_missing_required_blank(idx, name):
    e = err(LOC + day({idx: ""}))
    assert e.line == 7 and name in e.message


@pytest.mark.parametrize(
    ("n", "name"), [(1, "Month"), (3, "Day Type"), (15, "Wind Speed"), (16, "Wind Direction")]
)
def test_missing_required_truncated(n, name):
    e = err(LOC + day(n=n))
    assert e.line == 7 and name in e.message


def test_missing_site_name():
    e = err("\nSite:Location, , 1, 2, 3, 4;\n" + day())
    assert e.line == 2 and "Name" in e.message


def test_too_many_fields_day():
    t = LOC + day().rstrip().rstrip(";") + ",\n  extra;\n"
    e = err(t)
    assert e.line == 7 + 1 + 28
    assert "Begin Environment Reset Mode" in e.message


def test_too_many_fields_site():
    e = err("Site:Location,\n A,\n 1,\n 2,\n 3,\n 4,\n No,\n 9;\n" + day())
    assert e.line == 8 and "Keep Site Location Information" in e.message


def test_two_locations():
    e = err(LOC + LOC + day())
    assert e.line == 7 and "line 1" in e.message


@pytest.mark.parametrize(
    "text",
    ["", "! only a comment\n", LOC, "Version,\n 26.2;\n", "\n\n" + LOC + "Version, 1;"],
)
def test_no_design_day(text):
    e = err(text)
    assert e.line == 1 and "SizingPeriod:DesignDay" in e.message


def test_error_line_with_crlf_cr_and_bom():
    base = "! c\n" + LOC + "\n! d\n" + day({4: "95"})
    expected = err(base).line
    assert expected == 15
    for eol in ("\r\n", "\r"):
        assert err(base.replace("\n", eol)).line == expected
        assert err(base.replace("\n", eol).encode()).line == expected
    assert err(b"\xef\xbb\xbf" + base.encode()).line == expected


# ---------------------------------------------------------------- notes


def test_ignored_objects_and_missing_location():
    t = "Version,\n 26.2;\nBuilding, B;\nbuilding, C;\n" + day()
    p = read_ddy(t)
    assert p.location is None
    assert [(a, b) for a, b in p.ignored] == [("Version", 1), ("Building", 3), ("building", 4)]
    assert len(p.notes) == 1
    assert p.notes[0].startswith("Ignored 3 other object(s): ")
    assert "Version (1)" in p.notes[0] and "Building (2)" in p.notes[0]


def test_duplicate_names_kept_with_note():
    p = read_ddy(day({0: "Same"}) + day({0: "same"}))
    assert len(p.days) == 2
    assert len(p.notes) == 1 and "Duplicate design day names" in p.notes[0]
    assert "lines 1, 30" in p.notes[0]
