"""Tester cases for T10: independent checks of the acceptance criteria (behaviour only)."""

from __future__ import annotations

import calendar
import math
import warnings
from pathlib import Path

import httpx
import pytest

from meteoman.core.cache import RawCache
from meteoman.stations import Catalog
from meteoman.stations.timezone import OceanTimeZoneWarning, standard_offset_h

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "ghcnh"


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.from_text(
        (FIX / "station-list.csv").read_text(), (FIX / "inventory.txt").read_text().splitlines()
    )


def _inventory() -> dict[tuple[str, int], list[int]]:
    out = {}
    for line in (FIX / "inventory.txt").read_text().splitlines()[1:]:
        p = line.split()
        if len(p) == 14:
            out[(p[0], int(p[1]))] = [int(x) for x in p[2:]]
    return out


def _expected_completeness(sid: str, year: int) -> float:
    counts = _inventory()[(sid, year)]
    cap = [calendar.monthrange(year, m)[1] * 24 for m in range(1, 13)]
    total = 8784 if calendar.isleap(year) else 8760
    return sum(min(c, h) for c, h in zip(counts, cap, strict=True)) / total


def test_fixture_is_trimmed():
    n = len((FIX / "station-list.csv").read_text().splitlines()) - 1
    assert 40 <= n <= 60
    assert (FIX / "inventory.txt").stat().st_size < 200_000


def test_search_exact_id_ranks_first_even_with_other_matches(cat):
    for s in cat.search("USW00094846", limit=50)[:1]:
        assert s.id == "USW00094846"
    # an ID prefix lists the exact station first among prefix matches
    hits = cat.search("USW000948", limit=50)
    assert hits and all(h.id.startswith("USW000948") for h in hits[:1])


def test_search_name_prefix_precedes_non_prefix(cat):
    for q in ("chicago", "madrid"):
        names = [s.name.casefold() for s in cat.search(q, limit=50)]
        assert names
        flags = [n.startswith(q) for n in names]
        assert flags == sorted(flags, reverse=True)  # prefix matches form a leading block


def test_search_no_match_and_limit(cat):
    assert cat.search("zzzzqqqq") == []
    assert len(cat.search("a", limit=3)) <= 3


def test_nearby_matches_independent_great_circle_scan(cat):
    lat0, lon0, radius = 41.9603, -87.9317, 60.0

    def gc(s):
        p1, p2 = math.radians(lat0), math.radians(s.lat)
        a = (
            math.sin((p2 - p1) / 2) ** 2
            + math.cos(p1) * math.cos(p2) * math.sin(math.radians(s.lon - lon0) / 2) ** 2
        )
        return 2 * 6371.0088 * math.asin(math.sqrt(a))

    all_ids = [cat.get(sid) for sid in {k[0] for k in _inventory()}]
    expected = {s.id for s in all_ids if gc(s) <= radius}
    got = cat.nearby(lat0, lon0, radius, limit=100)
    assert {n.station.id for n in got} == expected
    d = [n.distance_km for n in got]
    assert d == sorted(d) and all(x <= radius for x in d)
    assert got[0].station.id == "USW00094846"
    assert got[0].distance_km == pytest.approx(0.0, abs=0.5)
    assert cat.nearby(lat0, lon0, 0.0001, limit=5)[0].station.id == "USW00094846"
    assert cat.nearby(0.0, -30.0, 50.0) == []  # mid-Atlantic: nothing in range


@pytest.mark.parametrize(
    "sid,year", [("USW00094866", 1970), ("USW00094846", 2024), ("USW00094846", 2000)]
)
def test_completeness_matches_independent_computation(cat, sid, year):
    assert cat.completeness(sid, year) == pytest.approx(_expected_completeness(sid, year))


def test_completeness_hand_checked_value(cat):
    assert cat.completeness("USW00094866", 1970) == pytest.approx(3264 / 8760, abs=1e-5)


def test_completeness_unknown_is_zero(cat):
    assert cat.completeness("USW00094846", 1800) == 0.0


@pytest.mark.parametrize(
    "lat,lon,hours",
    [
        (41.88, -87.63, -6.0),
        (40.42, -3.70, 1.0),
        (19.08, 72.88, 5.5),
        (27.72, 85.32, 5.75),
        (-34.93, 138.60, 9.5),
    ],
)
def test_standard_offsets(lat, lon, hours):
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert standard_offset_h(lat, lon) == hours


@pytest.mark.parametrize("lat,lon,hours", [(0.0, -30.0, -2.0), (-40.0, -120.0, -8.0)])
def test_ocean_fallback_warns(lat, lon, hours):
    with pytest.warns(OceanTimeZoneWarning):
        assert standard_offset_h(lat, lon) == hours == round(lon / 15)


def test_second_load_uses_cache_without_http(tmp_path):
    calls: list[str] = []
    lst = (FIX / "station-list.csv").read_bytes()
    inv = (FIX / "inventory.txt").read_bytes()

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        return httpx.Response(200, content=inv if "inventory" in req.url.path else lst)

    cache = RawCache(tmp_path)
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        first = Catalog.load(cache, c)
        n = len(calls)
        assert n >= 1
        second = Catalog.load(cache, c)
    assert len(calls) == n  # no further HTTP request
    assert len(second) == len(first) == 49
    assert second.completeness("USW00094866", 1970) == first.completeness("USW00094866", 1970)
