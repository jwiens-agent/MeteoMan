"""NASA POWER adapter tests (PLAN T12), offline: httpx.MockTransport replays recorded replies."""

from __future__ import annotations

import datetime as dt
import json
import logging
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as V
from meteoman.core.cache import RawCache
from meteoman.core.errors import MeteoManError
from meteoman.core.model import Site
from meteoman.sources import power
from meteoman.sources.base import SourceAdapter, SourceKind
from meteoman.sources.power import PowerAdapter, PowerFormatError, SourceUnavailable

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "power"
CHICAGO = Site(lat=41.98, lon=-87.90, elevation_m=200.0, tz_offset_h=-6.0, name="Chicago")
ALL = frozenset(power.PROVIDED)
NOW = dt.datetime(2026, 12, 9, 12, 0, tzinfo=dt.UTC)


def _real() -> bytes:
    return (FIXTURES / "chicago_2023-06-21.json").read_bytes()


def _fill() -> bytes:
    return (FIXTURES / "fill_2026-09-01.json").read_bytes()


def _merged() -> bytes:
    """The real day followed by the all-fill day, in one reply (48 hourly stamps)."""
    a, b = json.loads(_real()), json.loads(_fill())
    for name, series in b["properties"]["parameter"].items():
        a["properties"]["parameter"][name].update(series)
    return json.dumps(a).encode()


class Server:
    """MockTransport handler: replies come from a list; the requested URLs are recorded."""

    def __init__(self, *replies: httpx.Response) -> None:
        self.replies = list(replies)
        self.urls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.urls.append(str(request.url))
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self))


def _ok(body: bytes | None = None) -> httpx.Response:
    return httpx.Response(200, content=body if body is not None else _real())


def _adapter(server: Server, cache: RawCache | None = None, now: dt.datetime = NOW):
    sleeps: list[float] = []
    ad = PowerAdapter(client=server.client(), cache=cache, now=lambda: now, sleep=sleeps.append)
    return ad, sleeps


# --- fixture -> interval-end UTC -------------------------------------------------------


def test_parse_real_day_labels_interval_end_utc():
    frame, info = power.parse_json(_real())
    assert len(frame) == 24
    assert str(frame.index.tz) == "UTC"
    # stamp 2023062100 is the hour [00,01) so it is labelled 01:00; the last ends next day 00:00
    assert frame.index[0] == pd.Timestamp("2023-06-21 01:00", tz="UTC")
    assert frame.index[-1] == pd.Timestamp("2023-06-22 00:00", tz="UTC")
    assert list(frame.columns) == [V.GHI, V.DNI, V.DHI]
    assert info["api_version"]
    assert info["point_elevation_m"] == pytest.approx(231.39, abs=50)


def test_maximum_is_in_interval_containing_1753_utc():
    frame, _ = power.parse_json(_real())
    peak_end = frame[V.GHI].idxmax()
    # the interval ending at 18:00 covers [17:00, 18:00), which contains solar noon 17:53
    assert peak_end == pd.Timestamp("2023-06-21 18:00", tz="UTC")
    assert peak_end - pd.Timedelta(hours=1) <= pd.Timestamp("2023-06-21 17:53", tz="UTC") < peak_end
    assert frame[V.GHI].max() == pytest.approx(937.12)
    # values are not shifted or rescaled: the value stamped 17 is the one labelled 18:00
    raw = json.loads(_real())["properties"]["parameter"]["ALLSKY_SFC_SW_DWN"]["2023062117"]
    assert frame.loc[pd.Timestamp("2023-06-21 18:00", tz="UTC"), V.GHI] == raw


def test_fill_values_become_nan_and_real_values_survive():
    frame, _ = power.parse_json(_merged())
    assert len(frame) == 48
    first, second = frame.iloc[:24], frame.iloc[24:]
    assert not first.isna().any().any()
    assert second.isna().all().all()
    assert (frame.fillna(0) > -900).all().all()  # no -999 left anywhere
    assert second.index[0] == pd.Timestamp("2026-09-01 01:00", tz="UTC")


def test_fixture_through_fetch_range_drops_nothing_and_cites_url():
    server = Server(_ok())
    ad, _ = _adapter(server)
    data = ad.fetch_range(CHICAGO, dt.date(2023, 6, 21), dt.date(2023, 6, 21), ALL)
    assert len(data.frame) == 24
    assert data.raw_obs is False
    assert data.meta["url"] == server.urls[0]
    assert data.meta["retrieved_utc"]
    assert data.meta["interval_label"] == "interval_end"
    assert data.meta["api_version"]
    assert data.meta["cache_hit"] is False


def test_unparseable_replies_raise_format_error():
    for bad in (b"not json", b"{}", b'{"properties": {"parameter": {"ALLSKY_SFC_SW_DWN": {}}}}'):
        with pytest.raises(PowerFormatError):
            power.parse_json(bad)
    doc = json.loads(_real())
    doc["properties"]["parameter"]["ALLSKY_SFC_SW_DWN"] = {"2023-06-21": 1.0}
    with pytest.raises(PowerFormatError):
        power.parse_json(json.dumps(doc).encode())


# --- request URL -----------------------------------------------------------------------


def test_year_request_url_is_exactly_section_2_3():
    assert power.build_year_url(41.98, -87.90, 2023) == (
        "https://power.larc.nasa.gov/api/temporal/hourly/point"
        "?parameters=ALLSKY_SFC_SW_DWN,ALLSKY_SFC_SW_DNI,ALLSKY_SFC_SW_DIFF&community=RE"
        "&longitude=-87.90&latitude=41.98&start=20230101&end=20231231"
        "&format=JSON&time-standard=UTC"
    )


def test_point_is_rounded_to_hundredths_in_url_and_key():
    site = Site(lat=41.98123, lon=-87.89876, elevation_m=0.0, tz_offset_h=-6.0, name="x")
    server = Server(_ok())
    ad, _ = _adapter(server)
    ad.fetch_year(site, 2023, ALL)
    assert "&longitude=-87.90&latitude=41.98&" in server.urls[0]
    assert power.location_key(41.98123, -87.89876) == "+41.98,-87.90"


def test_fetch_year_requests_the_whole_year():
    server = Server(_ok())
    ad, _ = _adapter(server)
    ad.fetch_year(CHICAGO, 2023, ALL)
    assert server.urls == [power.build_year_url(41.98, -87.90, 2023)]


# --- retries ---------------------------------------------------------------------------


def test_429_then_200_succeeds_after_a_backoff():
    server = Server(httpx.Response(429), _ok())
    ad, sleeps = _adapter(server)
    data = ad.fetch_year(CHICAGO, 2023, ALL)
    assert len(data.frame) == 24
    assert len(server.urls) == 2
    assert server.urls[0] == server.urls[1]
    assert sleeps == [2.0]


def test_5xx_is_retried_and_retry_after_is_honoured_up_to_a_cap():
    server = Server(
        httpx.Response(503, headers={"Retry-After": "7"}),
        httpx.Response(429, headers={"Retry-After": "9999"}),
        _ok(),
    )
    ad, sleeps = _adapter(server)
    assert len(ad.fetch_year(CHICAGO, 2023, ALL).frame) == 24
    assert sleeps == [7.0, power.MAX_RETRY_AFTER_S]


def test_three_failures_raise_source_unavailable():
    server = Server(httpx.Response(429), httpx.Response(500), httpx.Response(503))
    ad, sleeps = _adapter(server)
    with pytest.raises(SourceUnavailable, match="3 attempts"):
        ad.fetch_year(CHICAGO, 2023, ALL)
    assert len(server.urls) == 3
    assert len(sleeps) == 2  # no sleep after the last attempt
    assert issubclass(SourceUnavailable, MeteoManError)


def test_network_errors_count_as_failures():
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    ad = PowerAdapter(
        client=httpx.Client(transport=httpx.MockTransport(boom)),
        now=lambda: NOW,
        sleep=lambda s: None,
    )
    with pytest.raises(SourceUnavailable, match="ConnectError"):
        ad.fetch_year(CHICAGO, 2023, ALL)


def test_client_error_is_not_retried():
    server = Server(httpx.Response(404))
    ad, sleeps = _adapter(server)
    with pytest.raises(SourceUnavailable, match="HTTP 404"):
        ad.fetch_year(CHICAGO, 2023, ALL)
    assert len(server.urls) == 1
    assert sleeps == []


def test_failed_year_is_not_cached(tmp_path):
    cache = RawCache(tmp_path)
    ad, _ = _adapter(Server(httpx.Response(500)), cache)
    with pytest.raises(SourceUnavailable):
        ad.fetch_year(CHICAGO, 2023, ALL)
    assert cache.get("power", "+41.98,-87.90", 2023, None) is None


# --- cache (D10) -----------------------------------------------------------------------


def test_second_fetch_year_makes_no_http_request(tmp_path):
    cache = RawCache(tmp_path)
    server = Server(_ok())
    ad, _ = _adapter(server, cache)
    first = ad.fetch_year(CHICAGO, 2023, ALL)
    second = ad.fetch_year(CHICAGO, 2023, ALL)
    assert len(server.urls) == 1
    assert first.meta["cache_hit"] is False
    assert second.meta["cache_hit"] is True
    pd.testing.assert_frame_equal(first.frame, second.frame)
    # citation data survives the cache: request URL and the original retrieval time
    assert second.meta["url"] == first.meta["url"] == server.urls[0]
    assert second.meta["retrieved_utc"] == first.meta["retrieved_utc"]
    side = cache.sidecar("power", "+41.98,-87.90", 2023)
    assert side is not None and side["retrieved_utc"] == first.meta["retrieved_utc"]


def test_cache_is_keyed_by_point_and_year(tmp_path):
    cache = RawCache(tmp_path)
    server = Server(_ok())
    ad, _ = _adapter(server, cache)
    ad.fetch_year(CHICAGO, 2023, ALL)
    other = Site(lat=40.0, lon=-80.0, elevation_m=0.0, tz_offset_h=-5.0, name="o")
    ad.fetch_year(other, 2023, ALL)
    ad.fetch_year(CHICAGO, 2022, ALL)
    assert len(server.urls) == 3


def test_all_fill_year_is_empty_and_not_cached(tmp_path):
    cache = RawCache(tmp_path)
    server = Server(_ok(_fill()))
    ad, _ = _adapter(server, cache)
    data = ad.fetch_year(CHICAGO, 2023, ALL)
    assert data.frame.empty
    assert set(data.frame.columns) == set(ALL)
    assert cache.get("power", "+41.98,-87.90", 2023, None) is None
    ad.fetch_year(CHICAGO, 2023, ALL)
    assert len(server.urls) == 2  # asked again: nothing was cached


def test_recent_year_cache_expires_after_a_day(tmp_path):
    """A year that ended less than latency + 90 days ago is not permanent (D10)."""
    cache = RawCache(tmp_path)
    now = dt.datetime(2026, 4, 15, tzinfo=dt.UTC)
    # year 2025 ended 104 days ago: more than 90, but less than 120 + 90, so it still expires
    server = Server(_ok())
    ad, _ = _adapter(server, cache, now=now)
    ad.fetch_year(CHICAGO, 2025, ALL)
    key = "+41.98,-87.90"
    side = cache.sidecar("power", key, 2025)
    assert side is not None
    old = (dt.datetime.now(dt.UTC) - dt.timedelta(hours=25)).isoformat(timespec="seconds")
    cache.put("power", key, 2025, _real(), {**side, "retrieved_utc": old})
    ad.fetch_year(CHICAGO, 2025, ALL)
    assert len(server.urls) == 2


def test_old_year_cache_is_permanent(tmp_path):
    cache = RawCache(tmp_path)
    server = Server(_ok())
    ad, _ = _adapter(server, cache)
    ad.fetch_year(CHICAGO, 2023, ALL)
    side = cache.sidecar("power", "+41.98,-87.90", 2023)
    old = (dt.datetime.now(dt.UTC) - dt.timedelta(days=400)).isoformat(timespec="seconds")
    cache.put("power", "+41.98,-87.90", 2023, _real(), {**side, "retrieved_utc": old})
    ad.fetch_year(CHICAGO, 2023, ALL)
    assert len(server.urls) == 1


# --- clamp to published data -----------------------------------------------------------


def test_latest_available_date_is_120_days_back():
    assert power.latest_available_date(NOW) == dt.date(2026, 8, 11)
    with pytest.raises(ValueError):
        power.latest_available_date(dt.datetime(2026, 12, 9))


def test_current_year_end_is_clamped():
    server = Server(_ok())
    ad, _ = _adapter(server)
    ad.fetch_year(CHICAGO, 2026, ALL)
    assert "&start=20260101&end=20260811&" in server.urls[0]


def test_past_year_end_is_not_clamped():
    server = Server(_ok())
    ad, _ = _adapter(server)
    ad.fetch_year(CHICAGO, 2025, ALL)
    assert "&start=20250101&end=20251231&" in server.urls[0]


def test_rows_after_the_clamp_are_dropped():
    server = Server(_ok(_merged()))
    now = dt.datetime(2026, 12, 29, tzinfo=dt.UTC)  # latest available: 2026-08-31
    ad, _ = _adapter(server, now=now)
    # fixture holds 2023-06-21 and 2026-09-01 stamps; year 2023 clamp is the full year, so
    # use a range whose clamp falls between the two days
    data = ad.fetch_range(CHICAGO, dt.date(2026, 8, 1), dt.date(2026, 9, 30), ALL)
    assert data.frame.index.max() <= pd.Timestamp("2026-09-01 00:00", tz="UTC")
    assert "&end=20260831&" in server.urls[0]


def test_nothing_published_sends_no_request_and_is_not_cached(tmp_path, caplog):
    cache = RawCache(tmp_path)
    server = Server(_ok())
    now = dt.datetime(2026, 3, 1, tzinfo=dt.UTC)  # latest available: 2025-11-01
    ad, _ = _adapter(server, cache, now=now)
    with caplog.at_level(logging.WARNING, logger="meteoman.sources.power"):
        data = ad.fetch_year(CHICAGO, 2026, ALL)
    assert server.urls == []
    assert data.frame.empty and set(data.frame.columns) == set(ALL)
    assert data.meta["cache_hit"] is False
    assert "nothing published" in caplog.text
    assert not (tmp_path / "power").exists()
    # fetch_range beyond the clamp is also request-free
    assert ad.fetch_range(CHICAGO, dt.date(2026, 1, 1), dt.date(2026, 1, 2), ALL).frame.empty
    assert server.urls == []


# --- protocol, years, arguments ----------------------------------------------------------


def test_adapter_satisfies_the_protocol_and_metadata():
    ad = PowerAdapter(client=httpx.Client(), now=lambda: NOW)
    assert isinstance(ad, SourceAdapter)
    assert ad.name == "power" and ad.kind is SourceKind.SOLAR
    assert ad.variables == {V.GHI, V.DNI, V.DHI}
    assert "{version}" in ad.attribution and "{date}" in ad.attribution


def test_available_years_start_in_2001():
    ad = PowerAdapter(now=lambda: NOW)
    assert ad.available_years(CHICAGO) == range(2001, 2027)


def test_year_outside_coverage_is_rejected_without_a_request():
    server = Server(_ok())
    ad, _ = _adapter(server)
    for year in (2000, 2027):
        with pytest.raises(ValueError, match="POWER covers"):
            ad.fetch_year(CHICAGO, year, ALL)
    assert server.urls == []


def test_unknown_variable_is_rejected():
    ad, _ = _adapter(Server(_ok()))
    with pytest.raises(ValueError, match="does not provide"):
        ad.fetch_year(CHICAGO, 2023, frozenset({V.GHI, V.DRY_BULB}))


def test_variable_subset_limits_the_columns():
    ad, _ = _adapter(Server(_ok()))
    data = ad.fetch_year(CHICAGO, 2023, frozenset({V.GHI}))
    assert list(data.frame.columns) == [V.GHI]


def test_values_are_in_wh_m2_unchanged():
    ad, _ = _adapter(Server(_ok()))
    f = ad.fetch_year(CHICAGO, 2023, ALL).frame
    assert np.isfinite(f.to_numpy(float)).all()
    assert (f[V.GHI] >= 0).all()
    assert f[V.DNI].max() > 700 and f[V.DHI].max() < f[V.GHI].max()
