"""Tester round-2 checks: real CdsApiClient with fake cdsapi; whole-row validation."""

from __future__ import annotations

import datetime as dt
import logging
import sys
import types

import pytest
import requests
from support.era5_fake import csv_for

from meteoman.core.cache import RawCache
from meteoman.core.model import Site
from meteoman.sources import era5
from meteoman.sources.era5 import (
    CdsRequestError,
    CdsTransportError,
    Era5Adapter,
    Era5FormatError,
)

SITE = Site(lat=50.03, lon=8.54, elevation_m=110.0, tz_offset_h=1.0, name="Frankfurt")
ALL = frozenset(era5.PROVIDED)
NOW = dt.datetime(2026, 3, 10, 12, 0, tzinfo=dt.UTC)


def _adapter(client, cache):
    return Era5Adapter(client, cache=cache, now=lambda: NOW)


def _fake_cdsapi(monkeypatch, exc):
    calls = []

    class Client:
        def __init__(self, **kw):
            pass

        def retrieve(self, dataset, request, target):
            calls.append(request["date"])
            raise exc

    monkeypatch.setitem(sys.modules, "cdsapi", types.SimpleNamespace(Client=Client))
    monkeypatch.setenv(era5.KEY_VAR, "dummy-tester-key")
    return calls


@pytest.mark.parametrize(
    "exc",
    [
        requests.exceptions.ChunkedEncodingError("Connection broken: too large cost limit"),
        requests.exceptions.ContentDecodingError("too large"),
        requests.exceptions.SSLError("too large"),
        FileNotFoundError("cost limit"),
        OSError("request too large"),
        BrokenPipeError("too large"),
    ],
)
def test_non_http_oserror_one_retrieve_no_split(tmp_path, monkeypatch, caplog, exc):
    calls = _fake_cdsapi(monkeypatch, exc)
    adapter = _adapter(era5.CdsApiClient(), RawCache(tmp_path))
    with caplog.at_level(logging.DEBUG), pytest.raises(CdsTransportError):
        adapter.fetch_years(SITE, [2019, 2020, 2021], ALL)
    assert calls == ["2019-01-01/2021-12-31"]
    assert not [r for r in caplog.records if "splitting" in r.getMessage()]


def test_http_error_size_still_splits_and_429_does_not(tmp_path, monkeypatch):
    calls = _fake_cdsapi(monkeypatch, requests.HTTPError("403 Client Error: request too large"))
    with pytest.raises(CdsRequestError):
        _adapter(era5.CdsApiClient(), RawCache(tmp_path)).fetch_years(SITE, [2019, 2020], ALL)
    assert len(calls) > 1
    (tmp_path / "b").mkdir()
    calls2 = _fake_cdsapi(monkeypatch, requests.HTTPError("429 Too Many Requests rate limit"))
    with pytest.raises(CdsRequestError):
        _adapter(era5.CdsApiClient(), RawCache(tmp_path / "b")).fetch_years(SITE, [2019, 2020], ALL)
    assert len(calls2) == 1


def _good(years=(2020, 2021)):
    return csv_for({"date": f"{years[0]}-01-01/{years[-1]}-12-31"}).decode()


def _damage(kind):
    lines = _good().splitlines()
    hdr = lines[0].split(",")
    i = next(k for k, ln in enumerate(lines) if ln.startswith("2021-01-01"))
    row = lines[i].split(",")
    if kind == "missing_last":
        row = row[:-1]
    elif kind == "empty_lon":
        row[hdr.index("longitude")] = ""
    elif kind == "feb30":
        row[0] = "2021-02-30 00:00:00"
    elif kind == "nonnumeric":
        row[hdr.index("t2m")] = "abc"
    elif kind == "inf_lat":
        row[hdr.index("latitude")] = "inf"
    elif kind == "nan_lon":
        row[hdr.index("longitude")] = "nan"
    elif kind == "extra":
        row = row + ["1"]
    lines[i] = ",".join(row)
    return "\n".join(lines) + "\n"


@pytest.mark.parametrize(
    "kind", ["missing_last", "empty_lon", "feb30", "nonnumeric", "inf_lat", "nan_lon", "extra"]
)
def test_malformed_reply_not_cached_and_typed(tmp_path, kind):
    text = _damage(kind)

    class Bad:
        def retrieve(self, dataset, request):
            return text.encode()

    cache = RawCache(tmp_path)
    with pytest.raises(Era5FormatError):
        _adapter(Bad(), cache).fetch_years(SITE, [2020, 2021], ALL)
    assert 2021 not in cache.years("era5", era5.location_key(SITE.lat, SITE.lon))


def test_malformed_reply_through_real_client_is_format_error(tmp_path, monkeypatch):
    text = _damage("missing_last")

    class Client:
        def __init__(self, **kw):
            pass

        def retrieve(self, dataset, request, target):
            with open(target, "wb") as fh:
                fh.write(text.encode())

    monkeypatch.setitem(sys.modules, "cdsapi", types.SimpleNamespace(Client=Client))
    monkeypatch.setenv(era5.KEY_VAR, "dummy-tester-key")
    cache = RawCache(tmp_path)
    with pytest.raises(Era5FormatError):
        _adapter(era5.CdsApiClient(), cache).fetch_years(SITE, [2020, 2021], ALL)
    assert 2021 not in cache.years("era5", era5.location_key(SITE.lat, SITE.lon))


def test_valid_reply_still_caches_both_years(tmp_path):
    class Good:
        def retrieve(self, dataset, request):
            return csv_for(request)

    cache = RawCache(tmp_path)
    _adapter(Good(), cache).fetch_years(SITE, [2020, 2021], ALL)
    assert cache.years("era5", era5.location_key(SITE.lat, SITE.lon)) == [2020, 2021]
