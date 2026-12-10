"""EPW model and writer tests (T5). Syntax reference: EnergyPlus Auxiliary Programs,
"EnergyPlus Weather File (EPW) Data Dictionary" and "Data Sources/Uncertainty"."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from canned import canned_epw, canned_hourly  # noqa: E402

from meteoman.core import variables as v  # noqa: E402
from meteoman.core.model import Flag, HourlyData, Site  # noqa: E402
from meteoman.epw import DataPeriod, EpwFile, from_hourly, sanitise, write_epw  # noqa: E402
from meteoman.epw import fields as f  # noqa: E402
from meteoman.epw.build import build_flags, local_fields  # noqa: E402
from meteoman.epw.writer import header_lines  # noqa: E402

GOLDEN = Path(__file__).parents[2] / "fixtures" / "epw" / "golden_3row.epw"

SITE = Site(lat=41.9, lon=-87.9, elevation_m=201.5, tz_offset_h=-6.0, name="X", wmo_id="725300")


def year_hourly(start_lst: str, end_lst: str, tz: float = -6.0) -> HourlyData:
    """Hourly data covering whole LST days start..end (inclusive), all values 1.0, OBSERVED."""
    first_end = pd.Timestamp(start_lst) + pd.Timedelta(hours=1)
    last_end = pd.Timestamp(end_lst) + pd.Timedelta(days=1)
    local = pd.date_range(first_end, last_end, freq="h")
    idx = (local - pd.Timedelta(hours=tz)).tz_localize("UTC")
    h = HourlyData.empty(idx)
    for c in (v.DRY_BULB, v.DEW_POINT, v.PRESSURE):
        h.values[c] = 1.0
        h.flags[c] = np.uint8(Flag.OBSERVED)
    return h


# --- golden files --------------------------------------------------------------------------


def test_three_row_golden_byte_for_byte():
    text = write_epw(canned_epw(), check=False)
    assert text.encode("utf-8") == GOLDEN.read_bytes()


def test_golden_header_lines_literal():
    """Header syntax per the EPW data dictionary, written out by hand."""
    lines = GOLDEN.read_text().split("\n")
    assert lines[:8] == [
        "LOCATION,Chicago Ohare,-,USA,MeteoMan,725300,41.9,-87.9,-6.0,201.5",
        "DESIGN CONDITIONS,0",
        "TYPICAL/EXTREME PERIODS,0",
        "GROUND TEMPERATURES,2,0.5,1.4,1800.0,1200.0,1.00,2.00,3.00,4.00,5.00,6.00,7.00,8.00,"
        "9.00,10.00,11.00,12.00,2.0,1.4,1800.0,1200.0,1.50,2.50,3.50,4.50,5.50,6.50,7.50,8.50,"
        "9.50,10.50,11.50,12.50",
        "HOLIDAYS/DAYLIGHT SAVINGS,No,0,0,0",
        "COMMENTS 1,Source: NOAA GHCNh; NASA POWER. Contains modified Copernicus data",
        "COMMENTS 2,Hand-made 3 row example; not a real year",
        "DATA PERIODS,1,1,Data,Sunday,1/1,1/1",
    ]
    assert lines[11] == ""  # file ends with exactly one newline
    assert "\r" not in GOLDEN.read_text()


def test_location_record_has_ten_fields_and_ground_temps_count():
    lines = GOLDEN.read_text().split("\n")
    assert len(lines[0].split(",")) == 10  # LOCATION + N1..A4 (9 fields)
    ground = lines[3].split(",")
    assert int(ground[1]) == 2
    assert len(ground) == 2 + 2 * (4 + 12)  # name, N1, then (depth, k, rho, cp, 12 temps) x2


def test_golden_data_rows_have_35_fields_and_exact_values():
    rows = [r.split(",") for r in GOLDEN.read_text().splitlines()[8:]]
    assert len(rows) == 3 and all(len(r) == 35 for r in rows)
    r1 = rows[0]
    assert r1[:5] == ["2023", "1", "1", "1", "60"]
    assert r1[5] == "A7A7E8A7?9A7H8D6?9?9?9?9A7A7A7A7?9?9?9?9?9?9"
    assert r1[6:10] == ["-5.0", "-8.0", "78", "99120"]  # DB, DP, RH, pressure
    assert r1[10:13] == ["9999", "9999", "9999"]  # ETR, ETRN, IR missing
    assert r1[13:16] == ["0", "0", "0"]  # GHI, DNI, DHI
    assert r1[16:20] == ["999999", "999999", "999999", "9999"]  # illuminance, zenith lum
    assert r1[20:22] == ["270", "3.0"]  # wind dir, speed
    assert r1[22:24] == ["10", "10"]
    assert r1[24:] == ["9999", "99999", "9", "999999999", "999", "0.999", "999", "99", "999",
                       "0.0", "1"]  # fmt: skip
    # third row: precipitation missing -> depth 999, quantity 99; hour 3
    assert rows[2][3] == "3" and rows[2][-2:] == ["999", "99"]
    assert rows[1][-2:] == ["0.2", "1"]


# --- field table ---------------------------------------------------------------------------


def test_field_table_matches_dictionary_order():
    names = [fld.name for fld in f.FIELDS]
    assert len(names) == 35
    assert names[:7] == [
        "Year", "Month", "Day", "Hour", "Minute",
        "Data Source and Uncertainty Flags", "Dry Bulb Temperature",
    ]  # fmt: skip
    assert names[7:10] == ["Dew Point Temperature", "Relative Humidity",
                           "Atmospheric Station Pressure"]  # fmt: skip
    assert names[13] == "Global Horizontal Radiation"
    assert names[19:22] == ["Zenith Luminance", "Wind Direction", "Wind Speed"]
    assert names[-2:] == ["Liquid Precipitation Depth", "Liquid Precipitation Quantity"]
    assert [fld.number for fld in f.FIELDS] == list(range(1, 36))


def test_all_missing_row_uses_dictionary_missing_codes():
    h = HourlyData.empty(canned_hourly().values.index)
    text = write_epw(from_hourly(SITE, h, data_periods=[DataPeriod((1, 1), (1, 1), "Sunday")],
                                 leap=False), check=False)  # fmt: skip
    row = text.splitlines()[8].split(",")
    assert row[5] == "?9" * 22
    assert row[6:] == [
        "99.9", "99.9", "999", "999999", "9999", "9999", "9999", "9999", "9999", "9999",
        "999999", "999999", "999999", "9999", "999", "999", "99", "99", "9999", "99999", "9",
        "999999999", "999", "0.999", "999", "99", "999", "999", "99",
    ]  # fmt: skip


def test_no_negative_zero():
    h = canned_hourly()
    h.values[v.DRY_BULB] = [-0.04, -0.4, -0.0]
    h.values[v.GHI] = [-0.3, 0.0, 0.4]
    text = write_epw(
        from_hourly(SITE, h, data_periods=[DataPeriod((1, 1), (1, 1), "Sunday")]), check=False
    )
    rows = [r.split(",") for r in text.splitlines()[8:]]
    assert [r[6] for r in rows] == ["0.0", "-0.4", "0.0"]
    assert [r[13] for r in rows] == ["0", "0", "0"]


# --- leap and partial years ----------------------------------------------------------------


def test_leap_amy_has_8784_rows_and_yes():
    epw = from_hourly(SITE, year_hourly("2024-01-01", "2024-12-31"))
    text = write_epw(epw)
    lines = text.split("\n")
    assert len(lines) == 8 + 8784 + 1
    assert lines[4] == "HOLIDAYS/DAYLIGHT SAVINGS,Yes,0,0,0"
    assert lines[7] == "DATA PERIODS,1,1,Data,Monday,1/1,12/31"
    first, last = lines[8].split(","), lines[-2].split(",")
    assert first[:5] == ["2024", "1", "1", "1", "60"]
    assert last[:5] == ["2024", "12", "31", "24", "60"]
    assert any(r.startswith("2024,2,29,24,") for r in lines[8:])


def test_non_leap_year_has_8760_rows_and_no():
    text = write_epw(from_hourly(SITE, year_hourly("2023-01-01", "2023-12-31")))
    lines = text.split("\n")
    assert len(lines) == 8 + 8760 + 1
    assert lines[4] == "HOLIDAYS/DAYLIGHT SAVINGS,No,0,0,0"
    assert lines[7] == "DATA PERIODS,1,1,Data,Sunday,1/1,12/31"


@pytest.mark.parametrize(
    ("start", "end", "weekday", "m1", "d1", "m2", "d2", "rows", "leap"),
    [
        ("2023-03-15", "2023-12-31", "Wednesday", 3, 15, 12, 31, 292 * 24, "No"),
        ("2024-01-01", "2024-02-10", "Monday", 1, 1, 2, 10, 41 * 24, "No"),
        ("2024-03-15", "2024-03-16", "Friday", 3, 15, 3, 16, 48, "No"),
        ("2024-02-28", "2024-03-01", "Wednesday", 2, 28, 3, 1, 3 * 24, "Yes"),
    ],
)
def test_partial_year_data_period(start, end, weekday, m1, d1, m2, d2, rows, leap):
    epw = from_hourly(SITE, year_hourly(start, end))
    text = write_epw(epw)
    lines = text.split("\n")
    assert lines[7] == f"DATA PERIODS,1,1,Data,{weekday},{m1}/{d1},{m2}/{d2}"
    assert lines[4] == f"HOLIDAYS/DAYLIGHT SAVINGS,{leap},0,0,0"
    assert len(lines) == 8 + rows + 1
    assert lines[8].split(",")[1:4] == [str(m1), str(d1), "1"]
    assert lines[-2].split(",")[1:4] == [str(m2), str(d2), "24"]


def test_partial_first_year_of_a_range_spanning_two_years():
    """AMY 2023-03-15..2024-02-10: file 2023 partial from 3/15, file 2024 partial to 2/10."""
    h23 = year_hourly("2023-03-15", "2023-12-31")
    h24 = year_hourly("2024-01-01", "2024-02-10")
    assert write_epw(from_hourly(SITE, h23)).split("\n")[7].endswith("Wednesday,3/15,12/31")
    t24 = write_epw(from_hourly(SITE, h24, leap=True)).split("\n")
    assert t24[7].endswith("Monday,1/1,2/10") and "Yes" in t24[4]


def test_row_count_mismatch_is_rejected():
    epw = from_hourly(SITE, year_hourly("2024-01-01", "2024-12-31"))
    epw.header.leap_year_observed = False  # 8784 rows but "No" implies 8760
    with pytest.raises(ValueError, match="8784 data rows"):
        write_epw(epw)
    epw2 = from_hourly(SITE, year_hourly("2023-01-01", "2023-12-31"))
    epw2.data = epw2.data.iloc[:-1]
    with pytest.raises(ValueError, match="8759 data rows"):
        write_epw(epw2)


def test_period_endpoint_mismatch_is_rejected():
    epw = from_hourly(SITE, year_hourly("2023-01-01", "2023-01-02"))
    epw.header.data_periods = [DataPeriod((1, 2), (1, 3), "Monday")]
    with pytest.raises(ValueError, match="first row"):
        write_epw(epw)


def test_data_period_rejects_bad_weekday_and_year_crossing():
    with pytest.raises(ValueError, match="weekday"):
        DataPeriod((1, 1), (1, 2), "Funday")
    with pytest.raises(ValueError, match="year end"):
        DataPeriod((7, 1), (6, 30), "Monday")


def test_epwfile_requires_exact_columns():
    epw = from_hourly(SITE, year_hourly("2023-01-01", "2023-01-01"))
    with pytest.raises(ValueError, match="columns"):
        EpwFile(header=epw.header, data=epw.data.drop(columns=[v.GHI]))


# --- time fields ---------------------------------------------------------------------------


@pytest.mark.parametrize("tz", [-10.0, -6.0, 0.0, 1.0, 5.5, 5.75, -3.5, 12.0])
def test_local_fields_first_and_last_row(tz):
    h = year_hourly("2023-01-01", "2023-12-31", tz)
    d = local_fields(h.values.index, tz)
    assert len(d) == 8760
    assert d.iloc[0].tolist() == [2023, 1, 1, 1]
    assert d.iloc[-1].tolist() == [2023, 12, 31, 24]


# --- flags field ---------------------------------------------------------------------------


def test_flags_string_is_44_chars_and_maps_each_flag():
    h = HourlyData.empty(pd.DatetimeIndex(["2023-01-01 07:00"] * 1, tz="UTC"))
    expect = {
        Flag.OBSERVED: ("A7", "A5", "I7"),
        Flag.INTERPOLATED: ("B8", "F8", "I7"),
        Flag.FILLED_REANALYSIS: ("E8", "H8", "I7"),
        Flag.MODELLED: ("E8", "H8", "I7"),
        Flag.DERIVED: ("E8", "D6", "I7"),
        Flag.SOURCE_GRIDDED: ("A8", "A7", "I7"),
        Flag.MISSING: ("?9", "?9", "?9"),
    }
    for flag, (met, rad, ill) in expect.items():
        h.values[:] = 1.0
        h.flags[:] = np.uint8(flag)
        s = build_flags(h).iloc[0]
        assert len(s) == f.FLAGS_LENGTH == 44
        pairs = [s[i : i + 2] for i in range(0, 44, 2)]
        for pair, (group, col) in zip(pairs, f.FLAG_LAYOUT, strict=True):
            if col is None:
                assert pair == "?9"  # no data: precipitable water, aerosol, days since snow
            else:
                assert pair == {"met": met, "rad": rad, "ill": ill}[group], (flag, col)


def test_flags_nan_value_is_missing_pair_and_absent_column_too():
    h = HourlyData.empty(pd.DatetimeIndex(["2023-01-01 07:00"], tz="UTC"))
    h.flags[v.DRY_BULB] = np.uint8(Flag.OBSERVED)  # but the value stays NaN
    assert build_flags(h).iloc[0] == "?9" * 22
    h2 = HourlyData(h.values.drop(columns=[v.GHI]), h.flags.drop(columns=[v.GHI]), {},
                    h.qc_failed.drop(columns=[v.GHI]))  # fmt: skip
    assert build_flags(h2).iloc[0] == "?9" * 22


def test_flags_unknown_code_rejected():
    h = HourlyData.empty(pd.DatetimeIndex(["2023-01-01 07:00"], tz="UTC"))
    h.values[v.DRY_BULB] = 1.0
    h.flags[v.DRY_BULB] = np.uint8(7)
    with pytest.raises(ValueError, match="unknown flag code 7"):
        build_flags(h)


# --- comment sanitising --------------------------------------------------------------------


def test_sanitise_strips_commas_and_newlines():
    out = sanitise("a,b\r\nc\nd,,  e\tf ")
    assert out == "a;b c d;; e f"
    assert "," not in out and "\n" not in out and "\r" not in out


def test_comments_cannot_break_the_header():
    epw = canned_epw()
    epw.header.comments_1 = "line1,\nCOMMENTS 2,injected\r\nDATA PERIODS,9"
    epw.header.comments_2 = "x,y"
    epw.header.location = type(epw.header.location)(city="Bad,City\nName", wmo="12,3")
    text = write_epw(epw, check=False)
    lines = text.split("\n")
    assert len(lines) == 8 + 3 + 1
    assert [ln.split(",")[0] for ln in lines[:8]] == [
        "LOCATION", "DESIGN CONDITIONS", "TYPICAL/EXTREME PERIODS", "GROUND TEMPERATURES",
        "HOLIDAYS/DAYLIGHT SAVINGS", "COMMENTS 1", "COMMENTS 2", "DATA PERIODS",
    ]  # fmt: skip
    assert lines[5] == "COMMENTS 1,line1; COMMENTS 2;injected DATA PERIODS;9"
    assert lines[6] == "COMMENTS 2,x;y"
    assert lines[0].startswith("LOCATION,Bad;City Name,") and len(lines[0].split(",")) == 10


def test_empty_blocks_are_valid_empty_form():
    h = year_hourly("2023-01-01", "2023-01-01")
    lines = write_epw(from_hourly(SITE, h)).split("\n")
    assert lines[1:4] == ["DESIGN CONDITIONS,0", "TYPICAL/EXTREME PERIODS,0",
                          "GROUND TEMPERATURES,0"]  # fmt: skip
    assert lines[5] == "COMMENTS 1," and lines[6] == "COMMENTS 2,"


def test_header_lines_returns_eight_records():
    assert len(header_lines(canned_epw().header)) == 8


# --- file output ---------------------------------------------------------------------------


def test_write_to_path_uses_lf_only(tmp_path):
    p = tmp_path / "out.epw"
    text = write_epw(canned_epw(), p, check=False)
    raw = p.read_bytes()
    assert raw == text.encode("utf-8") and b"\r" not in raw and raw.endswith(b"\n")


def test_from_hourly_rejects_empty():
    h = HourlyData.empty(pd.DatetimeIndex([], tz="UTC"))
    with pytest.raises(ValueError, match="zero rows"):
        from_hourly(SITE, h)


def test_site_without_ids_uses_standard_placeholders():
    s = Site(lat=-33.9, lon=151.2, elevation_m=6.0, tz_offset_h=10.0, name="Sydney")
    h = year_hourly("2023-01-01", "2023-01-01", 10.0)
    line = write_epw(from_hourly(s, h)).split("\n")[0]
    assert line == "LOCATION,Sydney,-,-,MeteoMan,999999,-33.9,151.2,10.0,6.0"


def test_unlimited_ceiling_is_written_as_77777_and_canonical_stays_22000():
    h = canned_hourly()
    h.values[v.CEILING] = [22000.0, 21999.0, 30000.0]
    epw = from_hourly(SITE, h, data_periods=[DataPeriod((1, 1), (1, 1), "Sunday")])
    text = write_epw(epw, check=False)
    rows = [r.split(",") for r in text.splitlines()[8:]]
    idx = [fld.column for fld in f.FIELDS].index(v.CEILING)
    assert [r[idx] for r in rows] == ["77777", "21999", "77777"]
    assert list(epw.data[v.CEILING]) == [22000.0, 21999.0, 30000.0]  # canonical frame untouched
