"""Station catalog (T10): fixture-based tests on a trimmed real list + inventory (49 stations)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import httpx
import pytest

from meteoman.core.cache import RawCache
from meteoman.stations import Catalog, StationCatalogError
from meteoman.stations import catalog as cat

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "ghcnh"
ORD = "USW00094846"  # Chicago O'Hare, 41.9603 N, 87.9317 W
MDW = "USW00014819"  # Chicago Midway, 41.7842 N, 87.7553 W


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return Catalog.from_text(
        (FIX / "station-list.csv").read_text(), (FIX / "inventory.txt").read_text().splitlines()
    )


def test_fixture_size_and_fields(catalog):
    assert len(catalog) == 49
    s = catalog.get(ORD)
    assert (s.name, s.state, s.country, s.iso_code) == ("CHICAGO OHARE INTL AP", "IL", "US", "US")
    assert (s.wmo_id, s.icao, s.elevation_m) == ("72530", "KORD", 204.8)
    assert s.por_start == 1946 and s.por_end is not None and s.por_end >= 2024


def test_country_is_id_prefix_and_elevation_sentinel_is_none(catalog):
    assert catalog.get("SPM00008222").country == "SP"
    assert catalog.get("SPM00008222").iso_code == "ES"
    assert catalog.get("CAN0220B6Q3").elevation_m is None  # -999.9 in the list


def test_get_unknown_raises(catalog):
    with pytest.raises(KeyError, match="NOPE"):
        catalog.get("NOPE")


# ---- search -----------------------------------------------------------------------------
def test_search_exact_id_first(catalog):
    assert [s.id for s in catalog.search(ORD)] == [ORD]
    assert catalog.search(ORD.lower())[0].id == ORD  # case-insensitive


def test_search_icao_and_wmo(catalog):
    assert [s.id for s in catalog.search("KORD")] == [ORD]
    assert [s.id for s in catalog.search("72530")] == [ORD]


def test_search_name_prefix_before_word_and_substring(catalog):
    hits = catalog.search("chicago", limit=50)
    names = [s.name for s in hits]
    prefix = [n.startswith("CHICAGO") for n in names]
    assert any(prefix) and any(not p for p in prefix)
    assert prefix == sorted(prefix, reverse=True)  # every name-prefix hit precedes the others
    assert "PORT CHICAGO" in names  # word match still found, after the prefix matches

    madrid = [s.name for s in catalog.search("madrid", limit=50)]
    assert madrid[-1] == "VALMADRID"  # substring only: last
    assert madrid.index("MADRIDEJOS") < len(madrid) - 1


def test_search_id_beats_name_prefix(catalog):
    # the id of ASN00023000 is an exact match even though other names contain the text
    assert catalog.search("ASN00023000")[0].id == "ASN00023000"


def test_search_country_limit_and_empty(catalog):
    au = catalog.search("AU", limit=100)
    assert {"ASN00023034", "ASN00012038"} <= {s.id for s in au}
    assert len(catalog.search("chicago", limit=3)) == 3
    assert catalog.search("") == [] and catalog.search("   ") == []
    assert catalog.search("chicago", limit=0) == []
    assert catalog.search("zzzzzz") == []


# ---- nearby -----------------------------------------------------------------------------
def _cosine_law_km(lat1, lon1, lat2, lon2):  # independent of the module's haversine
    p1, p2 = math.radians(lat1), math.radians(lat2)
    d = math.acos(
        math.sin(p1) * math.sin(p2)
        + math.cos(p1) * math.cos(p2) * math.cos(math.radians(lon2 - lon1))
    )
    return 6371.0088 * d


def test_nearby_order_and_radius(catalog):
    s = catalog.get(ORD)
    hits = catalog.nearby(s.lat, s.lon, 30.0, limit=20)
    dists = [h.distance_km for h in hits]
    assert hits[0].station.id == ORD and dists[0] == pytest.approx(0.0, abs=1e-6)
    assert dists == sorted(dists)
    assert all(d <= 30.0 for d in dists)
    ids = [h.station.id for h in hits]
    assert MDW in ids and "USW00094866" in ids  # Midway 24.4 km, Meigs 28.1 km
    assert "USW00094892" in ids  # DuPage 27.4 km
    # everything in the catalog within 30 km is returned: compare with a brute-force scan
    brute = {
        st.id
        for st in catalog._stations.values()
        if _cosine_law_km(s.lat, s.lon, st.lat, st.lon) <= 30.0
    }
    assert set(ids) == brute


def test_nearby_distance_value_and_radius_cut(catalog):
    s, m = catalog.get(ORD), catalog.get(MDW)
    d = _cosine_law_km(s.lat, s.lon, m.lat, m.lon)
    assert 24.0 < d < 25.0
    got = {h.station.id: h.distance_km for h in catalog.nearby(s.lat, s.lon, 30.0, 20)}
    assert got[MDW] == pytest.approx(d, abs=0.01)
    inside = {h.station.id for h in catalog.nearby(s.lat, s.lon, d + 0.01, 20)}
    outside = {h.station.id for h in catalog.nearby(s.lat, s.lon, d - 0.01, 20)}
    assert MDW in inside and MDW not in outside


def test_nearby_limit_and_edges(catalog):
    s = catalog.get(ORD)
    assert [h.station.id for h in catalog.nearby(s.lat, s.lon, 30.0, limit=2)][0] == ORD
    assert len(catalog.nearby(s.lat, s.lon, 30.0, limit=2)) == 2
    assert catalog.nearby(0.0, -30.0, 100.0) == []  # mid-Atlantic
    assert catalog.nearby(s.lat, s.lon, -1.0) == []
    with pytest.raises(ValueError):
        catalog.nearby(91.0, 0.0, 10.0)


def test_nearby_across_antimeridian_and_poles():
    rows = (
        "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME\n"
        "AAA,0.0,179.9,1,,EAST\nBBB,0.0,-179.9,1,,WEST\n"
    )
    c = Catalog.from_text(rows, [])
    hits = c.nearby(0.0, 180.0, 50.0)
    assert {h.station.id for h in hits} == {"AAA", "BBB"}
    assert all(h.distance_km == pytest.approx(11.12, abs=0.05) for h in hits)


# ---- completeness -----------------------------------------------------------------------
def test_completeness_hand_checked_partial_year(catalog):
    # USW00094866 (Meigs) 1970 inventory: 558 504 558 541 558 540 5 0 0 0 0 0
    # all below the hours of their month (744 672 744 720 744 720 744), so nothing is capped:
    # 558+504+558+541+558+540+5 = 3264 h of 8760 (1970 is not a leap year).
    assert catalog.completeness("USW00094866", 1970) == pytest.approx(3264 / 8760)
    assert catalog.years("USW00094866")[1970] == pytest.approx(3264 / 8760)


def test_completeness_caps_each_month_and_uses_leap_hours(catalog):
    # USW00094846 2024 (leap): counts 1492 1047 1177 1152 1143 1114 1118 1075 1023 1029 1211 1270
    # every month exceeds its hours (744 696 744 720 744 720 744 744 720 744 720 744), so the
    # capped sum is 8784 = the hours of a leap year: completeness exactly 1.
    assert catalog.completeness(ORD, 2024) == 1.0


def test_completeness_missing_year_or_station_is_zero(catalog):
    assert catalog.completeness(ORD, 1800) == 0.0
    assert catalog.completeness("NOPE", 2020) == 0.0


def test_por_follows_years_with_observations():
    rows = "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME\nAAA,1,1,1,,A\nBBB,2,2,1,,B\n"
    inv = [
        "GHCNh_ID YEAR JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC",
        "AAA 2000 0 0 0 0 0 0 0 0 0 0 0 0",
        "AAA 2001 1 0 0 0 0 0 0 0 0 0 0 0",
        "AAA 2005 5 0 0 0 0 0 0 0 0 0 0 0",
    ]
    c = Catalog.from_text(rows, inv)
    assert (c.get("AAA").por_start, c.get("AAA").por_end) == (2001, 2005)
    assert (c.get("BBB").por_start, c.get("BBB").por_end) == (None, None)


def test_malformed_inventory_and_list_raise():
    with pytest.raises(StationCatalogError):
        cat.reduce_inventory(["AAA 2000 1 2 3"])
    with pytest.raises(StationCatalogError):
        cat.reduce_inventory(["AAA 2000 " + " ".join(["x"] * 12)])
    with pytest.raises(StationCatalogError):
        cat.parse_station_list("ID,LAT\n1,2\n")


def test_short_list_row_raises_naming_the_row():
    text = "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME\nAAA,1,2,3,,A\nBBB,1,2\n"
    with pytest.raises(StationCatalogError, match=r"row 3.*BBB"):
        Catalog.from_text(text, [])


def test_list_row_without_name_raises_naming_the_row():
    text = "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME\nAAA,1,2,3,,  \n"
    with pytest.raises(StationCatalogError, match=r"row 2.*NAME.*AAA"):
        Catalog.from_text(text, [])


@pytest.mark.parametrize(
    "bad", ["BBB,1998,10\n", "BBB,1998,10,0.5,extra\n", "BBB,year,10,0.5\n", "BBB,1998,10,x\n"]
)
def test_malformed_summary_row_raises_naming_the_row(bad):
    text = "id,year,observed_h,completeness\nAAA,2000,5,0.1\n" + bad
    with pytest.raises(StationCatalogError, match=r"row 3.*BBB"):
        cat.summary_from_csv(text)


def test_list_rows_without_coordinates_are_skipped():
    text = (
        "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME\nAAA,,,1,,A\nBBB,95,0,1,,B\nCCC,1,2,,,C\n"
    )
    c = Catalog.from_text(text, [])
    assert len(c) == 1 and c.get("CCC").elevation_m is None


def test_summary_csv_round_trip(catalog):
    inv = (FIX / "inventory.txt").read_text().splitlines()
    summary = cat.reduce_inventory(inv)
    assert cat.summary_from_csv(cat.summary_to_csv(summary)).keys() == summary.keys()
    with pytest.raises(StationCatalogError):
        cat.summary_from_csv("a,b\n")


# ---- download and cache -----------------------------------------------------------------
def _mock(requests: list[str], status: int = 200) -> httpx.Client:
    list_text = (FIX / "station-list.csv").read_text()
    inv_text = (FIX / "inventory.txt").read_text()

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        if status != 200:
            return httpx.Response(status)
        body = list_text if str(request.url).endswith(".csv") else inv_text
        return httpx.Response(200, text=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_load_downloads_once_then_uses_cache(tmp_path):
    cache = RawCache(tmp_path)
    requests: list[str] = []
    with _mock(requests) as client:
        first = Catalog.load(cache, client)
        assert sorted(requests) == [cat.INVENTORY_URL, cat.STATION_LIST_URL]
        assert len(first) == 49
        assert first.completeness(ORD, 2024) == 1.0

        requests.clear()
        second = Catalog.load(cache, client)
        assert requests == []  # no HTTP request: served from the cache
        assert len(second) == 49 and second.completeness("USW00094866", 1970) == pytest.approx(
            3264 / 8760
        )
    side = cache.sidecar(cat.CACHE_SOURCE, cat.KEY_SUMMARY, cat.CACHE_SLOT)
    assert side["url"] == cat.INVENTORY_URL


def test_load_refetches_after_ttl(tmp_path):
    cache = RawCache(tmp_path)
    requests: list[str] = []
    with _mock(requests) as client:
        Catalog.load(cache, client)
        requests.clear()
        # an entry older than the 30-day TTL is a miss
        for key in (cat.KEY_LIST, cat.KEY_SUMMARY):
            meta_path = tmp_path / cat.CACHE_SOURCE / key / f"{cat.CACHE_SLOT}.json"
            meta = json.loads(meta_path.read_text())
            meta["retrieved_utc"] = "2020-01-01T00:00:00+00:00"
            meta_path.write_text(json.dumps(meta))
        Catalog.load(cache, client)
        assert len(requests) == 2


def test_load_http_error_raises_and_caches_nothing(tmp_path):
    cache = RawCache(tmp_path)
    requests: list[str] = []
    with _mock(requests, status=503) as client:
        with pytest.raises(StationCatalogError, match="503"):
            Catalog.load(cache, client)
    assert cache.keys(cat.CACHE_SOURCE) == []


def test_load_network_error_is_wrapped(tmp_path):
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    with httpx.Client(transport=httpx.MockTransport(boom)) as client:
        with pytest.raises(StationCatalogError, match="down"):
            Catalog.load(RawCache(tmp_path), client)


# ---- ranking: a synthetic catalog where only the rank decides each adjacent pair ---------
_HDR = "GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,WMO_ID,ICAO,ISO_CODE\n"


def _synthetic(stations: list[tuple], years: dict[str, int] | None = None) -> Catalog:
    """``stations``: (id, name, wmo, icao, iso). ``years``: {id: record length from 2000}."""
    rows = "".join(f"{i},10,10,1,,{n},{w},{c},{o}\n" for i, n, w, c, o in stations)
    inv = [
        f"{sid} {y} " + " ".join(["744"] * 12)
        for sid, n in (years or {}).items()
        for y in range(2000, 2000 + n)
    ]
    return Catalog.from_text(_HDR + rows, inv)


def test_rank_orders_every_adjacent_pair():
    # Query "abc". Lower ranks get LONGER records, so the tie-break works against the rank
    # order: only the rank can put them in the expected order.
    stations = [
        ("R6ISO", "ZZ SIX", "", "", "ABC"),
        ("R5SUB", "SOUTHABC", "", "", ""),
        ("ABC0000004", "ZZ FOUR", "", "", ""),  # ID prefix (rank 4)
        ("R3WORD", "NORTH ABCD", "", "", ""),
        ("R2NAME", "ABCDEF TOWN", "", "", ""),
        ("R1ICAO", "ZZ ONE", "", "ABC", ""),
        ("ABC", "ZZ ZERO", "", "", ""),
    ]
    c = _synthetic(stations, {s[0]: n for s, n in zip(stations, range(30, 0, -4), strict=False)})
    assert [s.id for s in c.search("abc")] == [
        "ABC",
        "R1ICAO",
        "R2NAME",
        "R3WORD",
        "ABC0000004",
        "R5SUB",
        "R6ISO",
    ]


def test_rank_wmo_equals_icao_rank():
    c = _synthetic([("W1", "ZZ", "72530", "", ""), ("N1", "72530 STATION", "", "", "")], {"N1": 20})
    assert [s.id for s in c.search("72530")] == ["W1", "N1"]


def test_rank_icao_beats_name_word_of_another_station():
    # the live "KRIC" case: Richmond's ICAO is KRIC, another station's name starts with KRIC
    c = _synthetic(
        [
            ("USW00000001", "RICHMOND INTL", "", "KRIC", ""),
            ("USW00000002", "KRIC FIELD", "", "", ""),
        ],
        {"USW00000002": 25, "USW00000001": 3},
    )
    assert [s.id for s in c.search("kric")] == ["USW00000001", "USW00000002"]


def test_rank_ties_longer_record_first_then_id():
    c = _synthetic(
        [(i, "TIE POINT", "", "", "") for i in ("T3", "T1", "T2", "T4")],
        {"T3": 5, "T1": 5, "T2": 10},  # T4 has no record
    )
    assert [s.id for s in c.search("tie")] == ["T2", "T1", "T3", "T4"]


def test_name_match_precedes_canadian_id_prefix():
    # "can": CANBERRA (name prefix) before the CAN... IDs (ID prefix) with longer records
    c = _synthetic(
        [
            ("CAN00000001", "WINNIPEG", "", "", ""),
            ("CAN00000002", "TORONTO", "", "", ""),
            ("ASM00094926", "CANBERRA AIRPORT", "", "", ""),
        ],
        {"CAN00000001": 30, "CAN00000002": 20},
    )
    assert [s.id for s in c.search("can")] == ["ASM00094926", "CAN00000001", "CAN00000002"]
