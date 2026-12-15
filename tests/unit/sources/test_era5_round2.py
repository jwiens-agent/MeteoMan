"""Round 2: transport errors never split; no malformed CDS reply is ever cached."""

from __future__ import annotations

import datetime as dt
import io
import logging
import sys
import types
import zipfile

import pytest
from support.era5_fake import BatchClient

from meteoman.core.cache import RawCache
from meteoman.core.model import Site
from meteoman.sources import era5
from meteoman.sources.era5 import CdsRequestError, CdsTransportError, Era5Adapter, Era5FormatError

SITE = Site(lat=50.03, lon=8.54, elevation_m=110.0, tz_offset_h=1.0, name="Frankfurt")
ALL = frozenset(era5.PROVIDED)
KEY = era5.location_key(SITE.lat, SITE.lon)
NOW = dt.datetime(2026, 3, 10, 12, 0, tzinfo=dt.UTC)
DUMMY_KEY = "dummy-key-0f8e7d6c-DO-NOT-LEAK"


def _adapter(client, cache=None):
    return Era5Adapter(client, cache=cache, now=lambda: NOW)


def _fake_cdsapi(monkeypatch, exc):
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


def _transport_cases():
    import requests

    return [
        requests.exceptions.ChunkedEncodingError("response too large, cost limit"),
        requests.exceptions.ContentDecodingError("too large to decode"),
        requests.exceptions.ConnectionError("request too large"),
        requests.exceptions.Timeout("too large"),
        FileNotFoundError("cost of the temporary file"),
        OSError("request too large"),
    ]


@pytest.mark.parametrize("exc", _transport_cases(), ids=lambda e: type(e).__name__)
def test_any_non_http_oserror_is_one_retrieve_no_split(tmp_path, monkeypatch, caplog, exc):
    calls = _fake_cdsapi(monkeypatch, exc)
    adapter = _adapter(era5.CdsApiClient(), RawCache(tmp_path))
    with caplog.at_level(logging.INFO), pytest.raises(CdsTransportError):
        adapter.fetch_years(SITE, [2019, 2020, 2021], ALL)
    assert calls == ["2019-01-01/2021-12-31"]
    assert not [r for r in caplog.records if "splitting" in r.getMessage()]


def test_chunked_encoding_error_with_too_large_text_makes_one_retrieve(
    tmp_path, monkeypatch, caplog
):
    import requests

    calls = _fake_cdsapi(
        monkeypatch, requests.exceptions.ChunkedEncodingError("Connection broken: too large")
    )
    with caplog.at_level(logging.INFO), pytest.raises(CdsTransportError):
        _adapter(era5.CdsApiClient(), RawCache(tmp_path)).fetch_years(SITE, [2019, 2020], ALL)
    assert len(calls) == 1
    assert not [r for r in caplog.records if "splitting" in r.getMessage()]


def test_http_error_with_size_text_still_splits(tmp_path, monkeypatch, caplog):
    import requests

    calls = _fake_cdsapi(monkeypatch, requests.exceptions.HTTPError("403: request too large"))
    with caplog.at_level(logging.INFO), pytest.raises(CdsRequestError):
        _adapter(era5.CdsApiClient(), RawCache(tmp_path)).fetch_years(SITE, [2019, 2020, 2021], ALL)
    assert calls == ["2019-01-01/2021-12-31", "2019-01-01/2019-12-31"]
    assert [r for r in caplog.records if "splitting" in r.getMessage()]


def test_http_429_control_does_not_split(tmp_path, monkeypatch):
    import requests

    calls = _fake_cdsapi(
        monkeypatch, requests.exceptions.HTTPError("429 Too Many Requests: rate limit")
    )
    with pytest.raises(CdsRequestError):
        _adapter(era5.CdsApiClient(), RawCache(tmp_path)).fetch_years(SITE, [2019, 2020], ALL)
    assert len(calls) == 1


def test_non_oserror_cds_failure_is_not_transport(monkeypatch):
    _fake_cdsapi(monkeypatch, Exception("the request is too large"))
    with pytest.raises(CdsRequestError) as info:
        era5.CdsApiClient().retrieve("d", {"date": "2020-01-01/2020-01-02"})
    assert not isinstance(info.value, CdsTransportError)


# --- malformed replies -------------------------------------------------------------------


class Mangle(BatchClient):
    """A fake whose reply text goes through ``fn`` (bytes -> bytes)."""

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def retrieve(self, dataset, request):
        return self.fn(super().retrieve(dataset, request))


def _lines(payload: bytes) -> list[str]:
    return payload.decode().splitlines(keepends=True)


def _drop_last_field(payload: bytes) -> bytes:
    # the row of 2021-01-01 00:00 loses its last field (longitude)
    out = []
    for line in _lines(payload):
        if line.startswith("2021-01-01 00:00:00"):
            line = line.rstrip("\n").rsplit(",", 1)[0] + "\n"
        out.append(line)
    return "".join(out).encode()


def _drop_longitude_value(payload: bytes) -> bytes:
    # a "valid_time" is present but the longitude cell is empty (row keeps its field count)
    out = []
    for line in _lines(payload):
        if line.startswith("2021-01-01 00:00:00"):
            line = line.rstrip("\n").rsplit(",", 1)[0] + ",\n"
        out.append(line)
    return "".join(out).encode()


def _replace_first(payload: bytes, old: str, new: str) -> bytes:
    return payload.decode().replace(old, new, 1).encode()


def _bad_date(payload: bytes) -> bytes:
    return _replace_first(payload, "2021-01-02 00:00:00", "2021-02-30T00:00:00")


def _bad_t2m(payload: bytes) -> bytes:
    out = []
    for line in _lines(payload):
        if line.startswith("2021-01-01 05:00:00"):
            f = line.rstrip("\n").split(",")
            f[4] = "warm"  # t2m column
            line = ",".join(f) + "\n"
        out.append(line)
    return "".join(out).encode()


def _bad_utf8(payload: bytes) -> bytes:
    return payload + b"\xff\xfe\n"


def _corrupt_zip(payload: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("reply.csv", payload)
    return buf.getvalue()[:-10]


def _infinite_lat(payload: bytes) -> bytes:
    out = []
    for line in _lines(payload):
        if line.startswith("2021-01-01 00:00:00"):
            line = line.replace(",50.0,8.5", ",inf,8.5")
        out.append(line)
    return "".join(out).encode()


@pytest.mark.parametrize(
    "fn",
    [
        _drop_last_field,
        _drop_longitude_value,
        _bad_date,
        _bad_t2m,
        _bad_utf8,
        _corrupt_zip,
        _infinite_lat,
    ],
    ids=lambda f: f.__name__,
)
def test_malformed_reply_raises_format_error_and_caches_nothing_for_the_year(tmp_path, fn):
    cache = RawCache(tmp_path)
    with pytest.raises(Era5FormatError):
        _adapter(Mangle(fn), cache).fetch_years(SITE, [2020, 2021], ALL)
    assert 2021 not in cache.years("era5", KEY)
    # nothing from the broken year; whatever was cached must read back as valid
    for year in cache.years("era5", KEY):
        era5.parse_csv(cache.get("era5", KEY, year, None))


@pytest.mark.parametrize("fn", [_drop_last_field, _bad_date, _bad_t2m], ids=lambda f: f.__name__)
def test_malformed_reply_through_fetch_year_is_a_format_error(tmp_path, fn):
    cache = RawCache(tmp_path)
    with pytest.raises(Era5FormatError):
        _adapter(Mangle(fn), cache).fetch_year(SITE, 2021, ALL)
    assert cache.years("era5", KEY) == []


def test_row_missing_its_last_field_names_the_row():
    text = "valid_time,t2m,latitude\n2020-01-01 00:00:00,1.0,50.0\n2020-01-01 01:00:00,2.0\n"
    with pytest.raises(Era5FormatError, match="row 3 has 2 field"):
        era5.split_csv_by_year(text)


def test_row_with_extra_field_is_refused():
    with pytest.raises(Era5FormatError, match="row 2"):
        era5.split_csv_by_year("valid_time,t2m\n2020-01-01 00:00:00,1.0,9\n")


def test_mixed_naive_and_z_times_parse_and_are_cached(tmp_path):
    def mixed(payload: bytes) -> bytes:
        out = []
        for i, line in enumerate(_lines(payload)):
            if i % 2 == 0 and not line.startswith("valid_time"):
                line = line.replace(" ", "T", 1).replace(":00:00,", ":00:00Z,", 1)
            out.append(line)
        return "".join(out).encode()

    cache = RawCache(tmp_path)
    got = _adapter(Mangle(mixed), cache).fetch_years(SITE, [2020, 2021], ALL)
    assert cache.years("era5", KEY) == [2020, 2021]
    assert all(str(d.frame.index.tz) == "UTC" for d in got.values())
    assert len(got[2021].frame) == 365 * 24


def test_leap_day_is_valid_and_feb_30_is_not():
    ok = "valid_time,t2m\n2020-02-29 00:00:00,1.0\n"
    assert sorted(era5.split_csv_by_year(ok)) == [2020]
    with pytest.raises(Era5FormatError):
        era5.parse_csv(
            b"valid_time,t2m,d2m,sp,msl,u10,v10,tp,tcc,ssrd,strd,latitude,longitude\n"
            b"2021-02-30T00:00:00,1,1,1,1,1,1,1,1,1,1,50,8\n"
        )
