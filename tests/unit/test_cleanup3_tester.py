"""Tester scenarios for Cleanup 3 (own pinned-now cases, hand-written sidecars)."""

from __future__ import annotations

import datetime as dt
import json
import sys
import warnings
from pathlib import Path

import pytest

HERE = Path(__file__).parent
for sub in ("sources", "epw"):
    sys.path.insert(0, str(HERE / sub))

from canned import canned_hourly  # noqa: E402
from test_era5 import ALL as ERA5_ALL  # noqa: E402
from test_era5 import SITE as ERA5_SITE  # noqa: E402
from test_era5 import FakeClient, _csv_days  # noqa: E402
from test_ghcnh import ALL as GH_ALL  # noqa: E402
from test_ghcnh import ORD, client_for, fixture_bytes  # noqa: E402
from test_ghcnh import SITE as GH_SITE  # noqa: E402

from meteoman.core import errors  # noqa: E402
from meteoman.core import variables as v  # noqa: E402
from meteoman.core.cache import RawCache, entry_retrieved  # noqa: E402
from meteoman.epw import DataPeriod, from_hourly, write_epw  # noqa: E402
from meteoman.epw import fields as f  # noqa: E402
from meteoman.sources import era5, ghcnh, power  # noqa: E402
from meteoman.sources.era5 import Era5Adapter  # noqa: E402
from meteoman.sources.ghcnh import GhcnhAdapter  # noqa: E402

KEY = era5.location_key(ERA5_SITE.lat, ERA5_SITE.lon)


def utc(*a):
    return dt.datetime(*a, tzinfo=dt.UTC)


def era5_at(cache, client, now):
    return Era5Adapter(client, cache=cache, now=lambda: now)


def gh_at(cache, calls, now):
    return GhcnhAdapter(client=client_for(fixture_bytes(), calls), cache=cache, now=lambda: now)


def era5_side_path(cache, year):
    return cache.root / "era5" / KEY / f"{year}.json"


# ---- item 1: ERA5 ------------------------------------------------------------------------
def test_era5_partial_year_refetched_exactly_once_then_permanent(tmp_path):
    cache = RawCache(tmp_path)
    client = FakeClient(_csv_days("2023-01-01", 3))
    era5_at(cache, client, utc(2023, 8, 15)).fetch_year(ERA5_SITE, 2023, ERA5_ALL)
    assert json.loads(era5_side_path(cache, 2023).read_text())["end"] == "2023-08-08"
    now = utc(2024, 5, 1)  # > 90 d after year end
    assert (
        era5_at(cache, client, now).fetch_year(ERA5_SITE, 2023, ERA5_ALL).meta["cache_hit"] is False
    )
    for _ in range(3):
        assert era5_at(cache, client, now).fetch_year(ERA5_SITE, 2023, ERA5_ALL).meta["cache_hit"]
    assert len(client.calls) == 2


def test_era5_final_year_is_permanent_across_a_decade(tmp_path):
    cache = RawCache(tmp_path)
    client = FakeClient(_csv_days("2023-01-01", 3))
    era5_at(cache, client, utc(2024, 4, 15)).fetch_year(ERA5_SITE, 2023, ERA5_ALL)
    assert json.loads(era5_side_path(cache, 2023).read_text())["end"] == "2023-12-31"
    assert (
        era5_at(cache, client, utc(2034, 1, 1))
        .fetch_year(ERA5_SITE, 2023, ERA5_ALL)
        .meta["cache_hit"]
    )
    assert len(client.calls) == 1


def test_era5_final_but_retrieved_inside_grace_expires_after_a_day(tmp_path):
    cache = RawCache(tmp_path)
    client = FakeClient(_csv_days("2023-01-01", 3))
    era5_at(cache, client, utc(2024, 2, 1)).fetch_year(ERA5_SITE, 2023, ERA5_ALL)  # not > 97 d
    assert (
        era5_at(cache, client, utc(2024, 2, 1, 12))
        .fetch_year(ERA5_SITE, 2023, ERA5_ALL)
        .meta["cache_hit"]
    )
    assert (
        not era5_at(cache, client, utc(2024, 2, 3))
        .fetch_year(ERA5_SITE, 2023, ERA5_ALL)
        .meta["cache_hit"]
    )


@pytest.mark.parametrize(
    "edit",
    [
        lambda s: s.pop("end"),
        lambda s: s.update(end="2023-12-30"),
        lambda s: s.update(end="not-a-date"),
        lambda s: s.pop("retrieved_utc"),
        lambda s: s.update(retrieved_utc="2024-04-15T00:00:00"),
        lambda s: s.update(retrieved_utc="2040-01-01T00:00:00+00:00"),
    ],
)
def test_era5_hand_written_bad_sidecars_miss(tmp_path, edit):
    cache = RawCache(tmp_path)
    client = FakeClient(_csv_days("2023-01-01", 3))
    now = utc(2024, 4, 15)
    era5_at(cache, client, now).fetch_year(ERA5_SITE, 2023, ERA5_ALL)
    p = era5_side_path(cache, 2023)
    side = json.loads(p.read_text())
    edit(side)
    p.write_text(json.dumps(side))
    assert not era5_at(cache, client, now).fetch_year(ERA5_SITE, 2023, ERA5_ALL).meta["cache_hit"]
    assert len(client.calls) == 2


def test_era5_good_hand_written_sidecar_hits_without_request(tmp_path):
    cache = RawCache(tmp_path)
    client = FakeClient(_csv_days("2023-01-01", 3))
    now = utc(2024, 4, 15)
    era5_at(cache, client, now).fetch_year(ERA5_SITE, 2023, ERA5_ALL)
    p = era5_side_path(cache, 2023)
    side = json.loads(p.read_text())
    side["end"] = "2023-12-31"
    side["retrieved_utc"] = "2024-06-01T00:00:00+02:00"  # aware, non-UTC offset
    p.write_text(json.dumps(side))
    assert (
        era5_at(cache, client, utc(2030, 1, 1))
        .fetch_year(ERA5_SITE, 2023, ERA5_ALL)
        .meta["cache_hit"]
    )
    assert len(client.calls) == 1


# ---- item 2: GHCNh -------------------------------------------------------------------------
def seed_gh(cache, year, stamp):
    cache.put("ghcnh", ORD, year, fixture_bytes(), {"url": "seed", "retrieved_utc": stamp})


def test_ghcnh_partial_year_refetched_once(tmp_path):
    cache = RawCache(tmp_path)
    seed_gh(cache, 2023, utc(2023, 9, 1).isoformat())
    calls: list[str] = []
    ad = gh_at(cache, calls, utc(2024, 6, 1))
    assert ad.fetch_year(GH_SITE, 2023, GH_ALL).meta["cache_hit"] is False
    assert ad.fetch_year(GH_SITE, 2023, GH_ALL).meta["cache_hit"] is True
    assert ad.fetch_year(GH_SITE, 2023, GH_ALL).meta["cache_hit"] is True
    assert len(calls) == 1


def test_ghcnh_final_year_permanent(tmp_path):
    cache = RawCache(tmp_path)
    seed_gh(cache, 2023, utc(2024, 4, 5).isoformat())  # > 90 d after Jan 1 2024
    calls: list[str] = []
    assert gh_at(cache, calls, utc(2036, 1, 1)).fetch_year(GH_SITE, 2023, GH_ALL).meta["cache_hit"]
    assert calls == []


def test_ghcnh_recent_stamp_expires_after_a_day(tmp_path):
    cache = RawCache(tmp_path)
    seed_gh(cache, 2023, utc(2024, 2, 1).isoformat())
    calls: list[str] = []
    assert (
        gh_at(cache, calls, utc(2024, 2, 1, 12)).fetch_year(GH_SITE, 2023, GH_ALL).meta["cache_hit"]
    )
    assert (
        not gh_at(cache, calls, utc(2024, 2, 3)).fetch_year(GH_SITE, 2023, GH_ALL).meta["cache_hit"]
    )


@pytest.mark.parametrize("stamp", ["2024-04-05T00:00:00", "2099-01-01T00:00:00+00:00", ""])
def test_ghcnh_bad_stamps_miss(tmp_path, stamp):
    cache = RawCache(tmp_path)
    seed_gh(cache, 2023, stamp)
    calls: list[str] = []
    assert (
        not gh_at(cache, calls, utc(2036, 1, 1)).fetch_year(GH_SITE, 2023, GH_ALL).meta["cache_hit"]
    )
    assert len(calls) == 1


# ---- item 3: hierarchy ---------------------------------------------------------------------
def test_error_hierarchy_isinstance():
    for exc in (
        era5.CdsRequestError("x"),
        era5.Era5FormatError("x"),
        ghcnh.GhcnhError("x"),
        ghcnh.GhcnhFormatError("x"),
    ):
        assert isinstance(exc, errors.SourceUnavailable)
        assert isinstance(exc, errors.MeteoManError)
    assert isinstance(era5.Era5FormatError("x"), ValueError)
    assert isinstance(ghcnh.GhcnhFormatError("x"), ValueError)
    assert not isinstance(era5.CredentialsMissing(), errors.SourceUnavailable)
    assert power.SourceUnavailable is errors.SourceUnavailable


def test_real_ghcnh_http_failure_raises_source_unavailable(tmp_path):
    ad = GhcnhAdapter(client=client_for(500), cache=None, now=lambda: utc(2024, 1, 1))
    ad_sleep = getattr(ghcnh, "BACKOFF_S", None)
    ghcnh.BACKOFF_S = 0.0
    try:
        with pytest.raises(errors.SourceUnavailable):
            ad.fetch_year(GH_SITE, 2023, GH_ALL)
    finally:
        ghcnh.BACKOFF_S = ad_sleep


# ---- item 4: future stamp ------------------------------------------------------------------
def test_future_stamp_boundary():
    now = utc(2030, 1, 1, 12)
    assert entry_retrieved(
        {"retrieved_utc": (now + dt.timedelta(minutes=4)).isoformat()}, now, 2010
    )
    assert (
        entry_retrieved({"retrieved_utc": (now + dt.timedelta(minutes=6)).isoformat()}, now, 2010)
        is None
    )
    # a past, non-future stamp for an old year is a hit
    assert entry_retrieved({"retrieved_utc": utc(2020, 1, 1).isoformat()}, now, 2010)


# ---- item 6: warnings ----------------------------------------------------------------------
def test_ghcnh_parse_emits_no_warnings(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        ghcnh.parse_psv(fixture_bytes(), GH_ALL)


# ---- item 7: EPW ceiling -------------------------------------------------------------------
def test_epw_ceiling_line_77777():
    h = canned_hourly()
    h.values[v.CEILING] = [22000.0, 21999.0, 22000.5]
    epw = from_hourly(
        __import__("test_writer").SITE, h, data_periods=[DataPeriod((1, 1), (1, 1), "Sunday")]
    )
    rows = [r.split(",") for r in write_epw(epw, check=False).splitlines()[8:]]
    idx = [fld.column for fld in f.FIELDS].index(v.CEILING)
    assert [r[idx] for r in rows] == ["77777", "21999", "77777"]
    assert len(rows[0]) == 35
    assert list(epw.data[v.CEILING]) == [22000.0, 21999.0, 22000.5]
