"""DDY reader: tokenizer, field validation, §12.3 error classes, notes (T35, V4, AC12)."""

from __future__ import annotations

from pathlib import Path

import pytest

from meteoman.core.errors import MeteoManError
from meteoman.ddy import DESIGN_DAY_FIELDS, DdyParseError, FieldValue, ddy_text, read_ddy

from .canned import ALL_DAYS, GOLDEN_FILE

FIXTURES = Path(__file__).parents[2] / "fixtures" / "ddy"
GOLDEN = FIXTURES / "golden_four_days.ddy"
SYNTHETIC = FIXTURES / "ashrae_style_synthetic.ddy"

# Hand-written expected tables: (key, text, value, is_default, line) for every field of the day,
# keyed by the day's index in the file. Checked against the fixture lines by eye.
SYNTHETIC_EXPECTED = {
    0: (  # line 24: Port Ann Synthetic Ap Ann Htg 99.6% Condns DB
        (
            "name",
            "Port Ann Synthetic Ap Ann Htg 99.6% Condns DB",
            "Port Ann Synthetic Ap Ann Htg 99.6% Condns DB",
            False,
            25,
        ),
        ("month", "1", 1, False, 26),
        ("day_of_month", "21", 21, False, 27),
        ("day_type", "WinterDesignDay", "WinterDesignDay", False, 28),
        ("max_dry_bulb", "-17.1", -17.1, False, 29),
        ("dry_bulb_range", "0.0", 0.0, False, 30),
        ("dry_bulb_range_modifier_type", "DefaultMultipliers", "DefaultMultipliers", False, 31),
        ("dry_bulb_range_modifier_schedule", None, None, False, 32),
        ("humidity_condition_type", "WetBulb", "WetBulb", False, 33),
        ("wet_bulb_or_dew_point", "-17.1", -17.1, False, 34),
        ("humidity_condition_schedule", None, None, False, 35),
        ("humidity_ratio", None, None, False, 36),
        ("enthalpy", None, None, False, 37),
        ("wet_bulb_range", None, None, False, 38),
        ("pressure", "99250.", 99250.0, False, 39),
        ("wind_speed", "4.6", 4.6, False, 40),
        ("wind_direction", "250", 250.0, False, 41),
        ("rain", "No", "No", False, 42),
        ("snow", "No", "No", False, 43),
        ("daylight_saving", "No", "No", False, 44),
        ("solar_model", "ASHRAEClearSky", "ASHRAEClearSky", False, 45),
        ("beam_solar_schedule", None, None, False, 46),
        ("diffuse_solar_schedule", None, None, False, 47),
        ("taub", None, 0.0, True, 48),
        ("taud", None, 0.0, True, 49),
        ("sky_clearness", "0.00", 0.0, False, 50),
        ("max_warmup_days", None, None, False, None),
        ("begin_environment_reset_mode", None, "FullResetAtBeginEnvironment", True, None),
    ),
    2: (  # line 56: Port Ann Synthetic Ap Ann Hum_n 99.6% Condns DP=>MCDB
        (
            "name",
            "Port Ann Synthetic Ap Ann Hum_n 99.6% Condns DP=>MCDB",
            "Port Ann Synthetic Ap Ann Hum_n 99.6% Condns DP=>MCDB",
            False,
            57,
        ),
        ("month", "1", 1, False, 58),
        ("day_of_month", "21", 21, False, 59),
        ("day_type", "WinterDesignDay", "WinterDesignDay", False, 60),
        ("max_dry_bulb", "-9.8", -9.8, False, 61),
        ("dry_bulb_range", "0.0", 0.0, False, 62),
        ("dry_bulb_range_modifier_type", "DefaultMultipliers", "DefaultMultipliers", False, 63),
        ("dry_bulb_range_modifier_schedule", None, None, False, 64),
        ("humidity_condition_type", "dewpoint", "DewPoint", False, 65),
        ("wet_bulb_or_dew_point", "-21.4", -21.4, False, 66),
        ("humidity_condition_schedule", None, None, False, 67),
        ("humidity_ratio", None, None, False, 68),
        ("enthalpy", None, None, False, 69),
        ("wet_bulb_range", None, None, False, 70),
        ("pressure", "99250.", 99250.0, False, 71),
        ("wind_speed", "3.0", 3.0, False, 72),
        ("wind_direction", "250", 250.0, False, 73),
        ("rain", "No", "No", False, 74),
        ("snow", "No", "No", False, 75),
        ("daylight_saving", "No", "No", False, 76),
        ("solar_model", "ASHRAEClearSky", "ASHRAEClearSky", False, 77),
        ("beam_solar_schedule", None, None, False, 78),
        ("diffuse_solar_schedule", None, None, False, 79),
        ("taub", None, 0.0, True, 80),
        ("taud", None, 0.0, True, 81),
        ("sky_clearness", "0.00", 0.0, False, 82),
        ("max_warmup_days", None, None, False, None),
        ("begin_environment_reset_mode", None, "FullResetAtBeginEnvironment", True, None),
    ),
    8: (  # line 154: Port Ann Synthetic Ap Ann Clg .4% Condns Enth=>MDB
        (
            "name",
            "Port Ann Synthetic Ap Ann Clg .4% Condns Enth=>MDB",
            "Port Ann Synthetic Ap Ann Clg .4% Condns Enth=>MDB",
            False,
            155,
        ),
        ("month", "7", 7, False, 156),
        ("day_of_month", "21", 21, False, 156),
        ("day_type", "SummerDesignDay", "SummerDesignDay", False, 156),
        ("max_dry_bulb", "30.2", 30.2, False, 156),
        ("dry_bulb_range", "8.5", 8.5, False, 156),
        ("dry_bulb_range_modifier_type", "DefaultMultipliers", "DefaultMultipliers", False, 156),
        ("dry_bulb_range_modifier_schedule", None, None, False, 156),
        ("humidity_condition_type", "Enthalpy", "Enthalpy", False, 156),
        ("wet_bulb_or_dew_point", None, None, False, 156),
        ("humidity_condition_schedule", None, None, False, 156),
        ("humidity_ratio", None, None, False, 156),
        ("enthalpy", "71500.", 71500.0, False, 157),
        ("wet_bulb_range", None, None, False, 157),
        ("pressure", "99250.", 99250.0, False, 157),
        ("wind_speed", "4.9", 4.9, False, 157),
        ("wind_direction", "230", 230.0, False, 157),
        ("rain", "No", "No", False, 157),
        ("snow", "No", "No", False, 157),
        ("daylight_saving", "No", "No", False, 157),
        ("solar_model", "ASHRAETau", "ASHRAETau", False, 157),
        ("beam_solar_schedule", None, None, False, 157),
        ("diffuse_solar_schedule", None, None, False, 157),
        ("taub", "0.355", 0.355, False, 157),
        ("taud", "2.213", 2.213, False, 157),
        ("sky_clearness", None, 0.0, True, None),
        ("max_warmup_days", None, None, False, None),
        ("begin_environment_reset_mode", None, "FullResetAtBeginEnvironment", True, None),
    ),
    11: (  # line 177: Port Ann Synthetic Ap Jul 2% Condns DB=>MCWB
        (
            "name",
            "Port Ann Synthetic Ap Jul 2% Condns DB=>MCWB",
            "Port Ann Synthetic Ap Jul 2% Condns DB=>MCWB",
            False,
            178,
        ),
        ("month", "7", 7, False, 179),
        ("day_of_month", "21", 21, False, 179),
        ("day_type", "SummerDesignDay", "SummerDesignDay", False, 179),
        ("max_dry_bulb", "28.4", 28.4, False, 179),
        ("dry_bulb_range", "8.0", 8.0, False, 179),
        ("dry_bulb_range_modifier_type", "MultiplierSchedule", "MultiplierSchedule", False, 179),
        (
            "dry_bulb_range_modifier_schedule",
            "Synthetic Hourly Fractions",
            "Synthetic Hourly Fractions",
            False,
            179,
        ),
        ("humidity_condition_type", "WetBulb", "WetBulb", False, 180),
        ("wet_bulb_or_dew_point", "21.0", 21.0, False, 180),
        ("humidity_condition_schedule", None, None, False, 180),
        ("humidity_ratio", None, None, False, 180),
        ("enthalpy", None, None, False, 180),
        ("wet_bulb_range", None, None, False, 180),
        ("pressure", "99250.", 99250.0, False, 180),
        ("wind_speed", "4.1", 4.1, False, 180),
        ("wind_direction", "230", 230.0, False, 180),
        ("rain", "No", "No", False, 180),
        ("snow", "No", "No", False, 180),
        ("daylight_saving", "No", "No", False, 180),
        ("solar_model", "ASHRAETau", "ASHRAETau", False, 180),
        ("beam_solar_schedule", None, None, False, 180),
        ("diffuse_solar_schedule", None, None, False, 180),
        ("taub", "0.355", 0.355, False, 180),
        ("taud", "2.213", 2.213, False, 180),
        ("sky_clearness", None, 0.0, True, None),
        ("max_warmup_days", None, None, False, None),
        ("begin_environment_reset_mode", None, "FullResetAtBeginEnvironment", True, None),
    ),
    12: (  # line 182: Port Ann Synthetic Ap Jul .4% Condns WB=>MCDB
        (
            "name",
            "Port Ann Synthetic Ap Jul .4% Condns WB=>MCDB",
            "Port Ann Synthetic Ap Jul .4% Condns WB=>MCDB",
            False,
            183,
        ),
        ("month", "7", 7, False, 184),
        ("day_of_month", "21", 21, False, 184),
        ("day_type", "SummerDesignDay", "SummerDesignDay", False, 184),
        ("max_dry_bulb", "29.9", 29.9, False, 184),
        ("dry_bulb_range", "8.2", 8.2, False, 184),
        ("dry_bulb_range_modifier_type", "DefaultMultipliers", "DefaultMultipliers", False, 184),
        ("dry_bulb_range_modifier_schedule", None, None, False, 184),
        ("humidity_condition_type", "HumidityRatio", "HumidityRatio", False, 184),
        ("wet_bulb_or_dew_point", None, None, False, 184),
        ("humidity_condition_schedule", None, None, False, 184),
        ("humidity_ratio", "0.0161", 0.0161, False, 185),
        ("enthalpy", None, None, False, 185),
        ("wet_bulb_range", None, None, False, 185),
        ("pressure", "99250.", 99250.0, False, 185),
        ("wind_speed", "4.9", 4.9, False, 185),
        ("wind_direction", "230", 230.0, False, 185),
        ("rain", "No", "No", False, 185),
        ("snow", "No", "No", False, 185),
        ("daylight_saving", "No", "No", False, 185),
        ("solar_model", "ASHRAETau", "ASHRAETau", False, 185),
        ("beam_solar_schedule", None, None, False, 185),
        ("diffuse_solar_schedule", None, None, False, 185),
        ("taub", "0.355", 0.355, False, 185),
        ("taud", "2.213", 2.213, False, 185),
        ("sky_clearness", None, 0.0, True, None),
        ("max_warmup_days", None, None, False, None),
        ("begin_environment_reset_mode", None, "FullResetAtBeginEnvironment", True, None),
    ),
    13: (  # line 187: Port Ann Synthetic Ap Aug .4% Condns DB=>MCWB (ZhangHuang)
        (
            "name",
            "Port Ann Synthetic Ap Aug .4% Condns DB=>MCWB (ZhangHuang)",
            "Port Ann Synthetic Ap Aug .4% Condns DB=>MCWB (ZhangHuang)",
            False,
            188,
        ),
        ("month", "8", 8, False, 189),
        ("day_of_month", "21", 21, False, 189),
        ("day_type", "SummerDesignDay", "SummerDesignDay", False, 189),
        ("max_dry_bulb", "30.5", 30.5, False, 189),
        ("dry_bulb_range", "9.0", 9.0, False, 189),
        ("dry_bulb_range_modifier_type", "DefaultMultipliers", "DefaultMultipliers", False, 189),
        ("dry_bulb_range_modifier_schedule", None, None, False, 189),
        ("humidity_condition_type", "WetBulb", "WetBulb", False, 189),
        ("wet_bulb_or_dew_point", "22.0", 22.0, False, 189),
        ("humidity_condition_schedule", None, None, False, 189),
        ("humidity_ratio", None, None, False, 189),
        ("enthalpy", None, None, False, 189),
        ("wet_bulb_range", None, None, False, 189),
        ("pressure", "99250.", 99250.0, False, 190),
        ("wind_speed", "4.4", 4.4, False, 190),
        ("wind_direction", "220", 220.0, False, 190),
        ("rain", "No", "No", False, 190),
        ("snow", "No", "No", False, 190),
        ("daylight_saving", "No", "No", False, 190),
        ("solar_model", "ZhangHuang", "ZhangHuang", False, 190),
        ("beam_solar_schedule", None, None, False, 190),
        ("diffuse_solar_schedule", None, None, False, 190),
        ("taub", None, 0.0, True, 190),
        ("taud", None, 0.0, True, 190),
        ("sky_clearness", "0.85", 0.85, False, 190),
        ("max_warmup_days", None, None, False, None),
        ("begin_environment_reset_mode", None, "FullResetAtBeginEnvironment", True, None),
    ),
}
GOLDEN_EXPECTED = {
    0: (  # line 11: MeteoMan Jul Cooling DB 0.4% MCWB
        (
            "name",
            "MeteoMan Jul Cooling DB 0.4% MCWB",
            "MeteoMan Jul Cooling DB 0.4% MCWB",
            False,
            12,
        ),
        ("month", "7", 7, False, 13),
        ("day_of_month", "21", 21, False, 14),
        ("day_type", "SummerDesignDay", "SummerDesignDay", False, 15),
        ("max_dry_bulb", "33.3", 33.3, False, 16),
        ("dry_bulb_range", "10.2", 10.2, False, 17),
        ("dry_bulb_range_modifier_type", "DefaultMultipliers", "DefaultMultipliers", False, 18),
        ("dry_bulb_range_modifier_schedule", None, None, False, 19),
        ("humidity_condition_type", "WetBulb", "WetBulb", False, 20),
        ("wet_bulb_or_dew_point", "23.8", 23.8, False, 21),
        ("humidity_condition_schedule", None, None, False, 22),
        ("humidity_ratio", None, None, False, 23),
        ("enthalpy", None, None, False, 24),
        ("wet_bulb_range", None, None, False, 25),
        ("pressure", "98900.0", 98900.0, False, 26),
        ("wind_speed", "4.6", 4.6, False, 27),
        ("wind_direction", "230.0", 230.0, False, 28),
        ("rain", "No", "No", False, 29),
        ("snow", "No", "No", False, 30),
        ("daylight_saving", "No", "No", False, 31),
        ("solar_model", "ASHRAEClearSky", "ASHRAEClearSky", False, 32),
        ("beam_solar_schedule", None, None, False, 33),
        ("diffuse_solar_schedule", None, None, False, 34),
        ("taub", None, 0.0, True, 35),
        ("taud", None, 0.0, True, 36),
        ("sky_clearness", "1.0", 1.0, False, 37),
        ("max_warmup_days", None, None, False, 38),
        ("begin_environment_reset_mode", None, "FullResetAtBeginEnvironment", True, 39),
    ),
    1: (  # line 41: MeteoMan Jul Cooling Enthalpy 0.4% MCDB
        (
            "name",
            "MeteoMan Jul Cooling Enthalpy 0.4% MCDB",
            "MeteoMan Jul Cooling Enthalpy 0.4% MCDB",
            False,
            42,
        ),
        ("month", "7", 7, False, 43),
        ("day_of_month", "21", 21, False, 44),
        ("day_type", "SummerDesignDay", "SummerDesignDay", False, 45),
        ("max_dry_bulb", "30.5", 30.5, False, 46),
        ("dry_bulb_range", "9.1", 9.1, False, 47),
        ("dry_bulb_range_modifier_type", "DefaultMultipliers", "DefaultMultipliers", False, 48),
        ("dry_bulb_range_modifier_schedule", None, None, False, 49),
        ("humidity_condition_type", "Enthalpy", "Enthalpy", False, 50),
        ("wet_bulb_or_dew_point", None, None, False, 51),
        ("humidity_condition_schedule", None, None, False, 52),
        ("humidity_ratio", None, None, False, 53),
        ("enthalpy", "78500.0", 78500.0, False, 54),
        ("wet_bulb_range", None, None, False, 55),
        ("pressure", "98900.0", 98900.0, False, 56),
        ("wind_speed", "3.9", 3.9, False, 57),
        ("wind_direction", "210.0", 210.0, False, 58),
        ("rain", "No", "No", False, 59),
        ("snow", "No", "No", False, 60),
        ("daylight_saving", "No", "No", False, 61),
        ("solar_model", "ASHRAEClearSky", "ASHRAEClearSky", False, 62),
        ("beam_solar_schedule", None, None, False, 63),
        ("diffuse_solar_schedule", None, None, False, 64),
        ("taub", None, 0.0, True, 65),
        ("taud", None, 0.0, True, 66),
        ("sky_clearness", "1.0", 1.0, False, 67),
        ("max_warmup_days", None, None, False, 68),
        ("begin_environment_reset_mode", None, "FullResetAtBeginEnvironment", True, 69),
    ),
}


def flat(day) -> list[tuple]:
    return [(k, v.text, v.value, v.is_default, v.line) for k, v in day.fields.items()]


def values(parsed) -> list[list[tuple]]:
    """Everything except line numbers, for 'parses to the same values' comparisons."""
    return [[(k, t, v, d) for k, t, v, d, _ in flat(day)] for day in parsed.days]


def read_file(path: Path):
    return read_ddy(path.read_bytes())


# ---- file-order and hand-written tables -----------------------------------------------------


def test_golden_returns_four_days_in_file_order():
    parsed = read_file(GOLDEN)
    assert [d.index for d in parsed.days] == [0, 1, 2, 3]
    assert [d.name for d in parsed.days] == [d.name for d in ALL_DAYS]
    assert [d.line for d in parsed.days] == [11, 41, 71, 103]
    assert parsed.location is not None
    assert (parsed.location.name, parsed.location.latitude, parsed.location.longitude) == (
        "Chicago Ohare Intl Ap",
        41.98,
        -87.92,
    )
    assert (parsed.location.time_zone, parsed.location.elevation) == (-6.0, 201.8)
    assert parsed.location.line == 4
    assert parsed.ignored == () and parsed.notes == ()


def test_golden_field_lines_are_one_per_line_after_the_object_line():
    for day in read_file(GOLDEN).days:
        lines = [v.line for v in day.fields.values()]
        assert lines == [day.line + 1 + i for i in range(28)]


@pytest.mark.parametrize("index", [0, 1])
def test_golden_hand_written_tables(index):
    assert flat(read_file(GOLDEN).days[index]) == list(GOLDEN_EXPECTED[index])


def test_synthetic_returns_every_day_in_file_order():
    parsed = read_file(SYNTHETIC)
    assert len(parsed.days) == 14
    assert [d.index for d in parsed.days] == list(range(14))
    assert [d.line for d in parsed.days] == [
        24, 52, 56, 84, 92, 119, 123, 127, 154, 167, 172, 177, 182, 187,
    ]  # fmt: skip
    names = [d.name for d in parsed.days]
    assert names[0].endswith("Ann Htg 99.6% Condns DB")
    assert names[-1].endswith("Aug .4% Condns DB=>MCWB (ZhangHuang)")
    assert parsed.location is not None
    assert parsed.location.name == "Port Ann Synthetic Ap_NY_USA Design_Conditions"
    assert parsed.location.line == 10


@pytest.mark.parametrize("index", sorted(SYNTHETIC_EXPECTED))
def test_synthetic_hand_written_tables(index):
    day = read_file(SYNTHETIC).days[index]
    expected = SYNTHETIC_EXPECTED[index]
    assert flat(day) == list(expected)


def test_synthetic_covers_four_humidity_types_and_two_unsupported_days():
    days = read_file(SYNTHETIC).days
    types = {d.fields["humidity_condition_type"].value for d in days}
    assert {"WetBulb", "DewPoint", "Enthalpy", "HumidityRatio"} <= types
    unsupported = [
        d
        for d in days
        if d.fields["dry_bulb_range_modifier_type"].value == "MultiplierSchedule"
        or d.fields["solar_model"].value == "ZhangHuang"
    ]
    assert len(unsupported) == 2
    assert {d.fields["solar_model"].value for d in days} >= {"ASHRAETau", "ASHRAEClearSky"}


def test_synthetic_ignored_objects_and_one_note_with_counts():
    parsed = read_file(SYNTHETIC)
    assert parsed.ignored == (
        ("RunPeriodControl:DaylightSavingTime", 17),
        ("Schedule:Day:Hourly", 159),
    )
    assert parsed.notes == (
        "Ignored 2 other object(s): RunPeriodControl:DaylightSavingTime (1), "
        "Schedule:Day:Hourly (1).",
    )


def test_writer_output_round_trips():
    parsed = read_ddy(ddy_text(GOLDEN_FILE))
    assert [d.name for d in parsed.days] == [d.name for d in GOLDEN_FILE.design_days]
    for src, day in zip(GOLDEN_FILE.design_days, parsed.days, strict=True):
        f = day.fields
        assert f["month"].value == src.month
        assert f["max_dry_bulb"].value == pytest.approx(src.max_db_c)
        assert f["dry_bulb_range"].value == pytest.approx(src.daily_range_k)
        assert f["pressure"].value == pytest.approx(src.pressure_pa)
        assert f["wind_speed"].value == pytest.approx(src.wind_speed_ms)
        assert f["wind_direction"].value == pytest.approx(src.wind_dir_deg)
        humidity = [f["wet_bulb_or_dew_point"], f["humidity_ratio"], f["enthalpy"]]
        assert sum(h.value is not None for h in humidity) == 1  # the writer fills one of them
    site = GOLDEN_FILE.site
    assert parsed.location is not None
    assert parsed.location.latitude == pytest.approx(site.lat)
    assert parsed.location.elevation == pytest.approx(site.elevation_m)


def test_every_design_day_has_all_28_keys_in_idd_order():
    for day in read_file(SYNTHETIC).days:
        assert list(day.fields) == [s.key for s in DESIGN_DAY_FIELDS]


# ---- formatting variations parse to the same values ----------------------------------------

PLAIN = (
    "! comment\n"
    "Site:Location,\n"
    "  Test Site,\n"
    "  41.5,\n"
    "  -87.5,\n"
    "  -6.0,\n"
    "  200.0;\n"
    "SizingPeriod:DesignDay,\n"
    "  Day One,\n"
    "  7,\n"
    "  21,\n"
    "  SummerDesignDay,\n"
    "  33.3,\n"
    "  10.2,\n"
    "  DefaultMultipliers,\n"
    "  ,\n"
    "  WetBulb,\n"
    "  23.8,\n"
    "  ,\n"
    "  ,\n"
    "  ,\n"
    "  ,\n"
    "  98900.0,\n"
    "  4.6,\n"
    "  230,\n"
    "  No,\n"
    "  No,\n"
    "  No,\n"
    "  ASHRAEClearSky,\n"
    "  ,\n"
    "  ,\n"
    "  ,\n"
    "  ,\n"
    "  1.0;\n"
)


def plain_values():
    return values(read_ddy(PLAIN))


def test_plain_reference_text():
    parsed = read_ddy(PLAIN)
    assert len(parsed.days) == 1 and parsed.notes == ()
    assert parsed.days[0].fields["max_dry_bulb"].value == 33.3


@pytest.mark.parametrize("eol", ["\r\n", "\r", "\n"])
def test_line_endings_give_same_values_and_lines(eol):
    text = PLAIN.replace("\n", eol)
    assert flat(read_ddy(text).days[0]) == flat(read_ddy(PLAIN).days[0])
    assert read_ddy(text.encode()).location == read_ddy(PLAIN).location


def test_mixed_line_endings():
    lines = PLAIN.splitlines()
    text = "\r\n".join(lines[:10]) + "\r" + "\n".join(lines[10:20]) + "\r" + "\r\n".join(lines[20:])
    assert flat(read_ddy(text).days[0]) == flat(read_ddy(PLAIN).days[0])


def test_utf8_bom_bytes_and_str():
    assert read_ddy(b"\xef\xbb\xbf" + PLAIN.encode()) == read_ddy(PLAIN)
    assert read_ddy("\ufeff" + PLAIN) == read_ddy(PLAIN)


def test_cp1252_name_reads_and_adds_a_note():
    text = PLAIN.replace("Day One", "D\u00e9j\u00e0 Vu \u2013 One")  # é à en dash (cp1252 0x96)
    parsed = read_ddy(text.encode("cp1252"))
    assert parsed.days[0].name == "D\u00e9j\u00e0 Vu \u2013 One"
    assert len(parsed.notes) == 1 and "cp1252" in parsed.notes[0]
    assert values(parsed)[0][1:] == plain_values()[0][1:]  # all but the name


def test_latin1_fallback_when_cp1252_has_undefined_bytes():
    parsed = read_ddy(PLAIN.replace("Day One", "Day \x81 One").encode("latin-1"))
    assert parsed.days[0].name == "Day \x81 One"
    assert "latin-1" in parsed.notes[0]


def test_valid_utf8_has_no_note():
    parsed = read_ddy(PLAIN.replace("Day One", "Jos\u00e9").encode("utf-8"))
    assert parsed.days[0].name == "Jos\u00e9" and parsed.notes == ()


def test_lowercase_keys():
    text = (
        PLAIN.replace("Site:Location", "site:location")
        .replace("SizingPeriod:DesignDay", "SIZINGPERIOD:DESIGNDAY")
        .replace("SummerDesignDay", "summerdesignday")
        .replace("DefaultMultipliers", "defaultmultipliers")
        .replace("WetBulb", "wetbulb")
        .replace("ASHRAEClearSky", "ashraeclearsky")
        .replace("No,", "no,")
    )
    parsed = read_ddy(text)
    assert values_no_text(parsed) == values_no_text(read_ddy(PLAIN))  # choices canonicalised
    assert parsed.days[0].fields["day_type"].text == "summerdesignday"  # text as written
    assert parsed.days[0].fields["day_type"].value == "SummerDesignDay"
    assert parsed.location is not None and parsed.location.name == "Test Site"


def values_no_text(parsed) -> list[list[tuple]]:
    return [[(k, v, d) for k, _, v, d, _ in flat(day)] for day in parsed.days]


def test_tabs_around_fields():
    text = PLAIN.replace("  ", "\t").replace(",\n", "\t,\t\n").replace(";\n", "\t;\n")
    assert values(read_ddy(text)) == plain_values()


def test_several_objects_and_fields_on_one_line():
    one_line = " ".join(PLAIN.splitlines()[1:]).replace("  ", " ")
    parsed = read_ddy(one_line)
    assert values(parsed) == plain_values()
    assert parsed.location is not None and parsed.location.line == 1
    assert parsed.days[0].line == 1
    present = [v.line for v in parsed.days[0].fields.values() if v.text is not None]
    assert set(present) == {1}


def test_two_objects_per_line_and_one_field_alone_on_a_line():
    blanks = "," * 11  # ten blank fields between Maximum Dry-Bulb and Wind Speed
    text = (
        "Site:Location, S, 1, 2, 3, 4; SizingPeriod:DesignDay, A, 1, 2,\n"
        "Monday,\n"
        "\n"
        f"-5{blanks}\n"
        "3.5, 90; SizingPeriod:DesignDay, B,\n"
        f"1, 3, Monday, -5{blanks}3.5, 90;\n"
    )
    parsed = read_ddy(text)
    assert [d.name for d in parsed.days] == ["A", "B"]
    assert parsed.days[0].fields["max_dry_bulb"].line == 4
    assert parsed.days[0].fields["wind_speed"].line == 5
    assert parsed.days[1].line == 5


def test_comments_between_fields_and_inside_text():
    text = PLAIN.replace(
        "  33.3,\n", "  ! a comment, with a comma; and semicolon\n  33.3, !- Max\n"
    )
    text = text.replace("  Day One,\n", "! full line\n  Day One, ! trailing\n! more\n")
    parsed = read_ddy(text)
    assert values(parsed) == plain_values()
    assert parsed.days[0].fields["max_dry_bulb"].line == 16


def test_comment_without_trailing_newline_at_eof():
    assert len(read_ddy(PLAIN + "! the end").days) == 1


@pytest.mark.parametrize(
    ("text", "number"),
    [(".4", 0.4), ("-1.5", -1.5), ("+7", 7.0), ("1.", 1.0), ("2e1", 20.0), ("1E1", 10.0)],
)
def test_number_forms(text, number):
    parsed = read_ddy(PLAIN.replace("  33.3,", f"  {text},"))
    assert parsed.days[0].fields["max_dry_bulb"].value == number
    assert parsed.days[0].fields["max_dry_bulb"].text == text


def test_exponent_form_with_sign():
    parsed = read_ddy(PLAIN.replace("  10.2,", "  1.5E+02,"))
    assert parsed.days[0].fields["dry_bulb_range"].value == 150.0


def test_integer_written_with_zero_fraction_is_accepted():
    parsed = read_ddy(PLAIN.replace("  7,\n", "  7.0,\n", 1))
    assert parsed.days[0].fields["month"].value == 7
    assert isinstance(parsed.days[0].fields["month"].value, int)


def test_trailing_fields_omitted_and_defaults_applied():
    short = "SizingPeriod:DesignDay, D, 7, 21, SummerDesignDay, 30, 8, , , , 20, , , , , , 3, 180;"
    day = read_ddy(short).days[0]
    f = day.fields
    assert (f["wind_speed"].value, f["wind_direction"].value) == (3.0, 180.0)
    assert f["dry_bulb_range_modifier_type"].value == "DefaultMultipliers"
    assert f["dry_bulb_range_modifier_type"].is_default
    assert f["dry_bulb_range_modifier_type"].text is None
    assert f["dry_bulb_range_modifier_type"].line == 1  # blank but present
    assert (
        f["humidity_condition_type"].value == "WetBulb" and f["humidity_condition_type"].is_default
    )
    assert f["solar_model"] == FieldValue(None, "ASHRAEClearSky", True, None)
    assert f["sky_clearness"].value == 0.0 and f["sky_clearness"].line is None
    assert f["max_warmup_days"].value is None and not f["max_warmup_days"].is_default
    assert read_ddy(short).location is None


def test_str_and_bytes_input_agree():
    assert read_ddy(PLAIN) == read_ddy(PLAIN.encode())


def test_site_location_defaults_and_keep_field():
    parsed = read_ddy("Site:Location, S;\n" + PLAIN[PLAIN.index("SizingPeriod") :])
    loc = parsed.location
    assert loc is not None
    assert (loc.latitude, loc.longitude, loc.time_zone, loc.elevation) == (0.0, 0.0, 0.0, 0.0)
    assert loc.fields["keep_site_location"].value == "No"


# ---- notes ---------------------------------------------------------------------------------


def test_duplicate_day_names_allowed_with_a_note():
    day = "SizingPeriod:DesignDay, {n}, 7, 21, SummerDesignDay, 30" + "," * 11 + " 3, 180;\n"
    parsed = read_ddy(day.format(n="Same") + day.format(n="same") + day.format(n="Other"))
    assert len(parsed.days) == 3
    assert parsed.notes == ("Duplicate design day names: 'Same' on lines 1, 2.",)


def test_ignored_objects_counted_by_type_case_insensitively():
    text = PLAIN + "Building, B;\nbuilding, C;\nZone, Z;\n"
    parsed = read_ddy(text)
    assert [t for t, _ in parsed.ignored] == ["Building", "building", "Zone"]
    assert [ln for _, ln in parsed.ignored] == [35, 36, 37]
    assert parsed.notes == ("Ignored 3 other object(s): Building (2), Zone (1).",)


def test_missing_site_location_is_allowed():
    parsed = read_ddy(PLAIN[PLAIN.index("SizingPeriod") :])
    assert parsed.location is None and len(parsed.days) == 1


# ---- §12.3 errors: exact line, message names the IDD field ---------------------------------

FIELD_NAMES = [s.idd_name for s in DESIGN_DAY_FIELDS]


def day_text(**over: str) -> str:
    """One design day, one field per line: line 1 is the object, field i is on line 2 + i."""
    base = {
        "name": "D",
        "month": "7",
        "day_of_month": "21",
        "day_type": "SummerDesignDay",
        "max_dry_bulb": "33.3",
        "dry_bulb_range": "10.2",
        "wind_speed": "4.6",
        "wind_direction": "230",
    }
    base.update(over)
    out = ["SizingPeriod:DesignDay,"]
    for s in DESIGN_DAY_FIELDS:
        out.append("  " + base.get(s.key, "") + ("," if s is not DESIGN_DAY_FIELDS[-1] else ";"))
    return "\n".join(out) + "\n"


def line_of(key: str) -> int:
    return 2 + [s.key for s in DESIGN_DAY_FIELDS].index(key)


def err(text: str) -> DdyParseError:
    with pytest.raises(DdyParseError) as info:
        read_ddy(text)
    return info.value


def test_day_text_helper_is_valid():
    assert len(read_ddy(day_text()).days) == 1


def test_error_type_and_str_format():
    e = err(day_text(max_dry_bulb="95"))
    assert isinstance(e, MeteoManError)
    assert str(e) == f"line {e.line}: {e.message}"


def test_unclosed_object_at_end_of_file():
    text = (
        "! c\n\nSite:Location, S, 1, 2, 3, 4;\n\nSizingPeriod:DesignDay,\n  D, 7, 21,\n  Monday, 3"
    )
    e = err(text)
    assert e.line == 5
    assert "SizingPeriod:DesignDay" in e.message and "';'" in e.message


def test_unclosed_object_followed_by_another_object():
    text = day_text()[:-2] + ",\n" + day_text()  # the first object's final ';' is a ','
    e = err(text)
    assert e.line == 1  # the first object's first line


def test_unclosed_site_location_names_its_first_line():
    e = err("\n\nSite:Location, S, 1, 2, 3, 4\n" + day_text())
    assert e.line == 3 and "Site:Location" in e.message


def test_stray_text_after_last_semicolon():
    e = err(day_text() + "\n\nSomething dangling")
    assert e.line == 4 + len(DESIGN_DAY_FIELDS) and "';'" in e.message


def test_non_numeric_value():
    e = err(day_text(max_dry_bulb="hot"))
    assert e.line == line_of("max_dry_bulb")
    assert "Maximum Dry-Bulb Temperature" in e.message and "'hot'" in e.message
    assert "not a number" in e.message


@pytest.mark.parametrize("bad", ["1e", "--2", "nan", "inf", "0x10", "1_0", "4 5", "m/s"])
def test_non_numeric_forms(bad):
    e = err(day_text(wind_speed=bad))
    assert e.line == line_of("wind_speed") and "Wind Speed" in e.message


def test_unknown_choice_key():
    e = err(day_text(day_type="Funday"))
    assert e.line == line_of("day_type")
    assert "Day Type" in e.message and "'Funday'" in e.message and "SummerDesignDay" in e.message


@pytest.mark.parametrize("key", ["humidity_condition_type", "solar_model", "rain"])
def test_unknown_choice_key_other_fields(key):
    e = err(day_text(**{key: "Bogus"}))
    assert e.line == line_of(key)
    assert next(s.idd_name for s in DESIGN_DAY_FIELDS if s.key == key) in e.message


def test_value_above_maximum_message():
    e = err(day_text(max_dry_bulb="95"))
    assert e.line == line_of("max_dry_bulb")
    assert e.message == "Maximum Dry-Bulb Temperature 95 is above the EnergyPlus maximum of 70 C"


def test_value_below_minimum_message():
    e = err(day_text(dry_bulb_range="-1"))
    assert e.line == line_of("dry_bulb_range")
    assert (
        e.message
        == "Daily Dry-Bulb Temperature Range -1 is below the EnergyPlus minimum of 0 deltaC"
    )


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("max_dry_bulb", "-90.5"),
        ("pressure", "30000"),
        ("pressure", "120001"),
        ("wind_speed", "-0.1"),
        ("wind_speed", "40.1"),
        ("wind_direction", "360.5"),
        ("taub", "1.3"),
        ("taud", "3.1"),
        ("sky_clearness", "1.3"),
        ("month", "13"),
        ("month", "0"),
        ("day_of_month", "32"),
    ],
)
def test_out_of_range_values(key, value):
    e = err(day_text(**{key: value}))
    assert e.line == line_of(key)
    assert next(s.idd_name for s in DESIGN_DAY_FIELDS if s.key == key) in e.message


@pytest.mark.parametrize("key", ["max_dry_bulb", "wind_speed", "pressure"])
def test_range_boundaries_are_inclusive(key):
    lo_hi = {
        "max_dry_bulb": ("-90", "70"),
        "wind_speed": ("0", "40"),
        "pressure": ("31000", "120000"),
    }
    for v in lo_hi[key]:
        assert read_ddy(day_text(**{key: v})).days[0].fields[key].text == v


def site_text(**over: str) -> str:
    base = {"name": "S", "lat": "1", "lon": "2", "tz": "3", "elev": "4"}
    base.update(over)
    return (
        "Site:Location,\n  {name},\n  {lat},\n  {lon},\n  {tz},\n  {elev};\n".format(**base)
        + day_text()
    )


@pytest.mark.parametrize(
    ("over", "line", "name"),
    [
        ({"lat": "91"}, 3, "Latitude"),
        ({"lon": "-181"}, 4, "Longitude"),
        ({"tz": "14.5"}, 5, "Time Zone"),
        ({"elev": "-301"}, 6, "Elevation"),
    ],
)
def test_site_location_ranges(over, line, name):
    e = err(site_text(**over))
    assert (e.line, name in e.message) == (line, True)


def test_elevation_maximum_is_exclusive_in_the_reader():
    assert read_ddy(site_text(elev="8899.9")).location.elevation == 8899.9
    e = err(site_text(elev="8900"))
    assert e.line == 6
    assert e.message == "Elevation 8900 is not below the EnergyPlus maximum of 8900 m"


def test_fraction_in_integer_field():
    e = err(day_text(month="7.5"))
    assert e.line == line_of("month")
    assert "Month" in e.message and "whole number" in e.message


def test_fraction_in_warmup_days_integer_field():
    e = err(day_text(max_warmup_days="2.5"))
    assert e.line == line_of("max_warmup_days") and "Maximum Number Warmup Days" in e.message


@pytest.mark.parametrize(
    ("month", "dom"),
    [("6", "31"), ("2", "30"), ("2", "29"), ("4", "31"), ("9", "31"), ("11", "31")],
)
def test_day_of_month_invalid_for_month(month, dom):
    e = err(day_text(month=month, day_of_month=dom))
    assert e.line == line_of("day_of_month")
    assert "Day of Month" in e.message and f"Month {month}" in e.message


@pytest.mark.parametrize(("month", "dom"), [("1", "31"), ("2", "28"), ("12", "31"), ("6", "30")])
def test_day_of_month_valid_for_month(month, dom):
    assert len(read_ddy(day_text(month=month, day_of_month=dom)).days) == 1


@pytest.mark.parametrize(
    "key", ["name", "month", "day_of_month", "day_type", "wind_speed", "wind_direction"]
)
def test_missing_required_field_reported_at_object_line(key):
    text = "\n\n" + day_text(**{key: ""})
    e = err(text)
    assert e.line == 3
    assert next(s.idd_name for s in DESIGN_DAY_FIELDS if s.key == key) in e.message


def test_required_field_omitted_by_ending_the_object_early():
    e = err("! x\nSizingPeriod:DesignDay, D, 7, 21, SummerDesignDay, 30;")
    assert e.line == 2 and "Wind Speed" in e.message


def test_site_location_name_required():
    e = err("\nSite:Location,,1,2,3,4;\n" + day_text())
    assert e.line == 2 and "Name" in e.message


def test_more_fields_than_the_idd_defines():
    text = day_text().rstrip(";\n") + ",\n  extra;\n"
    e = err(text)
    assert e.line == 1 + len(DESIGN_DAY_FIELDS) + 1
    assert "more fields" in e.message and "Begin Environment Reset Mode" in e.message


def test_more_fields_than_site_location_defines():
    e = err("Site:Location, S, 1, 2, 3, 4, No,\n  7;\n" + day_text())
    assert e.line == 2 and "more fields" in e.message


def test_more_than_one_site_location():
    text = "Site:Location, S, 1, 2, 3, 4;\n\nSite:Location, T, 1, 2, 3, 4;\n" + day_text()
    e = err(text)
    assert e.line == 3 and "Site:Location" in e.message and "line 1" in e.message


def test_no_design_day_is_reported_at_line_one():
    for text in ("", "\n\n! only comments\n", "Site:Location, S, 1, 2, 3, 4;\n", "Building, B;\n"):
        e = err(text)
        assert e.line == 1 and "SizingPeriod:DesignDay" in e.message


def test_error_rejects_the_whole_file_even_after_valid_days():
    text = day_text() + "\n" + day_text(max_dry_bulb="95")
    second_day_line = len(DESIGN_DAY_FIELDS) + 3  # first day, then one blank line
    assert err(text).line == second_day_line + line_of("max_dry_bulb") - 1


def test_error_line_with_crlf_and_cr_endings():
    for eol in ("\r\n", "\r"):
        e = err(day_text(max_dry_bulb="95").replace("\n", eol))
        assert e.line == line_of("max_dry_bulb")


def test_error_line_after_bom_and_comments():
    text = "\ufeff! one\n! two\n" + day_text(day_type="Nope")
    assert err(text).line == line_of("day_type") + 2


# ---- round 1: missing-terminator rules and non-finite numbers ----------------------------------


def test_day_named_like_an_object_type_parses():
    parsed = read_ddy(day_text(name="Training Site:Location"))
    assert parsed.days[0].name == "Training Site:Location"


def test_missing_semicolon_on_ignored_version_before_a_day():
    text = "Version,26.2\n" + day_text()
    e = err(text)
    assert (e.line, e.message) == (1, "Version has no closing ';'")


def test_missing_semicolon_on_ignored_version_between_two_days():
    first = day_text(name="A")
    n = first.count("\n")
    e = err(first + "Version,26.2\n" + day_text(name="B"))
    assert (e.line, e.message) == (n + 1, "Version has no closing ';'")


def test_missing_semicolon_on_site_location_before_version():
    text = "Site:Location,\n  S,\n  1,\n  2,\n  3,\n  4\nVersion,26.2;\n" + day_text()
    e = err(text)
    assert (e.line, e.message) == (1, "Site:Location has no closing ';'")


def test_missing_semicolon_on_day_before_the_next_day():
    first = day_text(name="A")
    assert first.rstrip().endswith(";")
    broken = first.rstrip()[:-1] + "\n"
    e = err(broken + day_text(name="B"))
    assert (e.line, e.message) == (1, "SizingPeriod:DesignDay has no closing ';'")


def test_semicolon_typed_as_comma_on_day_before_the_next_day():
    first = day_text(name="A")
    broken = first.rstrip()[:-1] + ",\n"
    e = err(broken + day_text(name="B"))
    assert (e.line, e.message) == (1, "SizingPeriod:DesignDay has no closing ';'")


def test_semicolon_typed_as_comma_before_site_location():
    first = day_text(name="A")
    broken = first.rstrip()[:-1] + ",\n"
    e = err(broken + "  site:location,\n  S, 1, 2, 3, 4;\n")
    assert (e.line, e.message) == (1, "SizingPeriod:DesignDay has no closing ';'")


def test_missing_semicolon_after_comment_still_detected():
    text = "Version,26.2 ! no semicolon\n" + day_text()
    assert err(text).line == 1


def test_extra_fields_error_kept_for_unknown_object_after_last_comma():
    text = day_text().rstrip()[:-1] + ",\n  Foo;\n"
    e = err(text)
    assert "more fields than the IDD defines" in e.message


@pytest.mark.parametrize("month", ["1e999", "-1e999"])
def test_nonfinite_integer_field_is_a_parse_error(month):
    e = err(day_text(month=month))
    assert (e.line, "Month" in e.message, "finite" in e.message) == (line_of("month"), True, True)


def test_nonfinite_real_field_is_a_parse_error():
    e = err(day_text(dry_bulb_range="1e999"))
    assert e.line == line_of("dry_bulb_range")
    assert "Daily Dry-Bulb Temperature Range" in e.message and "finite" in e.message


def test_nonfinite_real_field_in_site_location():
    e = err(site_text(lat="1e999"))
    assert (e.line, "Latitude" in e.message) == (3, True)


def test_float_rounded_integer_month_reads_as_seven():
    # Round 2: integer fields use the finite float (T6 precedent), no Decimal.
    assert read_ddy(day_text(month="7.0000000000000001")).days[0].fields["month"].value == 7


@pytest.mark.parametrize("month", ["1e-9999999999999999999", "0e9999999999999999999"])
def test_extreme_exponent_month_is_a_line_aware_parse_error(month):
    e = err(day_text(month=month))
    assert type(e) is DdyParseError
    assert e.line == line_of("month")
    assert "Month" in e.message and "minimum" in e.message


def test_huge_integer_month_is_a_line_aware_parse_error():
    e = err(day_text(month="9" * 400))
    assert type(e) is DdyParseError
    assert e.line == line_of("month") and "Month" in e.message


@pytest.mark.parametrize("month", ["7.0", "0.7e1", "7", "70e-1", "+7"])
def test_integral_month_spellings_are_accepted(month):
    assert read_ddy(day_text(month=month)).days[0].fields["month"].value == 7
