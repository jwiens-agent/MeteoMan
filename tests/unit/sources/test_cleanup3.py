"""Cleanup 3: entry-based permanence (ERA5, GHCNh), SourceUnavailable family, future stamps."""

from __future__ import annotations

import datetime as dt
import json

import pytest
from test_era5 import ALL as ERA5_ALL
from test_era5 import SITE as ERA5_SITE
from test_era5 import FakeClient, _csv_days
from test_ghcnh import ALL as GH_ALL
from test_ghcnh import ORD, client_for, fixture_bytes
from test_ghcnh import SITE as GH_SITE

from meteoman.core import errors
from meteoman.core.cache import FUTURE_SKEW, RawCache, entry_retrieved
from meteoman.sources import era5, ghcnh, power
from meteoman.sources.era5 import Era5Adapter
from meteoman.sources.ghcnh import GhcnhAdapter

KEY = era5.location_key(ERA5_SITE.lat, ERA5_SITE.lon)


def utc(*a: int) -> dt.datetime:
    return dt.datetime(*a, tzinfo=dt.UTC)


# ---- shared helper ------------------------------------------------------------------------
def test_future_retrieved_is_a_miss_beyond_five_minutes():
    now = utc(2027, 1, 1, 12)
    old_year = 2015
    ok = {"retrieved_utc": (now + FUTURE_SKEW).isoformat()}
    assert entry_retrieved(ok, now, old_year) is not None  # exactly 5 min: tolerated
    late = {"retrieved_utc": (now + FUTURE_SKEW + dt.timedelta(seconds=1)).isoformat()}
    assert entry_retrieved(late, now, old_year) is None
    # a far-future stamp must not make a current-year entry permanent either
    far = {"retrieved_utc": utc(2099, 1, 1).isoformat()}
    assert entry_retrieved(far, now, 2026) is None


def test_helper_misses_on_naive_missing_or_bad_stamps():
    now = utc(2027, 1, 1)
    assert entry_retrieved(None, now, 2015) is None
    assert entry_retrieved({}, now, 2015) is None
    assert entry_retrieved({"retrieved_utc": "2020-01-01T00:00:00"}, now, 2015) is None
    assert entry_retrieved({"retrieved_utc": "garbage"}, now, 2015) is None


def test_helper_end_rules():
    now = utc(2027, 1, 1)
    side = {"retrieved_utc": utc(2020, 1, 1).isoformat(), "end": "2015-12-31"}
    assert entry_retrieved(side, now, 2015, end=dt.date(2015, 12, 31)) is not None
    assert entry_retrieved(side, now, 2015, end=dt.date(2015, 12, 30)) is not None
    side["end"] = "2015-12-30"
    assert entry_retrieved(side, now, 2015, end=dt.date(2015, 12, 31)) is None
    del side["end"]
    assert entry_retrieved(side, now, 2015, end=dt.date(2015, 12, 31)) is None


# ---- ERA5 -----------------------------------------------------------------------------------
def _era5(cache, client, now):
    return Era5Adapter(client, cache=cache, now=lambda: now)


def _rewrite(cache, key, year, **fields):
    path = cache.root / "era5" / key / f"{year}.json"
    side = json.loads(path.read_text())
    for k, v in fields.items():
        if v is None:
            side.pop(k, None)
        else:
            side[k] = v
    path.write_text(json.dumps(side))


def test_era5_sidecar_records_the_clamped_end(tmp_path):
    cache = RawCache(tmp_path)
    client = FakeClient(_csv_days("2025-01-01", 3))
    _era5(cache, client, utc(2025, 3, 10, 15)).fetch_year(ERA5_SITE, 2025, ERA5_ALL)
    assert cache.sidecar("era5", KEY, 2025)["end"] == "2025-03-03"  # now - 7 days


def test_era5_year_written_mid_year_is_refetched_once_after_it_is_final(tmp_path):
    cache = RawCache(tmp_path)
    client = FakeClient(_csv_days("2024-01-01", 3))
    _era5(cache, client, utc(2024, 7, 1)).fetch_year(ERA5_SITE, 2024, ERA5_ALL)
    assert cache.sidecar("era5", KEY, 2024)["end"] == "2024-06-24"
    # 2024 ended > 90 days ago, but this entry was written mid-year and lacks Dec 31
    later = _era5(cache, client, utc(2025, 6, 1))
    data = later.fetch_year(ERA5_SITE, 2024, ERA5_ALL)
    assert data.meta["cache_hit"] is False and len(client.calls) == 2
    assert cache.sidecar("era5", KEY, 2024)["end"] == "2024-12-31"
    again = later.fetch_year(ERA5_SITE, 2024, ERA5_ALL)  # now permanent: no third request
    assert again.meta["cache_hit"] is True and len(client.calls) == 2


def test_era5_year_retrieved_after_it_was_final_is_a_permanent_hit(tmp_path):
    cache = RawCache(tmp_path)
    client = FakeClient(_csv_days("2024-01-01", 3))
    # final = 2025-01-01 + 7 d; permanent only if retrieved > 90 d after: from 2025-04-08
    _era5(cache, client, utc(2025, 4, 20)).fetch_year(ERA5_SITE, 2024, ERA5_ALL)
    assert cache.sidecar("era5", KEY, 2024)["end"] == "2024-12-31"
    far = _era5(cache, client, utc(2031, 1, 1))
    assert far.fetch_year(ERA5_SITE, 2024, ERA5_ALL).meta["cache_hit"] is True
    assert len(client.calls) == 1


def test_era5_year_retrieved_before_it_was_final_expires_after_a_day(tmp_path):
    cache = RawCache(tmp_path)
    client = FakeClient(_csv_days("2024-01-01", 3))
    _era5(cache, client, utc(2025, 2, 1)).fetch_year(ERA5_SITE, 2024, ERA5_ALL)  # end Dec 31
    # day 90 + latency not yet passed at retrieval -> not permanent
    assert (
        _era5(cache, client, utc(2025, 2, 1, 23))
        .fetch_year(ERA5_SITE, 2024, ERA5_ALL)
        .meta["cache_hit"]
        is True
    )
    assert (
        _era5(cache, client, utc(2025, 2, 2, 1))
        .fetch_year(ERA5_SITE, 2024, ERA5_ALL)
        .meta["cache_hit"]
        is False
    )


@pytest.mark.parametrize(
    "edit",
    [
        {"end": None},
        {"end": "2024-12-30"},
        {"retrieved_utc": None},
        {"retrieved_utc": "2025-04-20T00:00:00"},  # naive
        {"retrieved_utc": "2031-01-01T00:00:00+00:00"},  # future
    ],
)
def test_era5_bad_sidecar_is_a_miss(tmp_path, edit):
    cache = RawCache(tmp_path)
    client = FakeClient(_csv_days("2024-01-01", 3))
    now = utc(2025, 4, 20)
    _era5(cache, client, now).fetch_year(ERA5_SITE, 2024, ERA5_ALL)
    _rewrite(cache, KEY, 2024, **edit)
    assert (
        _era5(cache, client, now).fetch_year(ERA5_SITE, 2024, ERA5_ALL).meta["cache_hit"] is False
    )
    assert len(client.calls) == 2


# ---- GHCNh ----------------------------------------------------------------------------------
def _gh(cache, calls, now):
    return GhcnhAdapter(client=client_for(fixture_bytes(), calls), cache=cache, now=lambda: now)


def _gh_stamp(cache, year, retrieved):
    cache.put(
        "ghcnh", ORD, year, fixture_bytes(), {"url": "seed", "retrieved_utc": retrieved.isoformat()}
    )


def test_ghcnh_year_retrieved_before_it_ended_is_refetched_once(tmp_path):
    cache = RawCache(tmp_path)
    _gh_stamp(cache, 2024, utc(2024, 7, 1))  # written mid-year
    calls: list[str] = []
    ad = _gh(cache, calls, utc(2025, 6, 1))  # year ended > 90 days ago, entry was partial
    assert ad.fetch_year(GH_SITE, 2024, GH_ALL).meta["cache_hit"] is False
    assert ad.fetch_year(GH_SITE, 2024, GH_ALL).meta["cache_hit"] is True
    assert len(calls) == 1


def test_ghcnh_year_retrieved_after_it_was_final_is_permanent(tmp_path):
    cache = RawCache(tmp_path)
    _gh_stamp(cache, 2024, utc(2025, 4, 2))  # > 90 days after Jan 1 2025
    calls: list[str] = []
    assert (
        _gh(cache, calls, utc(2031, 1, 1)).fetch_year(GH_SITE, 2024, GH_ALL).meta["cache_hit"]
        is True
    )
    assert calls == []


@pytest.mark.parametrize("stamp", ["2025-04-02T00:00:00", "2031-06-01T00:00:00+00:00", "nope"])
def test_ghcnh_naive_future_or_bad_stamp_is_a_miss(tmp_path, stamp):
    cache = RawCache(tmp_path)
    cache.put("ghcnh", ORD, 2024, fixture_bytes(), {"url": "seed", "retrieved_utc": stamp})
    calls: list[str] = []
    assert (
        _gh(cache, calls, utc(2031, 1, 1)).fetch_year(GH_SITE, 2024, GH_ALL).meta["cache_hit"]
        is False
    )
    assert len(calls) == 1


# ---- error hierarchy ------------------------------------------------------------------------
def test_source_unavailable_family():
    assert issubclass(era5.CdsRequestError, errors.SourceUnavailable)
    assert issubclass(era5.Era5FormatError, errors.SourceUnavailable)
    assert issubclass(era5.Era5FormatError, ValueError)
    assert issubclass(ghcnh.GhcnhError, errors.SourceUnavailable)
    assert issubclass(ghcnh.GhcnhFormatError, errors.SourceUnavailable)
    assert issubclass(ghcnh.GhcnhFormatError, ValueError)
    assert issubclass(power.PowerFormatError, errors.SourceUnavailable)
    assert power.SourceUnavailable is errors.SourceUnavailable
    assert isinstance(era5.Era5FormatError("x"), errors.MeteoManError)


def test_credentials_missing_is_not_source_unavailable():
    exc = era5.CredentialsMissing()
    assert isinstance(exc, errors.MeteoManError)
    assert not isinstance(exc, errors.SourceUnavailable)
