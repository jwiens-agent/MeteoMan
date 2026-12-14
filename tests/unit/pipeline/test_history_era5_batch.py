"""History pipeline with the real ERA5 adapter on a fake CDS client: one request per job."""

from __future__ import annotations

import datetime as dt

import pytest
from support.era5_fake import BatchClient
from support.synth import CHICAGO, make_registry

from meteoman.core.cache import RawCache
from meteoman.pipeline import build_history
from meteoman.sources.era5 import Era5Adapter
from meteoman.sources.registry import SourceRegistry

pytestmark = pytest.mark.usefixtures("t32_rules")

NOW = dt.datetime(2026, 3, 10, 12, 0, tzinfo=dt.UTC)


def _registry(client, cache):
    base = make_registry()
    era5 = Era5Adapter(client, cache=cache, now=lambda: NOW)
    return SourceRegistry.fakes(station=base.station, reanalysis=era5, solar=base.solar)


def test_multi_year_reanalysis_job_makes_one_cds_request_then_none(tmp_path):
    cache = RawCache(tmp_path)
    client = BatchClient()
    years = range(2019, 2022)
    events: list[tuple[str, float]] = []
    build_history(
        CHICAGO,
        years,
        "reanalysis",
        _registry(client, cache),
        progress=lambda s, f: events.append((s, f)),
    )
    assert len(client.calls) == 1  # was one request per year
    stages = [s for s, _ in events]
    assert any(s.startswith("fetch: waiting for the CDS") for s in stages)
    fractions = [f for _, f in events]
    assert fractions == sorted(fractions)
    # the bar moves when the request is sent and again when it returns
    fetch = sorted({f for s, f in events if s.startswith("fetch")})
    assert len(fetch) >= 3

    again = _registry(client, cache)
    build_history(CHICAGO, years, "reanalysis", again)
    assert len(client.calls) == 1  # all cache hits


def test_registry_without_batch_method_still_goes_year_by_year():
    # the synthetic fake has no fetch_years: the per-year loop is unchanged
    registry = make_registry()
    assert not hasattr(registry.reanalysis, "fetch_years")
    hist = build_history(CHICAGO, range(2022, 2023), "reanalysis", registry)
    assert hist.stats.mode == "reanalysis"
