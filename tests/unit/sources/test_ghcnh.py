"""GHCNh observation adapter (PLAN T11): offline tests on a 3-day real PSV fixture.

Fixture ``USW00094846_2023-01-01_03.psv``: Chicago O'Hare, 2023-01-01..03, all 329 columns and
real rows (METAR FM15, SPECI FM16, SYNOP FM12), plus one verbatim duplicate of the first SPECI.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import logging
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as V
from meteoman.core.cache import RawCache
from meteoman.core.model import Flag, Site
from meteoman.preprocess.regularise import regularise
from meteoman.sources import ghcnh
from meteoman.sources.base import SourceAdapter
from meteoman.sources.ghcnh import (
    GhcnhAdapter,
    GhcnhError,
    GhcnhFormatError,
    normalise_report_type,
    parse_psv,
    psv_url,
    quality_failed,
)

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "ghcnh" / "USW00094846_2023-01-01_03.psv"
ORD = "USW00094846"
SITE = Site(
    lat=41.96, lon=-87.93, elevation_m=204.8, tz_offset_h=-6.0, name="O'Hare", station_id=ORD
)
ALL = ghcnh.PROVIDED
SRC_SUFFIX = "_source_code"


# --- helpers ------------------------------------------------------------------------------


def fixture_bytes() -> bytes:
    return FIX.read_bytes()


def raw_rows() -> list[dict[str, str]]:
    """The fixture read independently of the adapter (csv module, by header name)."""
    return list(csv.DictReader(io.StringIO(FIX.read_text()), delimiter="|"))


def edit_psv(text: str, edits: dict[int, dict[str, str]]) -> bytes:
    """Return the PSV with ``{row_index: {column: new value}}`` applied (row 0 = first data row)."""
    lines = text.splitlines()
    header = lines[0].split("|")
    for row, cells in edits.items():
        parts = lines[1 + row].split("|")
        for col, val in cells.items():
            parts[header.index(col)] = val
        lines[1 + row] = "|".join(parts)
    return ("\n".join(lines) + "\n").encode()


def one_row_psv(**cells: str) -> bytes:
    """Fixture row 0 with the given cells replaced."""
    text = FIX.read_text()
    return edit_psv(text, {0: cells})


def reorder_header(text: str, order: list[int]) -> bytes:
    lines = [ln.split("|") for ln in text.splitlines()]
    return ("\n".join("|".join(parts[i] for i in order) for parts in lines) + "\n").encode()


def drop_column(text: str, name: str) -> bytes:
    lines = [ln.split("|") for ln in text.splitlines()]
    i = lines[0].index(name)
    return (
        "\n".join("|".join(p for j, p in enumerate(parts) if j != i) for parts in lines) + "\n"
    ).encode()


def client_for(payload: bytes | int, calls: list[str] | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(str(request.url))
        if isinstance(payload, int):
            return httpx.Response(payload)
        return httpx.Response(200, content=payload)

    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture(scope="module")
def parsed():
    return parse_psv(fixture_bytes())


# --- fixture parses to the expected values ------------------------------------------------


def test_fixture_row_counts_and_types(parsed):
    frame, qc = parsed
    rows = raw_rows()
    assert len(rows) == len(frame) == 160
    assert frame["report_type"].value_counts().to_dict() == {"FM16": 77, "FM15": 72, "FM12": 11}
    assert str(frame["obs_time_utc"].dtype) == "datetime64[ns, UTC]"
    assert frame["obs_time_utc"].iloc[0] == pd.Timestamp("2023-01-01T00:51:00Z")
    assert qc == dict.fromkeys(qc, 0)  # nothing in these 3 days fails QC


def test_metar_row_expected_values(parsed):
    r = parsed[0].iloc[0]  # 2023-01-01T00:51, METAR
    assert r["report_type"] == "FM15"
    assert r[V.DRY_BULB] == 2.2 and r[V.DEW_POINT] == -1.7
    assert r[V.PRESSURE] == pytest.approx(98780.0)  # 987.8 hPa
    assert r[ghcnh.SEA_LEVEL_PRESSURE] == pytest.approx(101280.0)
    assert r[ghcnh.ALTIMETER] == pytest.approx(101220.0)
    assert r[V.WIND_SPEED] == 2.1 and r[V.WIND_DIR] == 120.0
    assert r[V.TOTAL_SKY] == 8.75 == r[V.OPAQUE_SKY]  # BKN:07 = 7 oktas
    assert r[V.PRECIP] == 0.0 and r[ghcnh.PRECIP_PERIOD] == 1.0
    assert r[V.VISIBILITY] == pytest.approx(14.484)
    assert r[V.CEILING] == 2286.0
    assert np.isnan(r[V.SNOW_DEPTH])


def test_synop_row_has_no_hourly_precip_period(parsed):
    frame = parsed[0]
    r = frame[frame["obs_time_utc"] == pd.Timestamp("2023-01-01T06:00:00Z")].iloc[0]
    assert r["report_type"] == "FM12"
    assert r[V.DRY_BULB] == 2.8 and r[V.DEW_POINT] == 0.0
    assert r[V.PRESSURE] == pytest.approx(98640.0)
    assert np.isnan(r[V.PRECIP]) and np.isnan(r[ghcnh.PRECIP_PERIOD])
    assert r[V.VISIBILITY] == 11.0


def test_speci_rows_and_exact_duplicate(parsed):
    frame = parsed[0]
    speci = frame[frame["report_type"] == "FM16"]
    first = speci.iloc[0]
    assert first["obs_time_utc"] == pd.Timestamp("2023-01-01T07:18:00Z")
    assert first[V.DRY_BULB] == 3.3 and first[V.DEW_POINT] == 0.6
    assert np.isnan(first[V.PRECIP])
    # the fixture ends with a verbatim copy of that SPECI row
    last = frame.iloc[-1]
    assert last["obs_time_utc"] == first["obs_time_utc"]
    pd.testing.assert_series_equal(last, first, check_names=False)


def test_variable_wind_is_nan_and_calm_is_zero_direction(parsed):
    frame = parsed[0]
    var = frame[frame["obs_time_utc"] == pd.Timestamp("2023-01-03T20:36:00Z")].iloc[0]
    assert var[V.WIND_SPEED] == 2.1 and np.isnan(var[V.WIND_DIR])  # direction 999 = variable
    calm = frame[frame["obs_time_utc"] == pd.Timestamp("2023-01-01T04:51:00Z")].iloc[0]
    assert calm[V.WIND_SPEED] == 0.0 and calm[V.WIND_DIR] == 0.0  # calm: speed 0, dir 0


# --- units (GHCNh documentation v1.1.0, Table 1) --------------------------------------------


def test_units_follow_table_1(parsed):
    """Table 1: °C, hPa, m/s, degrees, mm, km, m, mm (snow depth). Output is EPW units (D4)."""
    frame, rows = parsed[0], raw_rows()
    raw = {
        k: float(rows[0][k])
        for k in (
            "temperature",
            "dew_point_temperature",
            "station_level_pressure",
            "sea_level_pressure",
            "altimeter",
            "wind_speed",
            "wind_direction",
            "visibility",
            "ceiling_height",
        )
    }
    r = frame.iloc[0]
    assert r[V.DRY_BULB] == raw["temperature"]  # °C -> °C
    assert r[V.DEW_POINT] == raw["dew_point_temperature"]  # °C -> °C
    assert r[V.PRESSURE] == pytest.approx(raw["station_level_pressure"] * 100)  # hPa -> Pa
    assert r[ghcnh.SEA_LEVEL_PRESSURE] == pytest.approx(raw["sea_level_pressure"] * 100)
    assert r[ghcnh.ALTIMETER] == pytest.approx(raw["altimeter"] * 100)
    assert r[V.WIND_SPEED] == raw["wind_speed"]  # m/s -> m/s
    assert r[V.WIND_DIR] == raw["wind_direction"]  # degrees -> degrees
    assert r[V.VISIBILITY] == raw["visibility"]  # km -> km
    assert r[V.CEILING] == raw["ceiling_height"]  # m -> m


def test_precipitation_is_mm_and_snow_depth_mm_become_cm():
    text = FIX.read_text()
    data = edit_psv(text, {0: {"precipitation": "12.7", "snow_depth": "80.0"}})
    r = parse_psv(data)[0].iloc[0]
    assert r[V.PRECIP] == 12.7  # mm -> mm
    assert r[V.SNOW_DEPTH] == pytest.approx(8.0)  # 80 mm = 8 cm


def test_missing_value_marker_is_nan():
    r = parse_psv(one_row_psv(precipitation="-9999"))[0].iloc[0]
    assert np.isnan(r[V.PRECIP]) and np.isnan(r[ghcnh.PRECIP_PERIOD])


# --- header order and missing columns ------------------------------------------------------


def test_reordered_header_parses_identically(parsed):
    text = FIX.read_text()
    n = len(text.splitlines()[0].split("|"))
    order = list(reversed(range(n)))
    frame, qc = parse_psv(reorder_header(text, order))
    pd.testing.assert_frame_equal(frame, parsed[0])
    assert qc == parsed[1]
    rot = [*range(5, n), *range(5)]
    pd.testing.assert_frame_equal(parse_psv(reorder_header(text, rot))[0], parsed[0])


def test_missing_column_gives_nan_not_error(parsed):
    data = drop_column(FIX.read_text(), "visibility")
    frame, _ = parse_psv(data)
    assert frame[V.VISIBILITY].isna().all()
    assert (
        frame[V.VISIBILITY + SRC_SUFFIX] == "343"
    ).sum() > 0  # its source code column is still read
    pd.testing.assert_frame_equal(
        frame.drop(columns=[V.VISIBILITY, V.VISIBILITY + SRC_SUFFIX]),
        parsed[0].drop(columns=[V.VISIBILITY, V.VISIBILITY + SRC_SUFFIX]),
    )


def test_element_with_all_its_columns_missing_has_empty_source_codes():
    text = FIX.read_text()
    for col in [c for c in text.splitlines()[0].split("|") if c.startswith("visibility")]:
        text = drop_column(text, col).decode()
    frame, _ = parse_psv(text.encode())
    assert frame[V.VISIBILITY].isna().all()
    assert (frame[V.VISIBILITY + SRC_SUFFIX] == "").all()


def test_missing_wind_speed_column_still_gives_direction_without_calm():
    frame, _ = parse_psv(drop_column(FIX.read_text(), "wind_speed"))
    assert frame[V.WIND_SPEED].isna().all()
    assert frame[V.WIND_DIR].notna().any()


def test_missing_date_column_is_a_format_error():
    with pytest.raises(GhcnhFormatError):
        parse_psv(drop_column(FIX.read_text(), "DATE"))


def test_row_with_unparsable_date_is_dropped():
    data = edit_psv(FIX.read_text(), {3: {"DATE": "garbage"}})
    assert len(parse_psv(data)[0]) == 159


# --- source codes ---------------------------------------------------------------------------


def test_every_variable_column_has_its_source_code_unchanged(parsed):
    frame, rows = parsed[0], raw_rows()
    value_cols = [
        c
        for c in frame.columns
        if c not in (ghcnh.OBS_TIME, ghcnh.REPORT_TYPE, ghcnh.PRECIP_PERIOD)
        and not c.endswith(SRC_SUFFIX)
    ]
    assert V.DRY_BULB in value_cols and V.PRECIP in value_cols
    assert all(c + SRC_SUFFIX in frame.columns for c in value_cols)
    assert len(frame.columns) == 2 + len(value_cols) + 1 + len(value_cols)
    element = {
        V.DRY_BULB: "temperature",
        V.DEW_POINT: "dew_point_temperature",
        V.PRESSURE: "station_level_pressure",
        ghcnh.SEA_LEVEL_PRESSURE: "sea_level_pressure",
        ghcnh.ALTIMETER: "altimeter",
        V.WIND_SPEED: "wind_speed",
        V.WIND_DIR: "wind_direction",
        V.PRECIP: "precipitation",
        V.VISIBILITY: "visibility",
        V.CEILING: "ceiling_height",
        V.SNOW_DEPTH: "snow_depth",
    }
    for col, el in element.items():
        assert frame[col + SRC_SUFFIX].tolist() == [r[f"{el}_Source_Code"] for r in rows], col
    assert set(frame[V.DRY_BULB + SRC_SUFFIX]) == {"343", "223"}  # METAR/SPECI vs SYNOP


def test_source_code_is_kept_even_when_the_value_fails_qc():
    data = one_row_psv(temperature_Quality_Code="3", temperature_Source_Code="343")
    frame, qc = parse_psv(data)
    assert np.isnan(frame[V.DRY_BULB].iloc[0])
    assert frame[V.DRY_BULB + SRC_SUFFIX].iloc[0] == "343"
    assert qc[V.DRY_BULB] == 1


def test_sky_source_code_is_that_of_the_winning_element():
    data = one_row_psv(sky_cover_summation_1_Source_Code="343")
    assert parse_psv(data)[0][V.TOTAL_SKY + SRC_SUFFIX].iloc[0] == "343"
    assert parse_psv(data)[0][V.OPAQUE_SKY + SRC_SUFFIX].iloc[0] == "343"


# --- precipitation --------------------------------------------------------------------------


def test_precip_comes_only_from_precipitation_with_period_one(parsed):
    frame = parsed[0]
    assert not any("precipitation" in c for c in frame.columns)
    assert not any("_hour" in c or "minute" in c for c in frame.columns)
    assert frame[ghcnh.PRECIP_PERIOD].dropna().eq(1.0).all()
    assert frame[ghcnh.PRECIP_PERIOD].notna().equals(frame[V.PRECIP].notna())
    # a 3-hour total in the file must not leak into precip_mm
    data = one_row_psv(precipitation="", precipitation_3_hour="9.9", precipitation_6_hour="9.9")
    r = parse_psv(data)[0].iloc[0]
    assert np.isnan(r[V.PRECIP]) and np.isnan(r[ghcnh.PRECIP_PERIOD])


def test_without_precip_requested_there_is_no_period_column():
    frame, _ = parse_psv(fixture_bytes(), frozenset({V.DRY_BULB}))
    assert list(frame.columns) == [
        "obs_time_utc",
        "report_type",
        V.DRY_BULB,
        V.DRY_BULB + SRC_SUFFIX,
    ]


# --- sky cover ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cells", "expected"),
    [
        ({"sky_cover_summation_1": "FEW:02;", "sky_cover_summation_2": "BKN:07;07"}, 8.75),
        ({"sky_cover_summation_1": "CLR:00;"}, 0.0),
        ({"sky_cover_summation_1": "OVC:08;"}, 10.0),
        ({"sky_cover_summation_1": "VV:09;"}, 10.0),
        ({"sky_cover_summation_1": "X:10;"}, np.nan),
        (
            {
                "sky_cover_summation_1": "",
                "sky_cover_layer_1": "FEW:02",
                "sky_cover_layer_2": "SCT:04",
                "sky_cover_layer_3": "FEW:01",
            },
            5.0,
        ),
        ({"sky_cover_summation_1": "", "sky_condition": "06;;02"}, 7.5),
        ({"sky_cover_summation_1": "", "sky_condition": ""}, np.nan),
        ({"sky_cover_summation_1": "SCT:04;", "sky_condition": "08;;"}, 10.0),  # max wins
    ],
)
def test_sky_cover_in_tenths(cells, expected):
    blank = dict.fromkeys(
        [
            *[f"sky_cover_layer_{i}" for i in range(1, 5)],
            *[f"sky_cover_summation_{i}" for i in range(1, 5)],
        ],
        "",
    )
    cells = {**blank, "sky_condition": "", **cells}
    r = parse_psv(one_row_psv(**cells))[0].iloc[0]
    if np.isnan(expected):
        assert np.isnan(r[V.TOTAL_SKY]) and np.isnan(r[V.OPAQUE_SKY])
    else:
        assert r[V.TOTAL_SKY] == expected == r[V.OPAQUE_SKY]


def test_sky_layer_failing_qc_is_ignored_and_counted():
    cells = {f"sky_cover_summation_{i}": "" for i in range(1, 5)}
    cells.update(sky_cover_summation_1="OVC:08;", sky_cover_summation_1_Quality_Code="3")
    frame, qc = parse_psv(one_row_psv(**cells))
    assert np.isnan(frame[V.TOTAL_SKY].iloc[0])
    assert qc[V.TOTAL_SKY] == 1


# --- quality codes (Table 3) ----------------------------------------------------------------


def _fails(quality: str, source: str) -> bool:
    return bool(quality_failed(pd.Series([quality]), pd.Series([source])).iloc[0])


@pytest.mark.parametrize(
    ("quality", "source", "expected"),
    [
        ("5", "343", False),  # passed all checks, NCEI source
        ("1", "223", False),  # 220-series: good
        ("1", "343", False),
        ("0", "343", False),
        ("9", "343", False),
        ("A", "343", False),  # suspect but accepted as good
        ("U", "343", False),
        ("P", "343", False),
        ("2", "343", True),  # suspect
        ("3", "343", True),  # erroneous
        ("6", "343", True),
        ("7", "343", True),
        ("2", "223", True),
        ("3", "223", True),
        ("5", "223", True),  # 220-series: removed
        ("5", "313", False),
        ("s", "343", True),  # lower-case GHCNh check (spike)
        ("c", "313", True),
        ("s", "223", True),
        ("1", "345", True),
        ("0", "345", False),
        ("3", "345", True),
        ("", "343", False),
        ("2;", "343", True),  # multi-field elements: first field
        ("1;", "343", False),
        ("X", "382", True),
        ("N", "382", True),
        ("A", "382", False),  # accumulation: counted apart (test_precip_accumulations)
        ("", "382", False),
        ("q", "382", False),
    ],
)
def test_quality_code_table(quality, source, expected):
    assert _fails(quality, source) is expected


def test_failed_values_are_dropped_and_counted_per_variable():
    data = edit_psv(
        FIX.read_text(),
        {
            0: {"temperature_Quality_Code": "3"},
            1: {"temperature_Quality_Code": "2", "dew_point_temperature_Quality_Code": "s"},
            2: {"wind_speed_Quality_Code": "7"},
        },
    )
    frame, qc = parse_psv(data)
    assert frame[V.DRY_BULB].iloc[:2].isna().all() and frame[V.DRY_BULB].iloc[2] == 2.8
    assert np.isnan(frame[V.DEW_POINT].iloc[1]) and frame[V.DEW_POINT].iloc[0] == -1.7
    assert np.isnan(frame[V.WIND_SPEED].iloc[2])
    assert (qc[V.DRY_BULB], qc[V.DEW_POINT], qc[V.WIND_SPEED]) == (2, 1, 1)


def test_missing_value_with_bad_quality_is_not_counted():
    frame, qc = parse_psv(one_row_psv(snow_depth="", snow_depth_Quality_Code="3"))
    assert qc[V.SNOW_DEPTH] == 0


# --- report types ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("FM15", "FM15"),
        ("FM16", "FM16"),
        ("FM12", "FM12"),
        ("FM-15", "FM15"),
        ("fm15", "FM15"),
        ("FM15-METAR-Aviation-routine-wx", "FM15"),
        ("FM12:FM12-SYNOP-fixed-land-stn", "FM12"),
        ("METAR", "FM15"),
        ("SPECI", "FM16"),
        ("SYNOP", "FM12"),
        ("SOD", "SOD"),
        ("FM94_1", "FM94_1"),
        ("", ""),
    ],
)
def test_report_type_spellings(raw, expected):
    assert normalise_report_type(raw) == expected


def test_report_type_spelling_in_file_is_normalised():
    data = one_row_psv(temperature_Report_Type="FM-15-METAR")
    assert parse_psv(data)[0]["report_type"].iloc[0] == "FM15"


def test_report_type_falls_back_to_another_element():
    data = one_row_psv(temperature_Report_Type="", dew_point_temperature_Report_Type="FM16")
    assert parse_psv(data)[0]["report_type"].iloc[0] == "FM16"


# --- variables argument ---------------------------------------------------------------------


def test_subset_of_variables_only_gets_those_columns():
    frame, _ = parse_psv(fixture_bytes(), frozenset({V.WIND_DIR, V.TOTAL_SKY}))
    assert list(frame.columns) == [
        "obs_time_utc",
        "report_type",
        V.WIND_DIR,
        V.TOTAL_SKY,
        V.WIND_DIR + SRC_SUFFIX,
        V.TOTAL_SKY + SRC_SUFFIX,
    ]
    assert frame[V.WIND_DIR].iloc[4] == 0.0  # calm detected via wind_speed, which is not output


def test_unknown_variable_is_rejected():
    with pytest.raises(ValueError, match="does not provide"):
        GhcnhAdapter(client=client_for(fixture_bytes())).fetch_year(SITE, 2023, frozenset({V.GHI}))


def test_site_without_station_id_is_rejected():
    site = Site(lat=1.0, lon=1.0, elevation_m=0.0, tz_offset_h=0.0, name="x")
    adapter = GhcnhAdapter(client=client_for(fixture_bytes()))
    assert adapter.available_years(site) is None
    with pytest.raises(ValueError, match="station_id"):
        adapter.fetch_year(site, 2023, ALL)


# --- the adapter: download, cache, 404 ------------------------------------------------------


def test_fetch_year_url_meta_and_raw_obs():
    calls: list[str] = []
    adapter = GhcnhAdapter(client=client_for(fixture_bytes(), calls))
    data = adapter.fetch_year(SITE, 2023, ALL)
    assert calls == [
        "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/access/"
        f"by-year/2023/psv/GHCNh_{ORD}_2023.psv"
    ]
    assert calls[0] == psv_url(ORD, 2023)
    assert data.raw_obs is True and data.source == "ghcnh"
    assert data.meta["url"] == calls[0] and data.meta["station_id"] == ORD
    assert data.meta["cache_hit"] is False and data.meta["reports"] == 160
    assert data.meta["retrieved_utc"] and data.meta["warnings"] == []
    assert data.meta["qc_failed"][V.DRY_BULB] == 0
    assert len(data.frame) == 160


def test_adapter_satisfies_the_protocol_and_metadata():
    adapter = GhcnhAdapter(client=client_for(fixture_bytes()))
    assert isinstance(adapter, SourceAdapter)
    assert adapter.name == "ghcnh" and adapter.kind.value == "station"
    assert "10.25921/jp3d-3v19" in adapter.citation
    now = lambda: dt.datetime(2026, 6, 1, tzinfo=dt.UTC)  # noqa: E731
    years = GhcnhAdapter(client=client_for(b""), now=now).available_years(SITE)
    assert years is not None and years[-1] == 2026 and 1950 in years


def test_second_fetch_comes_from_the_cache_without_http(tmp_path):
    cache = RawCache(tmp_path)
    calls: list[str] = []
    first = GhcnhAdapter(client=client_for(fixture_bytes(), calls), cache=cache).fetch_year(
        SITE, 2023, ALL
    )
    assert len(calls) == 1 and first.meta["cache_hit"] is False
    assert cache.years("ghcnh", ORD) == [2023]  # keyed by the GHCN station ID
    side = cache.sidecar("ghcnh", ORD, 2023)
    assert side is not None and side["url"] == psv_url(ORD, 2023)

    def boom(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no HTTP request expected")

    offline = httpx.Client(transport=httpx.MockTransport(boom))
    second = GhcnhAdapter(client=offline, cache=cache).fetch_year(SITE, 2023, ALL)
    assert second.meta["cache_hit"] is True
    assert second.meta["retrieved_utc"] == first.meta["retrieved_utc"]
    pd.testing.assert_frame_equal(second.frame, first.frame)


def _seed(cache: RawCache, year: int, age: dt.timedelta) -> None:
    stamp = (dt.datetime.now(dt.UTC) - age).isoformat(timespec="seconds")
    cache.put("ghcnh", ORD, year, fixture_bytes(), {"url": "seed", "retrieved_utc": stamp})


def test_cache_ttl_follows_d10(tmp_path):
    """Years that ended > 90 days ago are permanent; the current year expires after 24 h."""
    cache = RawCache(tmp_path)
    this_year = dt.datetime.now(dt.UTC).year
    calls: list[str] = []
    adapter = GhcnhAdapter(client=client_for(fixture_bytes(), calls), cache=cache)

    _seed(cache, 2015, dt.timedelta(days=3000))
    assert adapter.fetch_year(SITE, 2015, ALL).meta["cache_hit"] is True  # permanent

    _seed(cache, this_year, dt.timedelta(hours=2))
    assert adapter.fetch_year(SITE, this_year, ALL).meta["cache_hit"] is True
    assert calls == []

    _seed(cache, this_year, dt.timedelta(hours=25))
    assert adapter.fetch_year(SITE, this_year, ALL).meta["cache_hit"] is False
    assert len(calls) == 1


def test_404_gives_empty_typed_frame_and_a_warning(caplog, tmp_path):
    cache = RawCache(tmp_path)
    full = parse_psv(fixture_bytes())[0]
    with caplog.at_level(logging.WARNING, logger="meteoman.sources.ghcnh"):
        data = GhcnhAdapter(client=client_for(404), cache=cache).fetch_year(SITE, 1999, ALL)
    assert data.raw_obs is True and len(data.frame) == 0
    assert data.frame.dtypes.to_dict() == full.dtypes.to_dict()
    assert list(data.frame.columns) == list(full.columns)
    assert str(data.frame["obs_time_utc"].dtype) == "datetime64[ns, UTC]"
    assert data.meta["reports"] == 0 and data.meta["warnings"]
    assert any("404" in r.message for r in caplog.records)
    assert cache.years("ghcnh", ORD) == []  # a missing year is not cached


def test_empty_frame_dtypes_for_a_subset():
    empty = ghcnh.empty_frame(frozenset({V.DRY_BULB}))
    full = parse_psv(fixture_bytes(), frozenset({V.DRY_BULB}))[0]
    assert empty.dtypes.to_dict() == full.dtypes.to_dict()


def test_server_error_raises_ghcnh_error():
    with pytest.raises(GhcnhError, match="HTTP 503"):
        GhcnhAdapter(client=client_for(503)).fetch_year(SITE, 2023, ALL)


def test_network_failure_raises_ghcnh_error():
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    adapter = GhcnhAdapter(client=httpx.Client(transport=httpx.MockTransport(down)))
    with pytest.raises(GhcnhError, match="failed"):
        adapter.fetch_year(SITE, 2023, ALL)


# --- regularise (T14) -----------------------------------------------------------------------


def _drop_source_codes(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.drop(columns=[c for c in frame.columns if c.endswith(SRC_SUFFIX)])


def test_frame_without_source_codes_passes_regularise_unchanged(parsed):
    frame = _drop_source_codes(parsed[0])
    before = frame.copy(deep=True)
    grid = pd.date_range("2023-01-01T01:00:00Z", "2023-01-04T00:00:00Z", freq="1h")
    result = regularise(frame, grid)
    pd.testing.assert_frame_equal(frame, before)  # input untouched, accepted as is
    assert result.duplicates_dropped == 1  # the verbatim SPECI copy
    assert result.multi_report_hours > 0
    values, flags = result.data.values, result.data.flags
    assert len(values) == 72
    assert ghcnh.PRECIP_PERIOD not in values.columns
    # 01:00 takes the 00:51 METAR
    assert values.loc["2023-01-01T01:00:00Z", V.DRY_BULB] == 2.2
    assert values.loc["2023-01-01T01:00:00Z", V.PRESSURE] == pytest.approx(98780.0)
    # 07:00 window holds METAR 06:51 and SYNOP 06:00 is outside; 06:51 is closest
    assert values.loc["2023-01-01T07:00:00Z", V.DRY_BULB] == 2.8
    # 09:00: precipitation is the closest FM15 hourly total (08:51 = 2.0 mm), not the 09:06 SPECI
    assert values.loc["2023-01-01T09:00:00Z", V.PRECIP] == 2.0
    assert flags.loc["2023-01-01T09:00:00Z", V.PRECIP] == Flag.OBSERVED


def test_regularise_rejects_the_frame_with_source_code_columns(parsed):
    grid = pd.date_range("2023-01-01T01:00:00Z", periods=3, freq="1h")
    with pytest.raises(ValueError, match="numeric"):
        regularise(parsed[0], grid)


def test_empty_year_passes_regularise_as_all_missing():
    data = GhcnhAdapter(client=client_for(404)).fetch_year(SITE, 1999, ALL)
    grid = pd.date_range("1999-01-01T01:00:00Z", periods=24, freq="1h")
    result = regularise(_drop_source_codes(data.frame), grid)
    assert (result.data.flags.to_numpy() == Flag.MISSING).all()


# --- round 1: cache, accumulations, sky max, okta code 2, retries, calm provenance ----------


def _no_sleep(waits: list[float] | None = None):
    def sleep(seconds: float) -> None:
        if waits is not None:
            waits.append(seconds)

    return sleep


def _sequence_client(responses: list[httpx.Response], calls: list[str] | None = None):
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(str(request.url))
        return queue.pop(0)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_html_200_is_not_cached_and_the_next_call_recovers(tmp_path):
    cache = RawCache(tmp_path)
    html = httpx.Response(200, content=b"<html><body>Maintenance</body></html>")
    ok = httpx.Response(200, content=fixture_bytes())
    adapter = GhcnhAdapter(client=_sequence_client([html, ok]), cache=cache, sleep=_no_sleep())
    with pytest.raises(GhcnhFormatError):
        adapter.fetch_year(SITE, 2020, ALL)
    assert cache.years("ghcnh", ORD) == []
    data = adapter.fetch_year(SITE, 2020, ALL)
    assert len(data.frame) == 160 and data.meta["cache_hit"] is False
    assert cache.get("ghcnh", ORD, 2020, None) == fixture_bytes()


def test_unparsable_cache_entry_is_refetched_and_replaced(tmp_path):
    cache = RawCache(tmp_path)
    stamp = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    cache.put("ghcnh", ORD, 2015, b"<html>oops</html>", {"url": "x", "retrieved_utc": stamp})
    calls: list[str] = []
    adapter = GhcnhAdapter(client=client_for(fixture_bytes(), calls), cache=cache)
    data = adapter.fetch_year(SITE, 2015, ALL)
    assert len(calls) == 1 and data.meta["cache_hit"] is False and len(data.frame) == 160
    assert cache.get("ghcnh", ORD, 2015, None) == fixture_bytes()
    assert adapter.fetch_year(SITE, 2015, ALL).meta["cache_hit"] is True


def test_bad_cache_entry_stays_when_the_refetch_is_also_unparsable(tmp_path):
    cache = RawCache(tmp_path)
    stamp = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    cache.put("ghcnh", ORD, 2015, b"bad-old", {"url": "x", "retrieved_utc": stamp})
    adapter = GhcnhAdapter(client=client_for(b"<html>still down</html>"), cache=cache)
    with pytest.raises(GhcnhFormatError):
        adapter.fetch_year(SITE, 2015, ALL)
    assert cache.get("ghcnh", ORD, 2015, None) == b"bad-old"


@pytest.mark.parametrize(
    ("source", "mcode", "quality", "dropped"),
    [
        *[(s, "4", "1", True) for s in ("220", "221", "222", "223", "347", "348")],
        *[(s, "2", "1", False) for s in ("220", "223", "347", "348")],
        ("382", "1", "", False),
        ("382", "3", "", True),
        ("382", "24", "", True),
        ("382", "1", "A", True),  # QC A: an accumulation, not a QC failure
        ("382", "1", "X", False),  # a real QC failure stays one (NaN, counted in qc_failed)
    ],
)
def test_precip_accumulations(source, mcode, quality, dropped):
    data = one_row_psv(
        precipitation="2.5",
        precipitation_Source_Code=source,
        precipitation_Measurement_Code=mcode,
        precipitation_Quality_Code=quality,
    )
    frame, counts = parse_psv(data)
    r = frame.iloc[0]
    failed_qc = quality == "X"
    if dropped or failed_qc:
        assert np.isnan(r[V.PRECIP]) and np.isnan(r[ghcnh.PRECIP_PERIOD])
    else:
        assert r[V.PRECIP] == 2.5 and r[ghcnh.PRECIP_PERIOD] == 1.0
    assert counts[ghcnh.ACCUMULATIONS_KEY] == int(dropped)
    assert counts[V.PRECIP] == int(failed_qc)


def test_accumulations_reach_meta_and_not_qc_failed():
    data = one_row_psv(
        precipitation="9.0",
        precipitation_Source_Code="223",
        precipitation_Measurement_Code="4",
        precipitation_Quality_Code="1",
    )
    out = GhcnhAdapter(client=client_for(data)).fetch_year(SITE, 2023, ALL)
    assert out.meta["precip_accumulations_dropped"] == 1
    assert ghcnh.ACCUMULATIONS_KEY not in out.meta["qc_failed"]
    assert np.isnan(out.frame[V.PRECIP].iloc[0])


def test_sky_total_is_the_max_with_the_winning_source_code():
    blank = {f"sky_cover_{k}_{i}": "" for k in ("layer", "summation") for i in range(1, 5)}
    cells = {
        **blank,
        "sky_cover_layer_1": "FEW:02",
        "sky_cover_layer_1_Source_Code": "313",
        "sky_cover_layer_2": "SCT:04",
        "sky_cover_layer_2_Source_Code": "314",
        "sky_condition": "08;;",
        "sky_condition_Source_Code": "345",
    }
    r = parse_psv(one_row_psv(**cells))[0].iloc[0]
    assert r[V.TOTAL_SKY] == 10.0 == r[V.OPAQUE_SKY]
    assert r[V.TOTAL_SKY + SRC_SUFFIX] == "345"
    cells["sky_condition"] = "02;;"  # now the SCT layer wins
    r = parse_psv(one_row_psv(**cells))[0].iloc[0]
    assert r[V.TOTAL_SKY] == 5.0 and r[V.TOTAL_SKY + SRC_SUFFIX] == "314"


@pytest.mark.parametrize(
    ("cell", "expected"),
    [(";06", 7.5), ("FEW:02;01", 1.25), ("FEW:02;", 2.5), ("BKN:07;07", 8.75), ("FEW:02", 2.5)],
)
def test_summation_okta_code_2_wins_over_code_1(cell, expected):
    blank = {f"sky_cover_{k}_{i}": "" for k in ("layer", "summation") for i in range(1, 5)}
    r = parse_psv(one_row_psv(**{**blank, "sky_condition": "", "sky_cover_summation_1": cell}))[
        0
    ].iloc[0]
    assert r[V.TOTAL_SKY] == expected


def test_summations_with_no_semicolon_anywhere_do_not_crash():
    blank = {f"sky_cover_summation_{i}": "" for i in range(1, 4)}
    r = parse_psv(one_row_psv(**{**blank, "sky_condition": "", "sky_cover_layer_1": "BKN:06"}))[
        0
    ].iloc[0]
    assert r[V.TOTAL_SKY] == 7.5


def test_retries_503_503_200_then_succeeds_with_backoff():
    waits: list[float] = []
    calls: list[str] = []
    client = _sequence_client(
        [httpx.Response(503), httpx.Response(503), httpx.Response(200, content=fixture_bytes())],
        calls,
    )
    data = GhcnhAdapter(client=client, sleep=_no_sleep(waits)).fetch_year(SITE, 2023, ALL)
    assert len(calls) == 3 and len(data.frame) == 160
    assert waits == [2.0, 4.0]


@pytest.mark.parametrize("status", [500, 503, 429])
def test_three_failures_raise_ghcnh_error(status):
    calls: list[str] = []
    client = _sequence_client([httpx.Response(status)] * 3, calls)
    with pytest.raises(GhcnhError, match=f"HTTP {status}"):
        GhcnhAdapter(client=client, sleep=_no_sleep()).fetch_year(SITE, 2023, ALL)
    assert len(calls) == 3


def test_transport_error_is_retried_then_recovers():
    state = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        state["n"] += 1
        if state["n"] == 1:
            raise httpx.ConnectError("reset")
        return httpx.Response(200, content=fixture_bytes())

    adapter = GhcnhAdapter(
        client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=_no_sleep()
    )
    assert len(adapter.fetch_year(SITE, 2023, ALL).frame) == 160 and state["n"] == 2


@pytest.mark.parametrize("status", [400, 401, 403, 410])
def test_other_4xx_raises_at_once(status):
    calls: list[str] = []
    client = _sequence_client([httpx.Response(status)] * 3, calls)
    with pytest.raises(GhcnhError, match=f"HTTP {status}"):
        GhcnhAdapter(client=client, sleep=_no_sleep()).fetch_year(SITE, 2023, ALL)
    assert len(calls) == 1


def test_404_is_not_retried():
    calls: list[str] = []
    client = _sequence_client([httpx.Response(404)] * 3, calls)
    data = GhcnhAdapter(client=client, sleep=_no_sleep()).fetch_year(SITE, 1950, ALL)
    assert len(calls) == 1 and len(data.frame) == 0


def test_the_client_the_adapter_creates_is_closed(monkeypatch):
    made: list[httpx.Client] = []
    real = httpx.Client

    def factory(*args, **kwargs):
        c = real(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"x")))
        made.append(c)
        return c

    monkeypatch.setattr(ghcnh.httpx, "Client", factory)
    assert GhcnhAdapter()._download("https://example.invalid/x") == b"x"
    assert len(made) == 1 and made[0].is_closed


def test_an_injected_client_is_left_open():
    client = client_for(fixture_bytes())
    GhcnhAdapter(client=client).fetch_year(SITE, 2023, ALL)
    assert not client.is_closed


def test_calm_direction_takes_the_wind_speed_source_code():
    data = one_row_psv(
        wind_speed="0.0",
        wind_speed_Source_Code="313",
        wind_direction="",
        wind_direction_Source_Code="999",
    )
    r = parse_psv(data)[0].iloc[0]
    assert r[V.WIND_DIR] == 0.0 and r[V.WIND_DIR + SRC_SUFFIX] == "313"
    # a reported direction keeps its own source code
    data = one_row_psv(
        wind_speed="3.0",
        wind_speed_Source_Code="313",
        wind_direction="180",
        wind_direction_Source_Code="314",
    )
    r = parse_psv(data)[0].iloc[0]
    assert r[V.WIND_DIR] == 180.0 and r[V.WIND_DIR + SRC_SUFFIX] == "314"


def test_calm_direction_provenance_without_wind_speed_requested():
    data = one_row_psv(wind_speed="0.0", wind_speed_Source_Code="313", wind_direction="")
    r = parse_psv(data, frozenset({V.WIND_DIR}))[0].iloc[0]
    assert r[V.WIND_DIR] == 0.0 and r[V.WIND_DIR + SRC_SUFFIX] == "313"
