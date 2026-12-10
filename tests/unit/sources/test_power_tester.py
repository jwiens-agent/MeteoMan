"""Tester checks for the NASA POWER adapter (T12): labels, URL, retries, clamp, cache.

Self-contained: replies are built here (not taken from the developer's helpers) so a wrong
helper cannot hide a wrong adapter.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import httpx
import pandas as pd
import pytest

from meteoman.core import variables as V
from meteoman.core.cache import RawCache
from meteoman.core.model import Site
from meteoman.sources import power
from meteoman.sources.power import PowerAdapter, SourceUnavailable

FIXTURE = Path(__file__).parents[2] / "fixtures" / "power" / "chicago_2023-06-21.json"
SITE = Site(lat=41.98, lon=-87.90, elevation_m=200.0, tz_offset_h=-6.0, name="Chicago")
NOW = dt.datetime(2026, 12, 9, 12, 0, tzinfo=dt.UTC)
ALL = frozenset(power.PROVIDED)
NAMES = ("ALLSKY_SFC_SW_DWN", "ALLSKY_SFC_SW_DNI", "ALLSKY_SFC_SW_DIFF")


def _payload(start: dt.date, days: int, value: float = 100.0, fill_from: int | None = None):
    """A POWER-shaped reply: `days` days of hourly stamps; days >= fill_from are -999."""
    stamps = [
        (dt.datetime.combine(start, dt.time()) + dt.timedelta(hours=h)).strftime("%Y%m%d%H")
        for h in range(24 * days)
    ]
    series = {
        s: (-999.0 if fill_from is not None and i // 24 >= fill_from else value)
        for i, s in enumerate(stamps)
    }
    doc = {
        "header": {"fill_value": -999.0, "api": {"version": "v2.x"}},
        "geometry": {"coordinates": [-87.9, 41.98, 200.0]},
        "properties": {"parameter": {n: dict(series) for n in NAMES}},
    }
    return json.dumps(doc).encode()


class Server:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.urls: list[str] = []

    def __call__(self, request):
        self.urls.append(str(request.url))
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return r(request) if callable(r) else r

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self))


def _ad(server, cache=None, now=NOW):
    sleeps: list[float] = []
    ad = PowerAdapter(client=server.client(), cache=cache, now=lambda: now, sleep=sleeps.append)
    return ad, sleeps


def _ok(body):
    return httpx.Response(200, content=body)


# --- interval end labelling ------------------------------------------------------------


def test_recorded_day_interval_end_and_peak():
    server = Server(_ok(FIXTURE.read_bytes()))
    ad, _ = _ad(server)
    f = ad.fetch_year(SITE, 2023, ALL).frame
    assert str(f.index.tz) == "UTC"
    assert f.index[0] == pd.Timestamp("2023-06-21 01:00", tz="UTC")
    assert f.index[-1] == pd.Timestamp("2023-06-22 00:00", tz="UTC")
    peak = f[V.GHI].idxmax()
    # interval containing 17:53 UTC is [17:00, 18:00) -> label 18:00
    assert peak == pd.Timestamp("2023-06-21 18:00", tz="UTC")


def test_stamp_hh_is_start_of_hour_shifted_one_hour():
    body = _payload(dt.date(2023, 1, 1), 1)
    ad, _ = _ad(Server(_ok(body)))
    f = ad.fetch_year(SITE, 2023, ALL).frame
    assert f.index[0] == pd.Timestamp("2023-01-01 01:00", tz="UTC")
    assert f.index[-1] == pd.Timestamp("2023-01-02 00:00", tz="UTC")


def test_fill_values_become_nan_not_minus_999():
    body = _payload(dt.date(2023, 1, 1), 2, value=50.0, fill_from=1)
    ad, _ = _ad(Server(_ok(body)))
    f = ad.fetch_year(SITE, 2023, ALL).frame
    assert len(f) == 48
    assert f.iloc[:24].notna().all().all()
    assert f.iloc[24:].isna().all().all()
    assert not (f == -999.0).any().any()


# --- URL -------------------------------------------------------------------------------


def test_year_request_url_matches_plan_2_3_exactly():
    server = Server(_ok(_payload(dt.date(2025, 1, 1), 1)))
    ad, _ = _ad(server)
    ad.fetch_year(SITE, 2025, ALL)
    assert server.urls == [
        "https://power.larc.nasa.gov/api/temporal/hourly/point"
        "?parameters=ALLSKY_SFC_SW_DWN,ALLSKY_SFC_SW_DNI,ALLSKY_SFC_SW_DIFF&community=RE"
        "&longitude=-87.90&latitude=41.98&start=20250101&end=20251231&format=JSON"
        "&time-standard=UTC"
    ]


def test_point_is_rounded_to_hundredths_in_url():
    server = Server(_ok(_payload(dt.date(2025, 1, 1), 1)))
    ad, _ = _ad(server)
    ad.fetch_year(
        Site(lat=41.98499, lon=-87.9049, elevation_m=0, tz_offset_h=-6, name="x"), 2025, ALL
    )
    assert "longitude=-87.90&latitude=41.98&" in server.urls[0]


def test_meta_records_request_url_and_retrieval_time():
    server = Server(_ok(_payload(dt.date(2025, 1, 1), 1)))
    ad, _ = _ad(server)
    meta = ad.fetch_year(SITE, 2025, ALL).meta
    assert meta["url"] == server.urls[0]
    assert pd.Timestamp(meta["retrieved_utc"]).tzinfo is not None
    assert meta["cache_hit"] is False


# --- retries ---------------------------------------------------------------------------


def test_429_then_200_succeeds_and_sleeps_once():
    server = Server(httpx.Response(429), _ok(_payload(dt.date(2025, 1, 1), 1)))
    ad, sleeps = _ad(server)
    data = ad.fetch_year(SITE, 2025, ALL)
    assert len(data.frame) == 24
    assert len(server.urls) == 2
    assert len(sleeps) == 1 and sleeps[0] > 0


def test_three_failures_raise_source_unavailable():
    server = Server(httpx.Response(429), httpx.Response(503), httpx.Response(500))
    ad, sleeps = _ad(server)
    with pytest.raises(SourceUnavailable):
        ad.fetch_year(SITE, 2025, ALL)
    assert len(server.urls) == 3


def test_persistent_failure_is_not_cached(tmp_path):
    cache = RawCache(tmp_path)
    server = Server(httpx.Response(503))
    ad, _ = _ad(server, cache)
    with pytest.raises(SourceUnavailable):
        ad.fetch_year(SITE, 2025, ALL)
    assert cache.years("power", power.location_key(SITE.lat, SITE.lon)) == []


def test_network_error_is_retried_then_unavailable():
    def boom(request):
        raise httpx.ConnectError("down")

    server = Server(boom)
    ad, _ = _ad(server)
    with pytest.raises(SourceUnavailable):
        ad.fetch_year(SITE, 2025, ALL)
    assert len(server.urls) == 3


def test_404_fails_at_once_without_retry():
    server = Server(httpx.Response(404))
    ad, _ = _ad(server)
    with pytest.raises(SourceUnavailable):
        ad.fetch_year(SITE, 2025, ALL)
    assert len(server.urls) == 1


# --- clamp ------------------------------------------------------------------------------


def test_latest_available_date_is_120_days_before_utc_date():
    assert power.latest_available_date(NOW) == dt.date(2026, 8, 11)
    # a late local time that is already the next UTC day
    tz = dt.timezone(dt.timedelta(hours=-5))
    late = dt.datetime(2026, 12, 9, 22, 0, tzinfo=tz)  # 2026-12-10 03:00 UTC
    assert power.latest_available_date(late) == dt.date(2026, 8, 12)


def test_current_year_end_is_clamped_in_request():
    server = Server(_ok(_payload(dt.date(2026, 8, 1), 11)))
    ad, _ = _ad(server)
    ad.fetch_year(SITE, 2026, ALL)
    assert "start=20260101&end=20260811&" in server.urls[0]


def test_past_year_is_not_clamped():
    server = Server(_ok(_payload(dt.date(2025, 12, 1), 31)))
    ad, _ = _ad(server)
    ad.fetch_year(SITE, 2025, ALL)
    assert "start=20250101&end=20251231&" in server.urls[0]


def test_nothing_published_sends_no_request_returns_empty_and_not_cached(tmp_path):
    cache = RawCache(tmp_path)
    early = dt.datetime(2026, 3, 1, 12, tzinfo=dt.UTC)  # clamp = 2025-11-01 < 2026-01-01
    server = Server(_ok(_payload(dt.date(2026, 1, 1), 1)))
    ad, _ = _ad(server, cache, now=early)
    data = ad.fetch_year(SITE, 2026, ALL)
    assert server.urls == []
    assert data.frame.empty
    assert cache.years("power", power.location_key(SITE.lat, SITE.lon)) == []


def test_rows_beyond_the_clamp_are_dropped():
    # server ignores the end date and returns 20 days of real values from 08-01
    server = Server(_ok(_payload(dt.date(2026, 8, 1), 20)))
    ad, _ = _ad(server)
    f = ad.fetch_year(SITE, 2026, ALL).frame
    assert f.index.max() <= pd.Timestamp("2026-08-12 00:00", tz="UTC")
    assert f.index.max() == pd.Timestamp("2026-08-12 00:00", tz="UTC")


def test_all_fill_reply_is_empty_and_not_cached(tmp_path):
    cache = RawCache(tmp_path)
    server = Server(_ok(_payload(dt.date(2025, 1, 1), 2, fill_from=0)))
    ad, _ = _ad(server, cache)
    data = ad.fetch_year(SITE, 2025, ALL)
    assert data.frame.empty
    assert cache.years("power", power.location_key(SITE.lat, SITE.lon)) == []


def test_year_out_of_range_raises_without_request():
    server = Server(_ok(_payload(dt.date(2025, 1, 1), 1)))
    ad, _ = _ad(server)
    for year in (2000, 2027):
        with pytest.raises(ValueError):
            ad.fetch_year(SITE, year, ALL)
    assert server.urls == []


def test_unknown_variable_raises_without_request():
    server = Server(_ok(_payload(dt.date(2025, 1, 1), 1)))
    ad, _ = _ad(server)
    with pytest.raises(ValueError):
        ad.fetch_year(SITE, 2025, frozenset({"dry_bulb_c"}))
    assert server.urls == []


# --- cache ------------------------------------------------------------------------------


def test_second_fetch_year_makes_no_http_request(tmp_path):
    cache = RawCache(tmp_path)
    server = Server(_ok(_payload(dt.date(2025, 1, 1), 1)))
    ad, _ = _ad(server, cache)
    first = ad.fetch_year(SITE, 2025, ALL)
    second = ad.fetch_year(SITE, 2025, ALL)
    assert len(server.urls) == 1
    assert first.meta["cache_hit"] is False
    assert second.meta["cache_hit"] is True
    pd.testing.assert_frame_equal(first.frame, second.frame)
    assert second.meta["url"] == first.meta["url"]
    assert second.meta["retrieved_utc"] == first.meta["retrieved_utc"]


def test_cache_is_per_location_and_per_year(tmp_path):
    cache = RawCache(tmp_path)
    server = Server(_ok(_payload(dt.date(2025, 1, 1), 1)))
    ad, _ = _ad(server, cache)
    ad.fetch_year(SITE, 2025, ALL)
    ad.fetch_year(Site(lat=40.0, lon=-80.0, elevation_m=0, tz_offset_h=-5, name="y"), 2025, ALL)
    ad.fetch_year(SITE, 2024, ALL)
    assert len(server.urls) == 3


def test_cache_off_means_every_call_requests():
    server = Server(_ok(_payload(dt.date(2025, 1, 1), 1)))
    ad, _ = _ad(server)
    ad.fetch_year(SITE, 2025, ALL)
    ad.fetch_year(SITE, 2025, ALL)
    assert len(server.urls) == 2


def _age_sidecar(cache: RawCache, year: int, days: float, now: dt.datetime = NOW) -> None:
    key = power.location_key(SITE.lat, SITE.lon)
    side = cache.root / "power" / key / f"{year}.json"
    doc = json.loads(side.read_text())
    doc["retrieved_utc"] = (now - dt.timedelta(days=days)).isoformat()
    side.write_text(json.dumps(doc))


def test_recent_year_entry_expires_after_a_day(tmp_path):
    cache = RawCache(tmp_path)
    server = Server(_ok(_payload(dt.date(2026, 8, 1), 11)))
    ad, _ = _ad(server, cache)
    ad.fetch_year(SITE, 2026, ALL)
    ad.fetch_year(SITE, 2026, ALL)
    assert len(server.urls) == 1
    _age_sidecar(cache, 2026, 3)
    ad.fetch_year(SITE, 2026, ALL)
    assert len(server.urls) == 2


def test_old_year_entry_never_expires(tmp_path):
    cache = RawCache(tmp_path)
    server = Server(_ok(_payload(dt.date(2023, 1, 1), 1)))
    ad, _ = _ad(server, cache)
    ad.fetch_year(SITE, 2023, ALL)
    _age_sidecar(cache, 2023, 400)
    data = ad.fetch_year(SITE, 2023, ALL)
    assert len(server.urls) == 1
    assert data.meta["cache_hit"] is True


def test_year_still_inside_publication_lag_is_not_frozen(tmp_path):
    # 2026-03-01 + 120d lag: year 2025 ended only 59 days ago, but the data is not final until
    # 120 days after the year end; the entry must still expire after a day.
    now = dt.datetime(2026, 3, 1, 12, tzinfo=dt.UTC)
    cache = RawCache(tmp_path)
    server = Server(_ok(_payload(dt.date(2025, 1, 1), 1)))
    ad, _ = _ad(server, cache, now=now)
    ad.fetch_year(SITE, 2025, ALL)
    _age_sidecar(cache, 2025, 3, now)
    ad.fetch_year(SITE, 2025, ALL)
    assert len(server.urls) == 2
