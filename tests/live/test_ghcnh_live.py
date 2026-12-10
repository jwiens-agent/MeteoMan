"""Live check of the GHCNh adapter against NOAA NCEI (T11). Never run in CI.

Run locally:  uv run pytest -m live tests/live/test_ghcnh_live.py -s
Downloads one by-year PSV (~12 MB) for Chicago O'Hare (USW00094846).
"""

from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

from meteoman.core import variables as V
from meteoman.core.cache import RawCache
from meteoman.core.model import Site
from meteoman.preprocess.regularise import regularise
from meteoman.sources.ghcnh import PROVIDED, GhcnhAdapter

pytestmark = pytest.mark.live

SITE = Site(
    lat=41.96,
    lon=-87.93,
    elevation_m=204.8,
    tz_offset_h=-6.0,
    name="Chicago O'Hare",
    station_id="USW00094846",
)


def test_live_recent_year_for_ohare(tmp_path):
    year = dt.datetime.now(dt.UTC).year - 1  # the last complete UTC year
    cache = RawCache(tmp_path)
    adapter = GhcnhAdapter(cache=cache)

    data = adapter.fetch_year(SITE, year, frozenset(PROVIDED))
    f = data.frame
    print(f"GHCNh {SITE.station_id} {year}: {len(f)} reports, qc_failed={data.meta['qc_failed']}")
    assert data.raw_obs is True and data.meta["cache_hit"] is False
    assert len(f) > 8_000
    assert str(f["obs_time_utc"].dtype) == "datetime64[ns, UTC]"
    assert f["obs_time_utc"].min() >= pd.Timestamp(f"{year}-01-01", tz="UTC")
    assert f["obs_time_utc"].max() < pd.Timestamp(f"{year + 1}-01-01", tz="UTC")
    assert set(f["report_type"]) >= {"FM15", "FM16"}
    assert f[V.DRY_BULB].dropna().between(-50, 50).all()
    assert f[V.DRY_BULB].notna().mean() > 0.9
    assert (f[V.DRY_BULB + "_source_code"] != "").mean() > 0.9

    # the frame goes through regularise once the source-code columns are dropped
    numeric = f.drop(columns=[c for c in f.columns if c.endswith("_source_code")])
    grid = pd.date_range(f"{year}-01-01T01:00:00Z", f"{year + 1}-01-01T00:00:00Z", freq="1h")
    reg = regularise(numeric, grid)
    assert reg.data.values[V.DRY_BULB].notna().mean() > 0.9

    # a second fetch is served from the cache
    again = adapter.fetch_year(SITE, year, frozenset(PROVIDED))
    assert again.meta["cache_hit"] is True and len(again.frame) == len(f)


def test_live_missing_year_gives_empty_typed_frame():
    data = GhcnhAdapter().fetch_year(SITE, 1900, frozenset(PROVIDED))
    assert len(data.frame) == 0 and data.meta["warnings"]
    assert str(data.frame["obs_time_utc"].dtype) == "datetime64[ns, UTC]"
