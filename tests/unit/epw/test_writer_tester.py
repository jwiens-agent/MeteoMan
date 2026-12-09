"""Tester checks for T5, written from the EnergyPlus Auxiliary Programs documents.

The expected values below are typed from "EPW Data Dictionary" (data fields, missing values)
and "Data Sources/Uncertainty" (flag positions), not imported from meteoman.epw.fields.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.epw import DataPeriod, from_hourly, sanitise, write_epw

GOLDEN = Path(__file__).parents[2] / "fixtures" / "epw" / "golden_3row.epw"

# Dictionary N1..N29 missing values, in record order after the 6 leading fields.
DOC_MISSING = [
    "99.9", "99.9", "999", "999999", "9999", "9999", "9999", "9999", "9999", "9999",
    "999999", "999999", "999999", "9999", "999", "999", "99", "99", "9999", "99999",
    "9", "999999999", "999", "0.999", "999", "99", "999", "999", "99",
]  # fmt: skip

SITE = Site(lat=-33.9, lon=151.2, elevation_m=6.0, tz_offset_h=10.0, name="Sydney")


def _hourly(start: str, end: str, tz: float = 10.0) -> HourlyData:
    # Local standard-time hours 1..24 of each day; UTC index = local end-of-hour - tz.
    local = pd.date_range(start, pd.Timestamp(end) + pd.Timedelta(hours=23), freq="h")
    idx = (local + pd.Timedelta(hours=1) - pd.Timedelta(hours=tz)).tz_localize("UTC")
    h = HourlyData.empty(idx)
    h.values[v.DRY_BULB] = 20.0
    h.flags[v.DRY_BULB] = np.full(len(idx), Flag.OBSERVED, dtype=np.uint8)
    return h


def _rows(text: str) -> list[list[str]]:
    return [ln.split(",") for ln in text.split("\n")[8:] if ln]


def test_golden_header_fieldwise():
    lines = GOLDEN.read_text().split("\n")
    assert [ln.split(",")[0] for ln in lines[:8]] == [
        "LOCATION",
        "DESIGN CONDITIONS",
        "TYPICAL/EXTREME PERIODS",
        "GROUND TEMPERATURES",
        "HOLIDAYS/DAYLIGHT SAVINGS",
        "COMMENTS 1",
        "COMMENTS 2",
        "DATA PERIODS",
    ]
    loc = lines[0].split(",")
    assert len(loc) == 10
    assert loc[1:5] == ["Chicago Ohare", "-", "USA", "MeteoMan"]
    assert [float(x) for x in loc[6:]] == [41.9, -87.9, -6.0, 201.5]
    gt = lines[3].split(",")
    assert gt[1] == "2" and len(gt) == 2 + 2 * 16
    assert lines[4].split(",") == ["HOLIDAYS/DAYLIGHT SAVINGS", "No", "0", "0", "0"]
    assert lines[7].split(",") == ["DATA PERIODS", "1", "1", "Data", "Sunday", "1/1", "1/1"]


def test_golden_rows_have_35_fields_in_dictionary_order():
    rows = _rows(GOLDEN.read_text())
    assert len(rows) == 3
    assert all(len(r) == 35 for r in rows)
    r = rows[0]
    assert r[:5] == ["2023", "1", "1", "1", "60"]
    assert len(r[5]) == 44
    # N1 DB, N2 DP, N3 RH, N4 pressure, N14.. wind, sky
    assert r[6:10] == ["-5.0", "-8.0", "78", "99120"]
    assert r[20:24] == ["270", "3.0", "10", "10"]  # wind dir, speed, total, opaque sky
    assert rows[2][33:] == ["999", "99"]  # missing liquid precip depth, quantity


def test_golden_flag_positions_follow_data_sources_uncertainty_page():
    # 22 pairs: DB DP RH P | IR GHI DNI DHI | 3 illum + zenith lum | WD WS TSC OSC VIS CEIL |
    # PW AOD SNOW DAYS. Source letter ranges: met A-F, radiation A-H, illuminance I, "?" unknown.
    flags = GOLDEN.read_text().split("\n")[8].split(",")[5]
    pairs = [flags[i : i + 2] for i in range(0, 44, 2)]
    assert len(pairs) == 22
    for i in range(0, 4):
        assert pairs[i][0] in "ABCEF"
    for i in range(5, 8):
        assert pairs[i][0] in "ABCDEFGH"
    assert pairs[4] == "?9"  # IR: MeteoMan has no data in the canned example
    assert pairs[8:12] == ["?9"] * 4  # illuminance absent
    for i in (12, 13, 14, 15):
        assert pairs[i][0] in "ABCEF?"
    assert pairs[18] == pairs[19] == pairs[21] == "?9"  # PW, AOD, days since snow: no column


def test_all_missing_row_matches_dictionary_codes():
    idx = _hourly("2023-01-01", "2023-01-01").values.index
    epw = from_hourly(
        SITE, HourlyData.empty(idx), data_periods=[DataPeriod((1, 1), (1, 1), "Sunday")], leap=False
    )
    row = _rows(write_epw(epw, check=False))
    assert len(row) == 24
    # Dry bulb absent in this frame: everything after the flags is a missing code
    # except liquid precip quantity, which follows depth.
    assert row[0][6:] == DOC_MISSING
    assert row[0][5] == "?9" * 22


@pytest.mark.parametrize("tz", [10.0, -6.0, 0.0, 5.5, -3.5])
def test_year_boundaries_for_zones(tz):
    text = write_epw(from_hourly(_site(tz), _hourly("2023-01-01", "2023-12-31", tz)))
    rows = _rows(text)
    assert len(rows) == 8760
    assert rows[0][:5] == ["2023", "1", "1", "1", "60"]
    assert rows[-1][:5] == ["2023", "12", "31", "24", "60"]


def _site(tz: float) -> Site:
    return Site(lat=0.0, lon=0.0, elevation_m=0.0, tz_offset_h=tz, name="Z")


def test_leap_year_feb29_has_24_hours_and_yes_flag():
    text = write_epw(from_hourly(SITE, _hourly("2024-01-01", "2024-12-31")))
    lines = text.split("\n")
    assert lines[4] == "HOLIDAYS/DAYLIGHT SAVINGS,Yes,0,0,0"
    assert lines[7] == "DATA PERIODS,1,1,Data,Monday,1/1,12/31"
    feb29 = [r for r in _rows(text) if r[1:3] == ["2", "29"]]
    assert [r[3] for r in feb29] == [str(h) for h in range(1, 25)]
    assert len(_rows(text)) == 8784


@pytest.mark.parametrize(
    ("start", "end", "weekday", "span"),
    [
        ("2023-07-04", "2023-07-04", "Tuesday", "7/4,7/4"),
        ("2024-02-28", "2024-03-01", "Wednesday", "2/28,3/1"),
        ("2023-10-01", "2023-12-31", "Sunday", "10/1,12/31"),
    ],
)
def test_partial_periods_real_dates_and_weekday(start, end, weekday, span):
    text = write_epw(from_hourly(SITE, _hourly(start, end)))
    assert text.split("\n")[7] == f"DATA PERIODS,1,1,Data,{weekday},{span}"
    rows = _rows(text)
    assert rows[0][3] == "1" and rows[-1][3] == "24"
    assert len(rows) % 24 == 0


@pytest.mark.parametrize(
    "bad",
    ["a,b", "x\ny", "x\r\ny", "x\ty", "a,\nCOMMENTS 2,evil", "  many   spaces  "],
)
def test_sanitised_comment_stays_one_field_one_line(bad):
    out = sanitise(bad)
    assert "," not in out and "\n" not in out and "\r" not in out and "\t" not in out
    assert "  " not in out
    epw = from_hourly(SITE, _hourly("2023-01-01", "2023-01-01"), (bad, bad))
    lines = write_epw(epw, check=False).split("\n")
    assert lines[5].count(",") == 1 and lines[6].count(",") == 1
    assert lines[7].startswith("DATA PERIODS")
    assert len(lines) == 8 + 24 + 1


def test_file_written_to_path_matches_returned_text(tmp_path):
    epw = from_hourly(SITE, _hourly("2023-01-01", "2023-01-01"))
    p = tmp_path / "x.epw"
    text = write_epw(epw, p, check=False)
    raw = p.read_bytes()
    assert raw == text.encode("utf-8")
    assert b"\r" not in raw and raw.endswith(b"\n") and not raw.endswith(b"\n\n")
