"""Live ERA5 test (PLAN T13): one point, three days. Never runs in CI; skips without a key."""

from __future__ import annotations

import datetime as dt
import os

import pytest

from meteoman.core import variables as V
from meteoman.core.model import Site
from meteoman.sources.era5 import KEY_VAR, PROVIDED, Era5Adapter

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not os.environ.get(KEY_VAR), reason=f"{KEY_VAR} is not set"),
]


def test_live_three_day_fetch_chicago():
    site = Site(lat=41.98, lon=-87.90, elevation_m=200.0, tz_offset_h=-6.0, name="Chicago")
    data = Era5Adapter().fetch_range(
        site, dt.date(2023, 6, 20), dt.date(2023, 6, 22), frozenset(PROVIDED)
    )
    f = data.frame
    print(f"grid point used: {data.meta['grid_lat']}, {data.meta['grid_lon']}")
    assert len(f) == 72
    assert str(f.index.tz) == "UTC"
    assert f.index[0] == dt.datetime(2023, 6, 20, 0, tzinfo=dt.UTC)
    assert f.index[-1] == dt.datetime(2023, 6, 22, 23, tzinfo=dt.UTC)
    assert set(f.columns) == set(PROVIDED)
    assert not f.isna().any().any()
    assert (data.meta["grid_lat"], data.meta["grid_lon"]) == (42.0, -88.0)
    assert f[V.DRY_BULB].between(5, 40).all()
    assert f[V.PRESSURE].between(95000, 101000).all()
    assert f[V.GHI].max() > 500  # June midday at 42 N
    assert 100 < data.meta["elevation_estimate_m"] < 350  # Chicago is about 190 m
    # Accumulations are labelled with the END of the hour: nothing in the dark hours, and
    # the daily maximum falls near local noon (17-19 UTC at 88 W).
    assert f[V.GHI].loc["2023-06-21 04:00":"2023-06-21 09:00"].eq(0).all()
    assert 16 <= f[V.GHI].loc["2023-06-21"].idxmax().hour <= 20
    assert os.environ[KEY_VAR] not in repr(data.meta)
