"""T10 round 1 tester checks: D21 year, tzdata source, ranking order, malformed rows."""

from __future__ import annotations

import warnings
import zoneinfo
from datetime import UTC, datetime

import pytest

from meteoman.stations import Catalog, StationCatalogError
from meteoman.stations import timezone as tz

ASUNCION = (-25.28, -57.63)
HEADER = "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,ISO_CODE,WMO_ID,ICAO\n"


def _catalog(rows: list[str]) -> Catalog:
    return Catalog.from_text(HEADER + "\n".join(rows) + "\n", [])


# ---- items 1-3: D21 ---------------------------------------------------------------------
def test_asuncion_offset_depends_on_year():
    assert tz.standard_offset_h(*ASUNCION, year=2026) == -3.0
    assert tz.standard_offset_h(*ASUNCION, year=2024) == -4.0


def test_default_year_is_current_utc_year_and_year_is_keyword_only():
    assert tz.standard_offset_h(*ASUNCION) == tz.standard_offset_h(
        *ASUNCION, year=datetime.now(UTC).year
    )
    with pytest.raises(TypeError):
        tz.standard_offset_h(*ASUNCION, 2026)  # type: ignore[misc]


@pytest.mark.parametrize(
    ("lat", "lon", "expected"),
    [
        (41.96, -87.93, -6.0),
        (40.42, -3.70, 1.0),
        (19.08, 72.88, 5.5),
        (27.71, 85.32, 5.75),
        (-34.93, 138.60, 9.5),
    ],
)
def test_existing_cities_unchanged(lat, lon, expected):
    assert tz.standard_offset_h(lat, lon) == expected


def test_zone_comes_from_tzdata_even_with_empty_host_tzpath(monkeypatch):
    monkeypatch.setattr(zoneinfo, "TZPATH", ())
    tz._zone.cache_clear()
    try:
        assert tz.standard_offset_h(*ASUNCION, year=2026) == -3.0
        zone = tz._zone("America/Asuncion")
        assert zone.key == "America/Asuncion"
    finally:
        tz._zone.cache_clear()


def test_zone_is_cached():
    tz._zone.cache_clear()
    assert tz._zone("Europe/Madrid") is tz._zone("Europe/Madrid")


def test_zone_loaded_from_tzdata_not_host(monkeypatch):
    """A host zoneinfo that would give a wrong answer must not matter."""
    real = zoneinfo.ZoneInfo
    # Only from_file exists on the stand-in: ZoneInfo(name) (host lookup) would raise.
    monkeypatch.setattr(tz, "ZoneInfo", type("Z", (), {"from_file": staticmethod(real.from_file)}))
    tz._zone.cache_clear()
    try:
        assert tz.standard_offset_h(*ASUNCION, year=2024) == -4.0
    finally:
        tz._zone.cache_clear()


def test_ocean_falls_back_with_warning():
    with pytest.warns(tz.OceanTimeZoneWarning):
        assert tz.standard_offset_h(0.0, -30.0) == -2.0


def test_no_warning_on_land():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        tz.standard_offset_h(41.96, -87.93)


# ---- items 4-5: ranking -----------------------------------------------------------------
def _first(cat: Catalog, q: str) -> list[str]:
    return [s.id for s in cat.search(q, limit=50)]


def test_can_prefers_name_prefix_over_canadian_id_prefix():
    cat = _catalog(["CAM00001,1,2,3,,CANBERRA AIRPORT", "CA000AAA,1,2,3,,OTTAWA"])
    assert _first(cat, "can")[0] == "CAM00001"


def test_every_adjacent_rank_pair():
    rows = [
        # rank 6: ISO only (needle "zz")
        "R6,1,2,3,,NOTHING HERE,ZZ,,",
        # rank 5: substring of a word
        "R5,1,2,3,,XXZZYY,,,",
        # rank 4: ID prefix only
        "ZZ0000004,1,2,3,,NOTHING,,,",
        # rank 3: word prefix
        "R3,1,2,3,,AAA ZZWORD,,,",
        # rank 2: name prefix
        "R2,1,2,3,,ZZNAME,,,",
        # rank 1: ICAO equals needle (name does not match)
        "R1,1,2,3,,NOTHING,,,ZZ",
        # rank 0: exact ID
        "ZZ,1,2,3,,NOTHING,,,",
    ]
    assert _first(_catalog(rows), "zz") == ["ZZ", "R1", "R2", "R3", "ZZ0000004", "R5", "R6"]


def test_icao_equal_to_name_word_beats_word_match():
    # KRIC is the ICAO of one station and a word in another's name.
    cat = _catalog(["WORD1,1,2,3,,AAA KRIC FIELD,,,", "ICAO1,1,2,3,,OTHER,,,KRIC"])
    assert _first(cat, "kric") == ["ICAO1", "WORD1"]


def test_wmo_matches_at_rank_one():
    cat = _catalog(["W1,1,2,3,,12345 SOMETHING,,,", "W2,1,2,3,,OTHER,,12345,"])
    assert _first(cat, "12345") == ["W2", "W1"]


def test_tie_break_longest_record_first_then_id():
    text = HEADER + "B,1,2,3,,SAME,,,\nA,1,2,3,,SAME,,,\nC,1,2,3,,SAME,,,\n"
    from meteoman.stations import catalog as cat_mod

    summary = {"A": {2000: (5, 0.1), 2001: (5, 0.1)}, "B": {2000: (5, 0.1)}}
    cat = Catalog(cat_mod.parse_station_list(text), summary)
    assert _first(cat, "same") == ["A", "B", "C"]


# ---- item 7: malformed rows ----------------------------------------------------------------
def test_short_list_row_raises_naming_row():
    with pytest.raises(StationCatalogError, match=r"row 3.*BBB"):
        _catalog(["AAA,1,2,3,,A,,,", "BBB,1,2"])


def test_empty_name_raises_naming_row():
    with pytest.raises(StationCatalogError, match=r"row 2.*AAA"):
        _catalog(["AAA,1,2,3,,   ,,,"])


@pytest.mark.parametrize("bad", ["BBB,1998,10", "BBB,1998,10,0.5,extra", "BBB,y,10,0.5"])
def test_bad_summary_row_raises_naming_row(bad):
    from meteoman.stations import catalog as cat_mod

    text = "id,year,observed_h,completeness\nAAA,2000,5,0.1\n" + bad + "\n"
    with pytest.raises(StationCatalogError, match=r"row 3.*BBB"):
        cat_mod.summary_from_csv(text)


def test_bad_coordinates_still_skipped():
    cat = _catalog(["AAA,,2,3,,A,,,", "BBB,95,2,3,,B,,,", "CCC,1,2,3,,C,,,"])
    assert len(cat) == 1
