"""Tester cases for ERA5 batching: call counts, cache compatibility, R2 clamp, credentials."""

from __future__ import annotations

import datetime as dt
import json

import pandas as pd
import pytest
from support.era5_fake import csv_for

from meteoman.core.cache import RawCache
from meteoman.core.model import Site
from meteoman.sources import era5
from meteoman.sources.era5 import CdsRequestError, Era5Adapter

SITE = Site(lat=50.03, lon=8.54, elevation_m=110.0, tz_offset_h=1.0, name="Frankfurt")
ALL = frozenset(era5.PROVIDED)
NOW = dt.datetime(2026, 3, 10, 12, 0, tzinfo=dt.UTC)


class Fake:
    def __init__(self, fail_over=None, msg="cost limits exceeded"):
        self.calls = []
        self.fail_over = fail_over
        self.msg = msg

    def retrieve(self, dataset, request):
        self.calls.append(request["date"])
        a, b = request["date"].split("/")
        if self.fail_over is not None and int(b[:4]) - int(a[:4]) + 1 > self.fail_over:
            raise CdsRequestError(f"CDS request failed: {self.msg}")
        return csv_for(request)


def ad(client, cache, now=NOW):
    return Era5Adapter(client, cache=cache, now=lambda: now)


def test_t1_fifteen_years_one_call(tmp_path):
    c = Fake()
    ad(c, RawCache(tmp_path)).fetch_years(SITE, list(range(2011, 2026)), ALL)
    assert c.calls == ["2011-01-01/2025-12-31"]


def test_t2_cached_years_make_two_calls(tmp_path):
    cache = RawCache(tmp_path)
    w = Fake()
    for y in (2011, 2012, 2013, 2017):
        ad(w, cache).fetch_year(SITE, y, ALL)
    c = Fake()
    ad(c, cache).fetch_years(SITE, list(range(2011, 2026)), ALL)
    assert c.calls == ["2014-01-01/2016-12-31", "2018-01-01/2025-12-31"]


@pytest.mark.parametrize("msg", ["request too large", "cost limits exceeded", "limit exceeded"])
def test_t3_size_error_splits_then_succeeds(tmp_path, msg):
    cache = RawCache(tmp_path)
    c = Fake(fail_over=1, msg=msg)
    got = ad(c, cache).fetch_years(SITE, [2020, 2021, 2022, 2023], ALL)
    assert sorted(got) == [2020, 2021, 2022, 2023]
    assert len(c.calls) <= 7
    assert cache.years("era5", era5.location_key(SITE.lat, SITE.lon)) == [2020, 2021, 2022, 2023]
    for y, d in got.items():
        assert set(d.frame.index.year) == {y}


def test_t4_always_failing_terminates(tmp_path):
    c = Fake(fail_over=0)
    with pytest.raises(CdsRequestError):
        ad(c, RawCache(tmp_path)).fetch_years(SITE, [2020, 2021, 2022], ALL)
    assert len(c.calls) <= 5


def test_t5_batched_read_by_fetch_year_and_reverse(tmp_path):
    cache = RawCache(tmp_path)
    c = Fake()
    got = ad(c, cache).fetch_years(SITE, [2021, 2022], ALL)
    n = len(c.calls)
    for y in (2021, 2022):
        one = ad(c, cache).fetch_year(SITE, y, ALL)
        assert one.meta["cache_hit"] is True
        pd.testing.assert_frame_equal(one.frame, got[y].frame, check_exact=True)
    assert len(c.calls) == n
    c2 = Fake()
    ad(c2, cache).fetch_year(SITE, 2023, ALL)
    ad(c2, cache).fetch_years(SITE, [2022, 2023, 2024], ALL)
    assert c2.calls == ["2023-01-01/2023-12-31", "2024-01-01/2024-12-31"]


def test_t6_latency_clamp_not_cached_forever(tmp_path):
    cache = RawCache(tmp_path)
    c = Fake()
    ad(c, cache).fetch_years(SITE, [2025, 2026], ALL)
    assert c.calls == ["2025-01-01/2026-03-03"]
    c2 = Fake()
    ad(c2, cache, NOW + dt.timedelta(days=1)).fetch_years(SITE, [2025, 2026], ALL)
    assert c2.calls == ["2026-01-01/2026-03-04"]


def test_t7_no_credentials_in_sidecars(tmp_path, monkeypatch):
    monkeypatch.setenv("CDSAPI_KEY", "SECRET-TESTER-KEY-123")
    ad(Fake(), RawCache(tmp_path)).fetch_years(SITE, [2021, 2022], ALL)
    side = [p for p in tmp_path.rglob("*") if p.is_file() and p.suffix == ".json"]
    assert side
    for p in side:
        assert "SECRET-TESTER-KEY-123" not in p.read_text()
        json.loads(p.read_text())
