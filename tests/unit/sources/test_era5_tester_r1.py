"""Tester round-1 checks for the ERA5 adapter (T13): clamp, cache, retries, lock, key."""

from __future__ import annotations

import datetime as dt
import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from meteoman.core.model import Site
from meteoman.sources import era5
from meteoman.sources.era5 import CdsRequestError, Era5Adapter

FIXTURE = Path(__file__).parents[2] / "fixtures" / "era5" / "chicago_2023-06-20_22.csv"
SITE = Site(lat=41.98, lon=-87.90, elevation_m=200.0, tz_offset_h=-6.0, name="Chicago")
NOW = dt.datetime(2026, 12, 9, 12, 0, tzinfo=dt.UTC)
ALL = frozenset(era5.PROVIDED)
DUMMY = "tester-dummy-key-91b7c2"


class Fake:
    def __init__(self):
        self.calls = []

    def retrieve(self, dataset, request):
        self.calls.append((dataset, request))
        return FIXTURE.read_bytes()


def _adapter(client, cache=None, now=NOW):
    return Era5Adapter(client=client, cache=cache, now=lambda: now)


def test_latest_available_date_is_utc_date_minus_7():
    assert era5.latest_available_date(NOW) == dt.date(2026, 12, 2)
    late = dt.datetime(
        2026, 12, 9, 23, 30, tzinfo=dt.timezone(timedelta(hours=-5))
    )  # 04:30 UTC 10th
    assert era5.latest_available_date(late) == dt.date(2026, 12, 3)
    with pytest.raises(ValueError):
        era5.latest_available_date(dt.datetime(2026, 12, 9))


def test_current_year_request_ends_at_clamp():
    fake = Fake()
    try:
        _adapter(fake).fetch_year(SITE, 2026, ALL)
    except Exception:  # fixture holds 2023 rows; only the request matters here
        pass
    assert len(fake.calls) == 1
    assert fake.calls[0][1]["date"] == "2026-01-01/2026-12-02"


def test_range_end_clamped_and_past_range_untouched():
    fake = Fake()
    try:
        _adapter(fake).fetch_range(SITE, dt.date(2026, 11, 30), dt.date(2026, 12, 9), ALL)
    except Exception:
        pass
    assert fake.calls[0][1]["date"] == "2026-11-30/2026-12-02"
    fake2 = Fake()
    _adapter(fake2).fetch_range(SITE, dt.date(2023, 6, 20), dt.date(2023, 6, 22), ALL)
    assert fake2.calls[0][1]["date"] == "2023-06-20/2023-06-22"


def test_unpublished_range_makes_no_call_and_returns_typed_empty(caplog):
    fake = Fake()
    with caplog.at_level(logging.WARNING):
        data = _adapter(fake).fetch_range(SITE, dt.date(2026, 12, 5), dt.date(2026, 12, 9), ALL)
    assert fake.calls == []
    assert len(data.frame) == 0
    assert str(data.frame.index.tz) == "UTC"
    assert set(data.frame.columns) == set(ALL)
    assert data.meta["elevation_estimate_m"] is None
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_year_with_nothing_published_makes_no_call_and_is_not_cached(tmp_path):
    fake = Fake()
    cache = era5.RawCache(tmp_path)
    now = dt.datetime(2026, 1, 3, tzinfo=dt.UTC)  # latest = 2025-12-27 -> 2026 unpublished
    data = _adapter(fake, cache, now).fetch_year(SITE, 2026, ALL)
    assert fake.calls == [] and len(data.frame) == 0
    assert list(tmp_path.rglob("*.gz")) == []


@pytest.mark.parametrize("year", [1939, 2027, 0, -1])
def test_out_of_range_year_raises_before_any_request(year):
    fake = Fake()
    with pytest.raises(ValueError):
        _adapter(fake).fetch_year(SITE, year, ALL)
    with pytest.raises(ValueError):
        _adapter(fake).fetch_range(
            SITE, dt.date(year, 1, 1) if year > 0 else dt.date(1, 1, 1), dt.date(2023, 1, 2), ALL
        )
    assert fake.calls == []


def test_year_1940_and_current_year_are_accepted():
    fake = Fake()
    try:
        _adapter(fake).fetch_year(SITE, 1940, ALL)
    except era5.Era5FormatError:
        pass
    assert len(fake.calls) == 1


def _sidecar(tmp_path):
    (p,) = tmp_path.rglob("2023.json")
    return p


def test_cache_hit_then_refetch_rules(tmp_path):
    cache = era5.RawCache(tmp_path)
    fake = Fake()
    ad = _adapter(fake, cache)
    first = ad.fetch_year(SITE, 2023, ALL)
    assert first.meta["cache_hit"] is False and len(fake.calls) == 1
    second = ad.fetch_year(SITE, 2023, ALL)
    assert second.meta["cache_hit"] is True and len(fake.calls) == 1
    assert (
        second.meta["retrieved_utc"] == json.loads(_sidecar(tmp_path).read_text())["retrieved_utc"]
    )
    assert second.frame.equals(first.frame)
    # 2023 ended > 90 days before NOW: permanent, even with a 10-day-old sidecar
    side = _sidecar(tmp_path)
    meta = json.loads(side.read_text())
    meta["retrieved_utc"] = (datetime.now(UTC) - timedelta(days=10)).isoformat()
    side.write_text(json.dumps(meta))
    assert ad.fetch_year(SITE, 2023, ALL).meta["cache_hit"] is True
    assert len(fake.calls) == 1


def test_recent_year_expires_after_24h(tmp_path):
    cache = era5.RawCache(tmp_path)
    fake = Fake()
    now = dt.datetime(2024, 3, 1, tzinfo=dt.UTC)  # 2023 ended < 90 days ago -> 24 h expiry
    ad = _adapter(fake, cache, now)
    ad.fetch_year(SITE, 2023, ALL)
    assert ad.fetch_year(SITE, 2023, ALL).meta["cache_hit"] is True
    assert len(fake.calls) == 1
    side = _sidecar(tmp_path)
    meta = json.loads(side.read_text())
    meta["retrieved_utc"] = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
    side.write_text(json.dumps(meta))
    again = ad.fetch_year(SITE, 2023, ALL)
    assert again.meta["cache_hit"] is False and len(fake.calls) == 2


def test_fetch_range_never_touches_cache(tmp_path):
    cache = era5.RawCache(tmp_path)
    fake = Fake()
    ad = _adapter(fake, cache)
    ad.fetch_range(SITE, dt.date(2023, 6, 20), dt.date(2023, 6, 22), ALL)
    ad.fetch_range(SITE, dt.date(2023, 6, 20), dt.date(2023, 6, 22), ALL)
    assert len(fake.calls) == 2 and list(tmp_path.rglob("*")) == []


def test_cache_files_hold_no_key(tmp_path, monkeypatch):
    monkeypatch.setenv("CDSAPI_KEY", DUMMY)
    monkeypatch.setenv("CDSAPI_URL", "https://example.invalid/api")
    cache = era5.RawCache(tmp_path)
    _adapter(Fake(), cache).fetch_year(SITE, 2023, ALL)
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert len(files) == 2
    for p in files:
        assert DUMMY.encode() not in p.read_bytes()
    meta = json.loads(_sidecar(tmp_path).read_text())
    assert {"url", "dataset", "request", "grid_lat", "grid_lon", "retrieved_utc"} <= set(meta)
    assert meta["dataset"] == era5.DATASET_ID


def test_empty_reply_year_is_not_cached(tmp_path):
    class Empty:
        def retrieve(self, dataset, request):
            return b""

    with pytest.raises((era5.Era5FormatError, CdsRequestError)):
        _adapter(Empty(), era5.RawCache(tmp_path)).fetch_year(SITE, 2023, ALL)
    assert list(tmp_path.rglob("*.gz")) == []


def test_real_client_retry_budget_and_lock_released_after_failure(monkeypatch):
    import sys
    import types

    seen = {}
    monkeypatch.setenv("CDSAPI_KEY", DUMMY)
    monkeypatch.setenv("CDSAPI_URL", "https://example.invalid/api")

    class Boom:
        def __init__(self, **kw):
            seen.update(kw)

        def retrieve(self, *a):
            seen["locked_during"] = era5._REQUEST_LOCK.locked()
            raise RuntimeError(f"HTTP 401 key {DUMMY} rejected")

    monkeypatch.setitem(sys.modules, "cdsapi", types.SimpleNamespace(Client=Boom))
    client = era5.CdsApiClient()
    with pytest.raises(CdsRequestError) as ei:
        client.retrieve("ds", {})
    assert seen["locked_during"] is True
    assert seen["retry_max"] == 3 and seen["sleep_max"] <= 30
    assert DUMMY not in str(ei.value)
    assert era5._REQUEST_LOCK.acquire(blocking=False)  # released after the failure
    era5._REQUEST_LOCK.release()
    with pytest.raises(CdsRequestError):  # and usable again
        client.retrieve("ds", {})
