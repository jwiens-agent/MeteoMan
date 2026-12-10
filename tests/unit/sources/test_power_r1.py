"""T12 round 1: entry-based cache permanence, unparseable 200, attribution years, empty vars."""

from __future__ import annotations

import datetime as dt

import httpx
import pytest
from test_power import ALL, CHICAGO, Server, _adapter, _ok, _real

from meteoman.core.cache import RawCache
from meteoman.sources import power
from meteoman.sources.power import PowerAdapter, PowerFormatError, SourceUnavailable

KEY = "+41.98,-87.90"


def _utc(*a: int) -> dt.datetime:
    return dt.datetime(*a, tzinfo=dt.UTC)


def _write(cache: RawCache, year: int, **meta) -> None:
    """A hand-written entry: payload plus whatever sidecar fields the test wants."""
    cache.put("power", KEY, year, _real(), meta)


# (a) the reviewer's case: written while the year was still being published
def test_partial_year_written_in_feb_is_refetched_in_aug(tmp_path):
    cache = RawCache(tmp_path)
    server = Server(_ok())
    write_ad, _ = _adapter(server, cache, now=_utc(2027, 2, 1))
    write_ad.fetch_year(CHICAGO, 2026, ALL)
    side = cache.sidecar("power", KEY, 2026)
    assert side is not None and side["end"] == "2026-10-04"
    assert side["retrieved_utc"].startswith("2027-02-01")
    assert len(server.urls) == 1

    read_ad, _ = _adapter(server, cache, now=_utc(2027, 8, 1))
    data = read_ad.fetch_year(CHICAGO, 2026, ALL)
    assert len(server.urls) == 2  # exactly one new request
    assert "end=20261231" in server.urls[1]
    assert data.meta["cache_hit"] is False
    assert cache.sidecar("power", KEY, 2026)["end"] == "2026-12-31"


# (b) end is Dec 31 but the entry was retrieved before the year was final
def test_entry_retrieved_before_year_was_final_is_not_permanent(tmp_path):
    cache = RawCache(tmp_path)
    # final = 2026-12-31 + 120 d = 2027-04-30; permanent from 2027-07-30
    _write(cache, 2026, end="2026-12-31", retrieved_utc="2027-03-01T00:00:00+00:00")
    server = Server(_ok())
    ad, _ = _adapter(server, cache, now=_utc(2028, 1, 1))
    ad.fetch_year(CHICAGO, 2026, ALL)
    assert len(server.urls) == 1


# (c) retrieved after the year was final: permanent
def test_entry_retrieved_after_year_was_final_is_permanent(tmp_path):
    cache = RawCache(tmp_path)
    _write(cache, 2026, end="2026-12-31", retrieved_utc="2027-09-01T00:00:00+00:00")
    server = Server(_ok())
    ad, _ = _adapter(server, cache, now=_utc(2031, 6, 1))
    data = ad.fetch_year(CHICAGO, 2026, ALL)
    assert server.urls == []
    assert data.meta["cache_hit"] is True
    assert data.meta["retrieved_utc"].startswith("2027-09-01")


# (d) no end in the sidecar
@pytest.mark.parametrize("end", [None, "garbage", "2026-10-04"])
def test_sidecar_without_usable_end_is_a_miss(tmp_path, end):
    cache = RawCache(tmp_path)
    meta = {"retrieved_utc": "2027-09-01T00:00:00+00:00"}
    if end is not None:
        meta["end"] = end
    _write(cache, 2026, **meta)
    server = Server(_ok())
    ad, _ = _adapter(server, cache, now=_utc(2028, 1, 1))
    ad.fetch_year(CHICAGO, 2026, ALL)
    assert len(server.urls) == 1


def test_naive_or_missing_retrieved_utc_is_a_miss(tmp_path):
    for i, retrieved in enumerate(("2027-09-01T00:00:00", "not a date")):
        (tmp_path / str(i)).mkdir()
        cache = RawCache(tmp_path / str(i))
        _write(cache, 2026, end="2026-12-31", retrieved_utc=retrieved)
        server = Server(_ok())
        ad, _ = _adapter(server, cache, now=_utc(2028, 1, 1))
        ad.fetch_year(CHICAGO, 2026, ALL)
        assert len(server.urls) == 1


def test_recent_entry_is_a_hit_for_a_day_then_expires(tmp_path):
    cache = RawCache(tmp_path)
    _write(cache, 2026, end="2026-12-31", retrieved_utc="2027-03-01T00:00:00+00:00")
    server = Server(_ok())
    hit, _ = _adapter(server, cache, now=_utc(2027, 3, 1, 23))
    assert hit.fetch_year(CHICAGO, 2026, ALL).meta["cache_hit"] is True
    assert server.urls == []
    late, _ = _adapter(server, cache, now=_utc(2027, 3, 2, 1))
    late.fetch_year(CHICAGO, 2026, ALL)
    assert len(server.urls) == 1


# --- unparseable 200 ---------------------------------------------------------------------
def test_html_200_raises_source_unavailable_and_caches_nothing(tmp_path):
    cache = RawCache(tmp_path)
    html = b"<html><body>Maintenance</body></html>"
    server = Server(httpx.Response(200, content=html))
    ad, _ = _adapter(server, cache)
    with pytest.raises(SourceUnavailable) as info:
        ad.fetch_year(CHICAGO, 2023, ALL)
    assert isinstance(info.value, PowerFormatError)
    assert isinstance(info.value, ValueError)
    assert cache.years("power", KEY) == []
    assert cache.sidecar("power", KEY, 2023) is None


def test_source_unavailable_lives_in_core_errors():
    from meteoman.core import errors

    assert power.SourceUnavailable is errors.SourceUnavailable
    assert issubclass(errors.SourceUnavailable, errors.MeteoManError)


# --- attribution years -------------------------------------------------------------------
def test_attribution_years_come_from_interval_starts():
    # the fixture holds 2023-06-21 stamps; build a frame whose last label is Jan 1 00:00
    ad = PowerAdapter(now=lambda: _utc(2026, 12, 9))
    import pandas as pd

    idx = pd.DatetimeIndex(["2024-01-01 00:00", "2024-01-01 01:00"], tz="UTC")
    frame = pd.DataFrame({"ghi": [1.0, 2.0]}, index=idx)
    assert ad._meta(CHICAGO, None, retrieved=None, frame=frame)["attribution_years"] == "2023-2024"
    idx = pd.DatetimeIndex(["2024-01-01 00:00"], tz="UTC")
    meta = ad._meta(CHICAGO, None, retrieved=None, frame=pd.DataFrame({"ghi": [1.0]}, index=idx))
    assert meta["attribution_years"] == "2023"


def test_whole_year_fetch_reports_that_year():
    # last stamp is Dec 31 h23, whose interval END label is Jan 1 00:00 of the next year
    body = _real().replace(b"20230621", b"20231231")
    server = Server(_ok(body))
    ad, _ = _adapter(server)
    data = ad.fetch_year(CHICAGO, 2023, ALL)
    assert data.frame.index.max() == dt.datetime(2024, 1, 1, tzinfo=dt.UTC)
    assert data.meta["attribution_years"] == "2023"


# --- empty variable set --------------------------------------------------------------------
def test_empty_variables_send_no_request():
    server = Server(_ok())
    ad, _ = _adapter(server)
    assert ad.fetch_year(CHICAGO, 2023, frozenset()).frame.empty
    assert ad.fetch_range(
        CHICAGO, dt.date(2023, 6, 21), dt.date(2023, 6, 21), frozenset()
    ).frame.empty
    assert server.urls == []
