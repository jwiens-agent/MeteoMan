"""Live NASA POWER test (PLAN T12): one point, two days. Never runs in CI; needs no key."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

from meteoman.core import variables as V
from meteoman.core.model import Site
from meteoman.sources.power import PROVIDED, PowerAdapter

pytestmark = pytest.mark.live

CHICAGO = Site(lat=41.98, lon=-87.90, elevation_m=200.0, tz_offset_h=-6.0, name="Chicago")


def test_live_two_day_fetch_chicago():
    data = PowerAdapter().fetch_range(
        CHICAGO, dt.date(2023, 6, 21), dt.date(2023, 6, 22), frozenset(PROVIDED)
    )
    f = data.frame
    assert len(f) == 48
    assert str(f.index.tz) == "UTC"
    assert f.index[0] == pd.Timestamp("2023-06-21 01:00", tz="UTC")
    assert f.index[-1] == pd.Timestamp("2023-06-23 00:00", tz="UTC")
    assert set(f.columns) == set(PROVIDED)
    assert not f.isna().any().any()
    # solar noon at 88 W is 17:53 UTC: the day's peak is the interval ending at 18:00
    assert f[V.GHI].loc["2023-06-21"].idxmax() == pd.Timestamp("2023-06-21 18:00", tz="UTC")
    assert f[V.GHI].max() > 800
    assert data.meta["url"].startswith("https://power.larc.nasa.gov/api/temporal/hourly/point?")
    assert data.meta["retrieved_utc"] and data.meta["api_version"]


def test_live_two_days_ending_at_latest_available_date():
    """POWER must hold real values at the clamp edge (PLAN R2)."""
    adapter = PowerAdapter()
    end = adapter.latest_available_date()
    start = end - dt.timedelta(days=1)
    data = adapter.fetch_range(CHICAGO, start, end, frozenset(PROVIDED))
    f = data.frame
    print(f"clamp window {start}..{end}; {int(f[V.GHI].notna().sum())} finite GHI values")
    assert len(f) == 48
    assert f[V.GHI].notna().all(), "values at the clamp edge are still fill: raise LATENCY_DAYS"
    assert f[V.GHI].max() > 0
