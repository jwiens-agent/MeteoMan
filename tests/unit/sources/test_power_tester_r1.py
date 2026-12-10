"""Tester round 1 for T12: entry-based cache permanence, unparseable 200, attribution years.

Self-contained (own payload builder and server); every clock is pinned through ``now``.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import httpx
import pytest

from meteoman.core.cache import RawCache
from meteoman.core.model import Site
from meteoman.sources import power
from meteoman.sources.power import PowerAdapter, PowerFormatError, SourceUnavailable

SITE = Site(lat=41.98, lon=-87.90, elevation_m=200.0, tz_offset_h=-6.0, name="Chicago")
KEY = power.location_key(SITE.lat, SITE.lon)
ALL = frozenset(power.PROVIDED)
NAMES = ("ALLSKY_SFC_SW_DWN", "ALLSKY_SFC_SW_DNI", "ALLSKY_SFC_SW_DIFF")


def utc(*a: int) -> dt.datetime:
    return dt.datetime(*a, tzinfo=dt.UTC)


def payload(start: dt.date, end: dt.date) -> bytes:
    """Hourly stamps for start..end inclusive, value 100."""
    hours = ((end - start).days + 1) * 24
    t0 = dt.datetime.combine(start, dt.time())
    series = {(t0 + dt.timedelta(hours=h)).strftime("%Y%m%d%H"): 100.0 for h in range(hours)}
    doc = {
        "header": {"fill_value": -999.0, "api": {"version": "v2.x"}},
        "geometry": {"coordinates": [-87.9, 41.98, 200.0]},
        "properties": {"parameter": {n: dict(series) for n in NAMES}},
    }
    return json.dumps(doc).encode()


class Server:
    """Answers every request with a payload covering the requested start/end dates."""

    def __init__(self, body=None, status=200):
        self.urls: list[str] = []
        self.body = body
        self.status = status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.urls.append(str(request.url))
        if self.body is not None:
            return httpx.Response(self.status, content=self.body)
        q = request.url.params
        s = dt.datetime.strptime(q["start"], "%Y%m%d").date()
        e = dt.datetime.strptime(q["end"], "%Y%m%d").date()
        return httpx.Response(200, content=payload(s, e))


def adapter(server: Server, cache: RawCache | None, now: dt.datetime) -> PowerAdapter:
    client = httpx.Client(transport=httpx.MockTransport(server))
    return PowerAdapter(client=client, cache=cache, now=lambda: now, sleep=lambda _s: None)


def seed(cache: RawCache, year: int, **meta) -> None:
    """A hand-written entry: valid payload for the whole year, sidecar exactly as given."""
    cache.put("power", KEY, year, payload(dt.date(year, 1, 1), dt.date(year, 12, 31)), meta)


# ---- item 1: permanence comes from the entry -------------------------------------------


def test_feb_to_aug_exactly_one_request_then_permanent(tmp_path):
    cache = RawCache(tmp_path)
    server = Server()
    d1 = adapter(server, cache, utc(2027, 2, 1)).fetch_year(SITE, 2026, ALL)
    assert len(server.urls) == 1 and "end=20261004" in server.urls[0]
    assert cache.sidecar("power", KEY, 2026)["end"] == "2026-10-04"
    assert d1.frame.index.max() < dt.datetime(2026, 10, 6, tzinfo=dt.UTC)

    d2 = adapter(server, cache, utc(2027, 8, 1)).fetch_year(SITE, 2026, ALL)
    assert len(server.urls) == 2 and "end=20261231" in server.urls[1]
    assert d2.meta["cache_hit"] is False
    assert d2.frame.index.max() > dt.datetime(2026, 12, 30, tzinfo=dt.UTC)
    side = cache.sidecar("power", KEY, 2026)
    assert side["end"] == "2026-12-31" and side["retrieved_utc"].startswith("2027-08-01")

    # retrieved 2027-08-01 is after year end + 120 d + 90 d (2027-07-30): permanent now
    d3 = adapter(server, cache, utc(2032, 1, 1)).fetch_year(SITE, 2026, ALL)
    assert len(server.urls) == 2
    assert d3.meta["cache_hit"] is True and len(d3.frame) == len(d2.frame)


def test_complete_end_but_retrieved_before_final_is_not_permanent(tmp_path):
    cache = RawCache(tmp_path)
    seed(cache, 2026, end="2026-12-31", retrieved_utc="2027-03-01T00:00:00+00:00")
    server = Server()
    adapter(server, cache, utc(2027, 3, 1, 23)).fetch_year(SITE, 2026, ALL)
    assert server.urls == []  # fresh: within 24 h of retrieval
    adapter(server, cache, utc(2027, 3, 2, 1)).fetch_year(SITE, 2026, ALL)
    assert len(server.urls) == 1  # 25 h old and not permanent
    # the refetch happened in March; that entry is again not permanent
    adapter(server, cache, utc(2030, 1, 1)).fetch_year(SITE, 2026, ALL)
    assert len(server.urls) == 2


def test_retrieved_after_final_is_a_permanent_hit(tmp_path):
    cache = RawCache(tmp_path)
    seed(cache, 2026, end="2026-12-31", retrieved_utc="2027-09-01T00:00:00+00:00")
    server = Server()
    d = adapter(server, cache, utc(2040, 1, 1)).fetch_year(SITE, 2026, ALL)
    assert server.urls == []
    assert d.meta["cache_hit"] is True
    assert d.meta["retrieved_utc"].startswith("2027-09-01")


@pytest.mark.parametrize(
    ("retrieved", "hit"),
    [("2027-07-29T00:00:00+00:00", False), ("2027-07-31T00:00:00+00:00", True)],
)
def test_permanence_threshold_is_year_end_plus_120_plus_90_days(tmp_path, retrieved, hit):
    cache = RawCache(tmp_path)
    seed(cache, 2026, end="2026-12-31", retrieved_utc=retrieved)
    server = Server()
    adapter(server, cache, utc(2035, 1, 1)).fetch_year(SITE, 2026, ALL)
    assert (server.urls == []) is hit


def test_entry_end_later_than_clamp_is_still_a_hit(tmp_path):
    cache = RawCache(tmp_path)
    # now 2026-12-09 clamps 2026 to 2026-08-11; an entry running to 08-31 covers it
    seed(cache, 2026, end="2026-08-31", retrieved_utc="2026-12-09T06:00:00+00:00")
    server = Server()
    d = adapter(server, cache, utc(2026, 12, 9, 12)).fetch_year(SITE, 2026, ALL)
    assert server.urls == [] and d.meta["cache_hit"] is True
    assert d.frame.index.max() <= dt.datetime(2026, 8, 13, tzinfo=dt.UTC)


@pytest.mark.parametrize("end", ["MISSING", "", "garbage", "2026/12/31", None, "2026-10-04"])
def test_sidecar_end_missing_unparseable_or_short_is_a_miss(tmp_path, end):
    cache = RawCache(tmp_path)
    meta = {"retrieved_utc": "2027-09-01T00:00:00+00:00"}
    if end != "MISSING":
        meta["end"] = end
    seed(cache, 2026, **meta)
    server = Server()
    adapter(server, cache, utc(2028, 1, 1)).fetch_year(SITE, 2026, ALL)
    assert len(server.urls) == 1
    assert cache.sidecar("power", KEY, 2026)["end"] == "2026-12-31"


@pytest.mark.parametrize("retrieved", ["MISSING", "", "yesterday", "2027-09-01T00:00:00", None])
def test_sidecar_retrieved_missing_naive_or_bad_is_a_miss(tmp_path, retrieved):
    cache = RawCache(tmp_path)
    meta = {"end": "2026-12-31"}
    if retrieved != "MISSING":
        meta["retrieved_utc"] = retrieved
    seed(cache, 2026, **meta)
    server = Server()
    adapter(server, cache, utc(2028, 1, 1)).fetch_year(SITE, 2026, ALL)
    assert len(server.urls) == 1


def test_permanent_entry_with_corrupt_payload_is_refetched(tmp_path):
    cache = RawCache(tmp_path)
    seed(cache, 2026, end="2026-12-31", retrieved_utc="2027-09-01T00:00:00+00:00")
    gz = tmp_path / "power" / KEY / "2026.gz"
    gz.write_bytes(b"not gzip")
    server = Server()
    d = adapter(server, cache, utc(2030, 1, 1)).fetch_year(SITE, 2026, ALL)
    assert len(server.urls) == 1 and d.meta["cache_hit"] is False


# ---- item 2: an unparseable 200 --------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [b"<html><body>Service temporarily unavailable</body></html>", b"", b"[]", b"{}", b"\xff\xfe"],
)
def test_unparseable_200_is_source_unavailable_and_caches_nothing(tmp_path, body):
    cache = RawCache(tmp_path)
    server = Server(body)
    with pytest.raises(SourceUnavailable) as exc:
        adapter(server, cache, utc(2027, 8, 1)).fetch_year(SITE, 2026, ALL)
    assert isinstance(exc.value, PowerFormatError) and isinstance(exc.value, ValueError)
    assert cache.sidecar("power", KEY, 2026) is None
    assert cache.get("power", KEY, 2026, None) is None
    assert not list(tmp_path.rglob("*.gz"))


def test_html_200_from_fetch_range_also_raises_source_unavailable():
    server = Server(b"<html>oops</html>")
    with pytest.raises(SourceUnavailable):
        adapter(server, None, utc(2027, 8, 1)).fetch_range(
            SITE, dt.date(2023, 6, 1), dt.date(2023, 6, 2), ALL
        )


def test_html_200_does_not_replace_a_good_entry(tmp_path):
    cache = RawCache(tmp_path)
    seed(cache, 2026, end="2026-12-31", retrieved_utc="2027-03-01T00:00:00+00:00")
    before = cache.sidecar("power", KEY, 2026)
    server = Server(b"<html>oops</html>")
    with pytest.raises(SourceUnavailable):
        adapter(server, cache, utc(2028, 1, 1)).fetch_year(SITE, 2026, ALL)  # stale: refetch
    assert cache.sidecar("power", KEY, 2026) == before


def test_source_unavailable_is_the_core_error():
    from meteoman.core.errors import SourceUnavailable as core_exc

    assert power.SourceUnavailable is core_exc


# ---- item 3: attribution years from interval starts ------------------------------------


def test_attribution_years_whole_year_is_a_single_year(tmp_path):
    d = adapter(Server(), None, utc(2027, 8, 1)).fetch_year(SITE, 2023, ALL)
    assert d.frame.index.min() == dt.datetime(2023, 1, 1, 1, tzinfo=dt.UTC)
    assert d.frame.index.max() == dt.datetime(2024, 1, 1, 0, tzinfo=dt.UTC)  # label in 2024
    assert d.meta["attribution_years"] == "2023"


def test_attribution_years_spanning_two_years():
    d = adapter(Server(), None, utc(2027, 8, 1)).fetch_range(
        SITE, dt.date(2023, 12, 31), dt.date(2024, 1, 1), ALL
    )
    assert d.meta["attribution_years"] == "2023-2024"


def test_attribution_years_single_day_inside_a_year():
    d = adapter(Server(), None, utc(2027, 8, 1)).fetch_range(
        SITE, dt.date(2023, 6, 21), dt.date(2023, 6, 21), ALL
    )
    assert d.meta["attribution_years"] == "2023"


def test_attribution_years_from_cache_hit_matches_fresh_fetch(tmp_path):
    cache = RawCache(tmp_path)
    server = Server()
    fresh = adapter(server, cache, utc(2027, 9, 1)).fetch_year(SITE, 2023, ALL)
    hit = adapter(server, cache, utc(2028, 1, 1)).fetch_year(SITE, 2023, ALL)
    assert hit.meta["cache_hit"] is True and len(server.urls) == 1
    assert hit.meta["attribution_years"] == fresh.meta["attribution_years"] == "2023"


# ---- item 4: documentation ---------------------------------------------------------------


def test_owner_guide_no_longer_claims_unconditional_freezing():
    guide = Path(__file__).parents[3] / "docs" / "tasks" / "t_c9e0a27d" / "OWNER_GUIDE.md"
    text = guide.read_text(encoding="utf-8")
    assert "`end`" in text and "retrieved" in text
