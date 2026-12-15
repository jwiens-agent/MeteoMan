"""ERA5 batched fetch: one CDS request per run of uncached years (offline, fake client)."""

from __future__ import annotations

import datetime as dt
import json
import logging

import pandas as pd
import pytest
from support.era5_fake import BatchClient, csv_for

from meteoman.core.cache import RawCache
from meteoman.core.model import Site
from meteoman.sources import era5
from meteoman.sources.era5 import (
    CdsRequestError,
    CdsTransportError,
    Era5Adapter,
    Era5FormatError,
    is_size_error,
    split_csv_by_year,
)

SITE = Site(lat=50.03, lon=8.54, elevation_m=110.0, tz_offset_h=1.0, name="Frankfurt")
ALL = frozenset(era5.PROVIDED)
KEY = era5.location_key(SITE.lat, SITE.lon)
NOW = dt.datetime(2026, 3, 10, 12, 0, tzinfo=dt.UTC)  # latest available date: 2026-03-03
DUMMY_KEY = "dummy-key-0f8e7d6c-DO-NOT-LEAK"


def _cache(path):
    path.mkdir(parents=True, exist_ok=True)
    return RawCache(path)


def _adapter(client, cache=None, now=NOW):
    return Era5Adapter(client, cache=cache, now=lambda: now)


def test_15_uncached_years_make_one_request(tmp_path):
    client = BatchClient()
    cache = RawCache(tmp_path)
    got = _adapter(client, cache).fetch_years(SITE, range(2011, 2026), ALL)
    assert len(client.calls) == 1
    assert client.dates == ["2011-01-01/2025-12-31"]
    assert sorted(got) == list(range(2011, 2026))
    assert cache.years("era5", KEY) == list(range(2011, 2026))
    for year, data in got.items():
        assert data.frame.index.min().year == year == data.frame.index.max().year
        assert data.meta["cache_hit"] is False


def test_cached_years_split_the_runs(tmp_path):
    cache = RawCache(tmp_path)
    warm = _adapter(BatchClient(), cache)
    warm.fetch_years(SITE, [2011, 2012, 2013, 2017], ALL)  # runs 2011-2013 and 2017: 2 calls
    client = BatchClient()
    got = _adapter(client, cache).fetch_years(SITE, range(2011, 2026), ALL)
    assert client.dates == ["2014-01-01/2016-12-31", "2018-01-01/2025-12-31"]
    assert [y for y, d in got.items() if d.meta["cache_hit"]] == [2011, 2012, 2013, 2017]


def test_second_call_is_all_cache_hits(tmp_path):
    cache = RawCache(tmp_path)
    client = BatchClient()
    ad = _adapter(client, cache)
    ad.fetch_years(SITE, range(2020, 2023), ALL)
    again = ad.fetch_years(SITE, range(2020, 2023), ALL)
    assert len(client.calls) == 1
    assert all(d.meta["cache_hit"] for d in again.values())


def test_too_large_error_splits_in_half_down_to_what_fits(tmp_path, caplog):
    client = BatchClient(max_years=2)
    cache = RawCache(tmp_path)
    with caplog.at_level(logging.WARNING, logger=era5.log.name):
        got = _adapter(client, cache).fetch_years(SITE, range(2018, 2023), ALL)  # 5 years
    assert client.dates == [
        "2018-01-01/2022-12-31",  # rejected
        "2018-01-01/2019-12-31",  # 2 years, fits
        "2020-01-01/2022-12-31",  # 3 years, rejected
        "2020-01-01/2020-12-31",
        "2021-01-01/2022-12-31",
    ]
    assert sorted(got) == [2018, 2019, 2020, 2021, 2022]
    assert cache.years("era5", KEY) == [2018, 2019, 2020, 2021, 2022]
    for year in got:
        assert got[year].frame.index.year.unique().tolist() == [year]
    splits = [r.getMessage() for r in caplog.records if "splitting" in r.getMessage()]
    assert len(splits) == 2 and "2018-2022" in splits[0]


@pytest.mark.parametrize("text", ["cost limits exceeded", "Request too large", "limit exceeded"])
def test_cost_and_limit_wording_counts_as_a_size_error(text):
    assert is_size_error(CdsRequestError(text))


@pytest.mark.parametrize("text", ["rate limit hit", "Too many requests", "licence not accepted"])
def test_other_errors_are_not_size_errors(text):
    assert not is_size_error(CdsRequestError(text))
    assert not is_size_error(ValueError("too large"))


@pytest.mark.parametrize(
    "text",
    [
        "HTTPSConnectionPool(host='cds'): Max retries exceeded with url: /x",
        "request exceeds nothing in particular",
        "over the limit of patience",
    ],
)
def test_loose_wording_is_not_a_size_error(text):
    assert not is_size_error(CdsRequestError(text))
    assert not is_size_error(CdsTransportError(f"too large {text}"))


def _fake_cdsapi(monkeypatch, exc):
    """Install a fake ``cdsapi`` whose client raises ``exc``; returns the call list."""
    import sys
    import types

    calls: list[str] = []

    class Client:
        def __init__(self, **kwargs):
            pass

        def retrieve(self, dataset, request, target):
            calls.append(request["date"])
            raise exc

    monkeypatch.setitem(sys.modules, "cdsapi", types.SimpleNamespace(Client=Client))
    monkeypatch.setenv(era5.KEY_VAR, DUMMY_KEY)
    return calls


def test_connection_failure_through_the_real_wrapper_is_one_retrieve_and_no_split(
    tmp_path, monkeypatch, caplog
):
    import requests

    msg = (
        "HTTPSConnectionPool(host='cds.climate.copernicus.eu', port=443): "
        "Max retries exceeded with url: /api/retrieve/v1 (Caused by NewConnectionError)"
    )
    calls = _fake_cdsapi(monkeypatch, requests.exceptions.ConnectionError(msg))
    adapter = _adapter(era5.CdsApiClient(), RawCache(tmp_path))
    with caplog.at_level(logging.INFO), pytest.raises(CdsTransportError, match="Max retries"):
        adapter.fetch_years(SITE, [2019, 2020, 2021], ALL)
    assert calls == ["2019-01-01/2021-12-31"]
    assert not [r for r in caplog.records if "splitting" in r.getMessage()]


def test_size_rejection_through_the_real_wrapper_still_splits(tmp_path, monkeypatch, caplog):
    calls = _fake_cdsapi(monkeypatch, Exception("the request is too large for the CDS"))
    adapter = _adapter(era5.CdsApiClient(), RawCache(tmp_path))
    with caplog.at_level(logging.INFO), pytest.raises(CdsRequestError):
        adapter.fetch_years(SITE, [2019, 2020, 2021], ALL)
    # 3 years -> 1 + 2 -> the first single year (2019) fails and is raised: 2 calls
    assert calls == ["2019-01-01/2021-12-31", "2019-01-01/2019-12-31"]
    assert [r for r in caplog.records if "splitting" in r.getMessage()]


def test_other_error_is_raised_without_splitting(tmp_path):
    client = BatchClient(max_years=1, error="required licences not accepted")
    with pytest.raises(CdsRequestError, match="licences"):
        _adapter(client, RawCache(tmp_path)).fetch_years(SITE, range(2018, 2022), ALL)
    assert len(client.calls) == 1


def test_split_ends_with_single_year_error_and_never_loops(tmp_path):
    client = BatchClient(max_years=0)  # even one year is "too large"
    with pytest.raises(CdsRequestError):
        _adapter(client, RawCache(tmp_path)).fetch_years(SITE, range(2018, 2022), ALL)
    # 4 years -> 2+2 -> the first 2 -> 1+1 -> the first single year raises: 3 calls, then stop
    assert client.dates == [
        "2018-01-01/2021-12-31",
        "2018-01-01/2019-12-31",
        "2018-01-01/2018-12-31",
    ]


def test_batched_entries_are_read_back_by_fetch_year(tmp_path):
    cache = RawCache(tmp_path)
    client = BatchClient()
    ad = _adapter(client, cache)
    batched = ad.fetch_years(SITE, range(2021, 2024), ALL)
    for year in (2021, 2022, 2023):
        single = ad.fetch_year(SITE, year, ALL)
        assert single.meta["cache_hit"] is True
        pd.testing.assert_frame_equal(single.frame, batched[year].frame)
        assert single.meta["elevation_estimate_m"] == batched[year].meta["elevation_estimate_m"]
        assert single.meta["retrieved_utc"] == batched[year].meta["retrieved_utc"]
    assert len(client.calls) == 1


def test_batched_values_equal_the_per_year_path(tmp_path):
    batch = _adapter(BatchClient(), _cache(tmp_path / "a")).fetch_years(
        SITE, range(2021, 2024), ALL
    )
    for year in (2021, 2022, 2023):
        single = _adapter(BatchClient(), _cache(tmp_path / "b")).fetch_year(SITE, year, ALL)
        pd.testing.assert_frame_equal(single.frame, batch[year].frame, check_exact=True)
        assert single.meta["elevation_estimate_m"] == batch[year].meta["elevation_estimate_m"]
        assert (single.meta["grid_lat"], single.meta["grid_lon"]) == (
            batch[year].meta["grid_lat"],
            batch[year].meta["grid_lon"],
        )


def test_per_year_entries_are_read_by_fetch_years(tmp_path):
    cache = RawCache(tmp_path)
    ad = _adapter(BatchClient(), cache)
    ad.fetch_year(SITE, 2021, ALL)
    client = BatchClient()
    got = _adapter(client, cache).fetch_years(SITE, [2021, 2022], ALL)
    assert client.dates == ["2022-01-01/2022-12-31"]
    assert got[2021].meta["cache_hit"] is True and got[2022].meta["cache_hit"] is False


def test_sidecars_have_the_per_year_shape_and_no_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("CDSAPI_KEY", f"777:{DUMMY_KEY}")
    batch_cache, single_cache = _cache(tmp_path / "a"), _cache(tmp_path / "b")
    _adapter(BatchClient(), batch_cache).fetch_years(SITE, [2021, 2022], ALL)
    _adapter(BatchClient(), single_cache).fetch_year(SITE, 2021, ALL)
    b = batch_cache.sidecar("era5", KEY, 2021)
    s = single_cache.sidecar("era5", KEY, 2021)
    assert b is not None and s is not None
    assert set(b) == set(s)
    assert b["url"] == s["url"] and b["dataset"] == s["dataset"]
    assert b["end"] == s["end"] == "2021-12-31"
    assert (b["grid_lat"], b["grid_lon"]) == (s["grid_lat"], s["grid_lon"]) == (50.0, 8.5)
    assert b["request"]["date"] == "2021-01-01/2022-12-31"  # what was really asked
    assert set(b["request"]) == set(s["request"])
    for p in (tmp_path / "a").rglob("*"):
        if p.is_file() and p.suffix == ".json":
            assert DUMMY_KEY not in p.read_text()
            json.loads(p.read_text())


def test_batched_payload_is_the_one_year_csv_text(tmp_path):
    cache = RawCache(tmp_path)
    _adapter(BatchClient(), cache).fetch_years(SITE, [2021, 2022], ALL)
    want = csv_for(era5.build_year_request(SITE.lat, SITE.lon, 2022))
    assert cache.get("era5", KEY, 2022, None) == want


def test_year_spanning_the_latency_is_clamped_and_not_kept_forever(tmp_path):
    cache = RawCache(tmp_path)
    client = BatchClient()
    got = _adapter(client, cache).fetch_years(SITE, [2025, 2026], ALL)
    assert client.dates == ["2025-01-01/2026-03-03"]  # clamped to latest_available_date
    assert got[2026].frame.index.max() == pd.Timestamp("2026-03-03 23:00", tz="UTC")
    side = cache.sidecar("era5", KEY, 2026)
    assert side is not None and side["end"] == "2026-03-03"
    # a day later the clamp has moved: the partial year is fetched again, 2025 is not
    later = NOW + dt.timedelta(days=1)
    client2 = BatchClient()
    again = _adapter(client2, cache, later).fetch_years(SITE, [2025, 2026], ALL)
    assert client2.dates == ["2026-01-01/2026-03-04"]
    assert again[2025].meta["cache_hit"] is True and again[2026].meta["cache_hit"] is False


def test_fully_unpublished_year_is_empty_sends_nothing_and_is_not_cached(tmp_path):
    now = dt.datetime(2026, 1, 3, 12, tzinfo=dt.UTC)  # latest available: 2025-12-27
    cache = RawCache(tmp_path)
    client = BatchClient()
    got = _adapter(client, cache, now).fetch_years(SITE, [2025, 2026], ALL)
    assert client.dates == ["2025-01-01/2025-12-27"]
    assert got[2026].frame.empty and got[2026].meta["request"] is None
    assert cache.years("era5", KEY) == [2025]
    # only unpublished years: no request at all
    client2 = BatchClient()
    only = _adapter(client2, _cache(tmp_path / "x"), now).fetch_years(SITE, [2026], ALL)
    assert client2.calls == [] and only[2026].frame.empty


def test_without_a_cache_still_one_request_per_run():
    client = BatchClient()
    got = _adapter(client).fetch_years(SITE, [2019, 2020, 2022], ALL)
    assert client.dates == ["2019-01-01/2020-12-31", "2022-01-01/2022-12-31"]
    assert sorted(got) == [2019, 2020, 2022]


def test_arguments_are_checked_before_any_request():
    client = BatchClient()
    with pytest.raises(ValueError):
        _adapter(client).fetch_years(SITE, [1939, 2020], ALL)
    with pytest.raises(ValueError):
        _adapter(client).fetch_years(SITE, [2020], frozenset({"nonsense"}))
    assert client.calls == []


def test_progress_reports_half_credit_while_waiting_then_full(tmp_path):
    events: list[tuple[float, int, str | None]] = []
    cache = RawCache(tmp_path)
    _adapter(BatchClient(), cache).fetch_years(SITE, [2020], ALL)
    _adapter(BatchClient(), cache).fetch_years(
        SITE, range(2019, 2023), ALL, lambda d, t, n: events.append((d, t, n))
    )
    assert events[0] == (1.0, 4, None)  # 2020 was cached
    assert events[1][0] == 1.0 + 1 / 2 and events[1][2] and "2019" in events[1][2]
    assert events[-1] == (4.0, 4, None)


def test_split_csv_by_year_keeps_lines_verbatim():
    text = "valid_time,t2m\n2020-12-31 23:00:00,1.10\n2021-01-01 00:00:00,2.2000\n"
    parts = split_csv_by_year(text)
    assert parts[2020] == b"valid_time,t2m\n2020-12-31 23:00:00,1.10\n"
    assert parts[2021] == b"valid_time,t2m\n2021-01-01 00:00:00,2.2000\n"


def test_split_csv_rejects_bad_input():
    with pytest.raises(Era5FormatError):
        split_csv_by_year("a,b\n1,2\n")
    with pytest.raises(Era5FormatError):
        split_csv_by_year("valid_time,t2m\nnonsense,2\n")
    with pytest.raises(Era5FormatError):
        split_csv_by_year("")


def test_year_missing_in_the_reply_raises_but_keeps_the_good_years(tmp_path):
    class Short(BatchClient):
        def retrieve(self, dataset, request):
            payload = super().retrieve(dataset, request).decode().splitlines(keepends=True)
            return "".join(x for x in payload if not x.startswith("2021-")).encode()

    cache = RawCache(tmp_path)
    with pytest.raises(Era5FormatError, match="no rows"):
        _adapter(Short(), cache).fetch_years(SITE, [2020, 2021, 2022], ALL)
    assert cache.years("era5", KEY) == [2020, 2022]  # the empty year is never cached


HEAD = "valid_time,t2m\n"


@pytest.mark.parametrize(
    "text, match",
    [
        ("valid_time,t2m\n2020-01-01 00:00:00,1.0\n", None),
        ("t2m,valid_time\n1.0\n", "field"),
        ("t2m,valid_time\n1.0,2020-01-01 00:00:00\n2.0,garbage\n", "valid_time"),
        ("t2m,u10\n1.0,2.0\n", "lacks columns"),
        (HEAD + "2021-01-01 00:00:00+02:00,1.0\n", "non-UTC offset"),
        (HEAD + "2021-01-01T00:00:00-05:00,1.0\n", "non-UTC offset"),
    ],
)
def test_malformed_csv_raises_era5_format_error(text, match):
    if match is None:  # control: a well-formed file is accepted
        assert sorted(split_csv_by_year(text)) == [2020]
        return
    with pytest.raises(Era5FormatError, match=match):
        split_csv_by_year(text)


def test_short_row_after_a_header_with_valid_time_in_column_two():
    text = "t2m,valid_time\n1.0,2020-01-01 00:00:00\n2.0\n"
    with pytest.raises(Era5FormatError, match="1 field"):
        split_csv_by_year(text)


def test_valid_time_in_a_later_column_is_found_by_csv_parsing():
    text = 't2m,valid_time\n"1,5",2020-12-31 23:00:00\n2.0,2021-01-01 00:00:00\n'
    assert sorted(split_csv_by_year(text)) == [2020, 2021]


def test_bom_header_is_accepted_and_the_piece_parses():
    full = csv_for({"date": "2020-12-31/2021-01-01"}).decode()
    parts = split_csv_by_year("\ufeff" + full)
    assert sorted(parts) == [2020, 2021]
    frame, _ = era5.parse_csv(parts[2021])
    assert frame.index.year.unique().tolist() == [2021]


@pytest.mark.parametrize(
    "stamp", ["2021-01-01 00:00:00", "2021-01-01T00:00:00Z", "2021-01-01T00:00:00+00:00"]
)
def test_utc_spellings_are_routed_by_year(stamp):
    assert sorted(split_csv_by_year(f"{HEAD}{stamp},1.0\n")) == [2021]


def test_offset_timestamp_is_refused_through_fetch_years(tmp_path):
    class Offset(BatchClient):
        def retrieve(self, dataset, request):
            text = super().retrieve(dataset, request).decode()
            return text.replace(":00:00,", ":00:00+02:00,").encode()

    cache = RawCache(tmp_path)
    with pytest.raises(Era5FormatError, match="non-UTC"):
        _adapter(Offset(), cache).fetch_years(SITE, [2020, 2021], ALL)
    assert cache.years("era5", KEY) == []
