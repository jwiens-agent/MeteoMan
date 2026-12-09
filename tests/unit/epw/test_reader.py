"""EPW reader and validation tests (T6)."""

import ast
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from canned import canned_epw  # noqa: E402

from meteoman.core import variables as v  # noqa: E402
from meteoman.core.errors import MeteoManError  # noqa: E402
from meteoman.core.model import Flag, HourlyData, Site  # noqa: E402
from meteoman.epw import fields as f  # noqa: E402
from meteoman.epw import from_hourly, write_epw  # noqa: E402
from meteoman.epw.reader import epw_equal, read_epw, read_epw_file  # noqa: E402
from meteoman.epw.validate import EpwValidationError  # noqa: E402

FIXTURES = Path(__file__).parents[2] / "fixtures" / "epw"
GOLDEN = FIXTURES / "golden_3row.epw"
REAL_DAY = FIXTURES / "real_year_small.epw"
TMYX = FIXTURES / "tmyx_small.epw"
SRC = Path(__file__).parents[3] / "src" / "meteoman" / "epw"

SITE = Site(lat=41.9, lon=-87.9, elevation_m=201.5, tz_offset_h=-6.0, name="X", wmo_id="725300")


def year_epw(year: int):
    """A whole synthetic year through the builder (rounded values only after a write)."""
    start = pd.Timestamp(f"{year}-01-01 01:00")
    end = pd.Timestamp(f"{year + 1}-01-01 00:00")
    local = pd.date_range(start, end, freq="h")
    idx = (local + pd.Timedelta(hours=6)).tz_localize("UTC")
    h = HourlyData.empty(idx)
    rng = np.random.default_rng(1)
    for c, lo, hi in ((v.DRY_BULB, -20, 35), (v.DEW_POINT, -25, 20), (v.PRESSURE, 98000, 101000)):
        h.values[c] = rng.uniform(lo, hi, len(idx))
        h.flags[c] = np.uint8(Flag.OBSERVED)
    return from_hourly(SITE, h)


# --- round trip -------------------------------------------------------------------------------


def test_round_trip_golden_text_is_byte_identical():
    text = GOLDEN.read_text()
    epw = read_epw(text, check_rows=False)
    assert write_epw(epw, check=False) == text


def test_round_trip_golden_read_write_read_is_equal():
    first = read_epw(GOLDEN.read_text(), check_rows=False)
    second = read_epw(write_epw(first, check=False), check_rows=False)
    assert epw_equal(first, second)


def test_round_trip_of_the_builders_canned_example():
    x = canned_epw()
    y = read_epw(write_epw(x, check=False), check_rows=False)
    assert y.header.location == x.header.location
    assert y.header.ground_temperatures == x.header.ground_temperatures
    assert y.header.data_periods == x.header.data_periods
    assert y.header.leap_year_observed == x.header.leap_year_observed
    assert list(y.data.columns) == list(f.COLUMNS) and len(y.data) == 3
    # values are rounded by the writer's formats, nothing else changes
    assert y.data[v.DRY_BULB].tolist() == [-5.0, -5.6, -6.0]
    assert y.data[v.REL_HUMIDITY].tolist() == [78.0, 80.0, 76.0]
    assert y.data[v.PRECIP].iloc[:2].tolist() == [0.0, 0.2]
    assert np.isnan(y.data[v.PRECIP].iloc[2]) and np.isnan(y.data[f.ALBEDO]).all()
    assert y.data[f.DATA_FLAGS].tolist() == x.data[f.DATA_FLAGS].tolist()


@pytest.mark.parametrize("year,rows", [(2023, 8760), (2024, 8784)])
def test_full_year_round_trip_exact(year, rows):
    text = write_epw(year_epw(year))
    y = read_epw(text)  # also validates the row sequence, leap or not
    assert len(y.data) == rows
    assert write_epw(y) == text
    assert epw_equal(y, read_epw(text))


def test_epw_equal_detects_differences():
    a = read_epw(GOLDEN.read_text(), check_rows=False)
    b = read_epw(GOLDEN.read_text(), check_rows=False)
    assert epw_equal(a, b)
    b.data.loc[0, v.DRY_BULB] = 7.0
    assert not epw_equal(a, b)
    c = read_epw(GOLDEN.read_text(), check_rows=False)
    c.header.comments_1 = "other"
    assert not epw_equal(a, c)


def test_column_types_match_the_builder():
    y = read_epw(GOLDEN.read_text(), check_rows=False)
    x = canned_epw()
    assert [d.kind for d in y.data.dtypes] == [d.kind for d in x.data.dtypes]


def test_missing_codes_become_nan_and_real_zeros_stay():
    y = read_epw(GOLDEN.read_text(), check_rows=False)
    assert y.data[v.VISIBILITY].isna().all() and y.data[f.PRESENT_WEATHER_OBS].isna().all()
    assert y.data[f.PRESENT_WEATHER_CODES].isna().all()
    assert (y.data[v.GHI] == 0).all() and (y.data[v.WIND_DIR] == [270, 0, 315]).all()


def test_present_weather_codes_keep_leading_zeros():
    text = REAL_DAY.read_text().replace("9,999999999,", "0,000000000,", 1)
    y = read_epw(text)
    assert y.data[f.PRESENT_WEATHER_CODES].iloc[0] == "000000000"
    assert y.data[f.PRESENT_WEATHER_OBS].iloc[0] == 0


# --- tolerance for third-party files ------------------------------------------------------------


@pytest.fixture(scope="module")
def plain():
    return read_epw(REAL_DAY.read_text())


def _variants(text: str) -> dict[str, str | bytes]:
    lines = text.split("\n")[:-1]
    return {
        "crlf": text.replace("\n", "\r\n"),
        "cr_only": text.replace("\n", "\r"),
        "bom_str": "\ufeff" + text,
        "bom_bytes": b"\xef\xbb\xbf" + text.encode(),
        "crlf_bom_bytes": b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode(),
        "trailing_commas": "\n".join(x + "," for x in lines) + "\n",
        "trailing_commas_many": "\n".join(x + ",,," for x in lines) + "\n",
        "no_final_newline": text.rstrip("\n"),
        "blank_lines": "\n\n".join(lines) + "\n\n\n",
        "trailing_spaces": "\n".join(x + "  " for x in lines) + "\n",
        "extra_header_comments": "\n".join(
            [
                *lines[:6],
                "COMMENTS 3,an extra note",
                "! produced by some converter",
                "COMMENTS 1,a second COMMENTS 1 line is ignored",
                *lines[6:],
            ]
        )
        + "\n",
        "lowercase_records": "\n".join([lines[0].replace("LOCATION", "location"), *lines[1:]])
        + "\n",
        "bytes_plain": text.encode(),
    }


@pytest.mark.parametrize("name", list(_variants("x\n")))
def test_tolerated_variants_read_identically(plain, name):
    got = read_epw(_variants(REAL_DAY.read_text())[name])
    assert epw_equal(got, plain)


def test_latin1_bytes_are_accepted():
    text = REAL_DAY.read_text().replace("Testville", "Zürich")
    y = read_epw(text.encode("latin-1"))
    assert y.header.location.city == "Zürich"


def test_third_party_tmyx_layout_fixture_reads():
    raw = TMYX.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw and b",\r\n" in raw  # quirks present
    y = read_epw_file(TMYX)
    assert len(y.data) == 288 and len(y.header.data_periods) == 12
    assert "TMYx" in y.header.comments_1
    assert sorted(y.data[f.YEAR].unique().tolist())[:2] == [1998, 1999]


def test_comments_with_commas_are_kept_joined():
    text = REAL_DAY.read_text().replace(
        "COMMENTS 1,Hand-built 1-day example", "COMMENTS 1,one, two,three"
    )
    assert read_epw(text).header.comments_1 == "one, two,three"


def test_header_records_in_any_order_and_optional_ones_default():
    lines = REAL_DAY.read_text().split("\n")
    shuffled = [lines[7], lines[0], *lines[5:7], *lines[8:]]  # DATA PERIODS first? no: see below
    # DATA PERIODS ends the header, so a file with it first has no LOCATION before it.
    with pytest.raises(EpwValidationError, match="LOCATION"):
        read_epw("\n".join(shuffled))
    minimal = "\n".join([lines[0], lines[7], *lines[8:]])
    y = read_epw(minimal)
    assert y.header.design_conditions_raw == "0" and y.header.ground_temperatures == []
    assert y.header.leap_year_observed is False and y.header.comments_1 == ""


def test_ground_temperature_layers_parse():
    y = read_epw(REAL_DAY.read_text())
    (layer,) = y.header.ground_temperatures
    assert layer.depth_m == 0.5 and layer.monthly_c[0] == 1.0 and layer.monthly_c[-1] == 12.0


def test_design_conditions_raw_is_kept():
    text = REAL_DAY.read_text().replace(
        "DESIGN CONDITIONS,0", "DESIGN CONDITIONS,1,Climate Design Data,,Heating,1,-5.0,"
    )
    assert read_epw(text).header.design_conditions_raw == "1,Climate Design Data,,Heating,1,-5.0"


def test_leap_flag_yes_allows_feb_29_and_no_rejects_it():
    base = write_epw(year_epw(2024))
    assert len(read_epw(base).data) == 8784
    bad = base.replace("HOLIDAYS/DAYLIGHT SAVINGS,Yes", "HOLIDAYS/DAYLIGHT SAVINGS,No")
    with pytest.raises(EpwValidationError, match="line"):
        read_epw(bad)


# --- malformed input ----------------------------------------------------------------------------

MALFORMED = [
    ("01_short_row.epw", 20, None, "expected 35 fields but found 34"),
    ("02_non_numeric.epw", 12, "7 (Dry Bulb Temperature)", "'abc' is not a number"),
    ("03_out_of_range.epw", 15, "9 (Relative Humidity)", "250 is outside the valid range"),
    ("04_truncated.epw", 28, None, "file ends after 20 data rows"),
    ("05_duplicate_hour.epw", 14, None, "duplicate hour 01/01 hour 5"),
    ("06_missing_hour.epw", 15, None, "missing hour: expected 01/01 hour 7 but found 01/01 hour 8"),
    ("07_bad_location.epw", 1, "latitude", "'north' is not a number"),
    ("08_bad_data_period.epw", 8, "period 1 start day", "'Funday' is not a weekday name"),
]


def test_there_are_eight_malformed_fixtures():
    assert sorted(p.name for p in (FIXTURES / "malformed").glob("*.epw")) == [
        m[0] for m in MALFORMED
    ]


@pytest.mark.parametrize("name,line,field,message", MALFORMED)
def test_malformed_fixture_names_line_field_and_problem(name, line, field, message):
    with pytest.raises(EpwValidationError) as e:
        read_epw_file(FIXTURES / "malformed" / name)
    err = e.value
    assert err.line == line and err.field == field
    assert message in str(err) and f"line {line}" in str(err)
    if field:
        assert f"field {field}" in str(err)


def test_error_type_is_a_value_error_and_a_meteoman_error():
    with pytest.raises(EpwValidationError) as e:
        read_epw("")
    assert isinstance(e.value, ValueError) and isinstance(e.value, MeteoManError)


def _day() -> list[str]:
    return REAL_DAY.read_text().split("\n")


def _swap(line_no: int, col: int, token: str) -> str:
    lines = _day()
    parts = lines[line_no - 1].split(",")
    parts[col] = token
    lines[line_no - 1] = ",".join(parts)
    return "\n".join(lines)


@pytest.mark.parametrize("token", ["nan", "inf", "-inf", "1e999x", "0x10", "1_0", "", "--1", "1,5"])
def test_non_numeric_tokens_are_rejected(token):
    with pytest.raises(EpwValidationError) as e:
        read_epw(_swap(10, 6, token))
    assert e.value.line == 10 or e.value.line is None


def test_extra_nonempty_field_is_a_field_count_error():
    lines = _day()
    lines[9] += ",7"
    with pytest.raises(EpwValidationError, match="expected 35 fields but found 36") as e:
        read_epw("\n".join(lines))
    assert e.value.line == 10


@pytest.mark.parametrize(
    "col,token,field",
    [(1, "13", "2 (Month)"), (3, "25", "4 (Hour)"), (3, "0", "4 (Hour)"), (6, "99.0", "7 "),
     (20, "361", "21 (Wind Direction)"), (22, "11", "23 (Total Sky Cover)")],
)  # fmt: skip
def test_out_of_range_names_the_field(col, token, field):
    with pytest.raises(EpwValidationError) as e:
        read_epw(_swap(12, col, token))
    assert e.value.line == 12 and e.value.field.startswith(field)


def test_year_missing_code_is_not_accepted():
    with pytest.raises(EpwValidationError, match="1 .Year"):
        read_epw(_swap(9, 0, "9999"))


def test_empty_and_header_only_inputs():
    with pytest.raises(EpwValidationError, match="no DATA PERIODS"):
        read_epw("")
    with pytest.raises(EpwValidationError, match="no DATA PERIODS"):
        read_epw("\n".join(_day()[:7]))
    with pytest.raises(EpwValidationError, match="no data rows"):
        read_epw("\n".join(_day()[:8]))


def test_binary_and_wrong_type_inputs():
    with pytest.raises(EpwValidationError, match="NUL"):
        read_epw(b"\x00\x01\x02")
    with pytest.raises(TypeError):
        read_epw(12)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "old,new,message",
    [
        ("HOLIDAYS/DAYLIGHT SAVINGS,No", "HOLIDAYS/DAYLIGHT SAVINGS,Maybe", "Yes or No"),
        ("LOCATION,Testville,ZZ,XXX,Hand built,999999,45.5", "LOCATION,Testville,ZZ", "needs 10"),
        ("-100.25", "-190.0", "longitude"),
        ("45.5", "95.0", "latitude"),
        ("-6.0,300.0", "-26.0,300.0", "time zone"),
        ("GROUND TEMPERATURES,1,", "GROUND TEMPERATURES,2,", "announces 2 layer"),
        ("DATA PERIODS,1,1,Data,Sunday,1/1,1/1", "DATA PERIODS,1,2,Data,Sunday,1/1,1/1", "2 records per hour"),  # noqa: E501
        ("DATA PERIODS,1,1,Data,Sunday,1/1,1/1", "DATA PERIODS,2,1,Data,Sunday,1/1,1/1", "announces 2"),  # noqa: E501
        ("1/1,1/1", "1/1,Jan 1", "not a month/day date"),
        ("1/1,1/1", "2/30,2/30", "bad data period"),
        ("1/1,1/1", "3/1,2/1", "bad data period"),
    ],
)  # fmt: skip
def test_header_problems_name_the_line(old, new, message):
    text = REAL_DAY.read_text()
    assert old in text
    with pytest.raises(EpwValidationError, match=message) as e:
        read_epw(text.replace(old, new, 1))
    assert e.value.line is not None and e.value.line <= 8


def test_extra_rows_and_wrong_periods_are_reported():
    lines = _day()
    with pytest.raises(EpwValidationError, match="extra row") as e:
        read_epw("\n".join([*lines[:-1], lines[-2].replace(",24,60,", ",24,60,"), ""]))
    assert e.value.line == 33  # header 8 + 24 rows, the 25th data row is line 33
    two_days = REAL_DAY.read_text().replace("1/1,1/1", "1/1,1/2")
    with pytest.raises(EpwValidationError, match="file ends after 24 data rows"):
        read_epw(two_days)


def test_check_rows_false_still_validates_every_row():
    text = _swap(10, 8, "250")
    with pytest.raises(EpwValidationError, match="250"):
        read_epw(text, check_rows=False)
    assert len(read_epw("\n".join(_day()[:20]), check_rows=False).data) == 12


def test_out_of_order_and_uncovered_hours():
    lines = _day()
    lines[9], lines[10] = lines[10], lines[9]
    with pytest.raises(EpwValidationError, match="line 10"):
        read_epw("\n".join(lines))
    lines = _day()
    lines[9] = lines[9].replace("2023,1,1,2,", "2023,6,1,2,")
    with pytest.raises(EpwValidationError, match="not covered"):
        read_epw("\n".join(lines))


# --- the reader never evaluates input ------------------------------------------------------------


def test_code_in_a_field_is_text_not_executed(tmp_path):
    marker = tmp_path / "pwned"
    payload = f"__import__('pathlib').Path({str(marker)!r}).touch()"
    with pytest.raises(EpwValidationError, match="is not a number"):
        read_epw(_swap(9, 6, payload))
    comment = REAL_DAY.read_text().replace(
        "Hand-built 1-day example", f"{payload} exec('x') $(touch {marker})"
    )
    y = read_epw(comment)  # free text in a comment is data
    assert "__import__" in y.header.comments_1
    assert not marker.exists()


def test_no_evaluating_or_unpickling_calls_in_the_epw_package():
    banned_calls = {"eval", "exec", "compile", "__import__", "input", "open"}
    banned_modules = {
        "pickle",
        "cPickle",
        "marshal",
        "shelve",
        "yaml",
        "subprocess",
        "os",
        "ctypes",
    }
    for name in ("reader.py", "validate.py", "typical.py", "convert.py"):
        tree = ast.parse((SRC / name).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in banned_calls, (name, node.func.id)
            if isinstance(node, ast.Import):
                assert not {a.name.split(".")[0] for a in node.names} & banned_modules, name
            if isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] not in banned_modules, name
            if isinstance(node, ast.Attribute):
                assert node.attr not in {"eval", "exec", "loads", "read_pickle", "to_pickle"}, name


def test_pandas_read_csv_and_friends_are_not_used():
    for name in ("reader.py", "validate.py"):
        assert "read_csv" not in (SRC / name).read_text()
