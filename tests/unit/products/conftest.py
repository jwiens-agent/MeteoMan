"""Speed-up for the product tests: memoise the (pure, slow) pvlib solar calls.

The synthetic fake adapters and the pipeline compute the same solar position and clear-sky
series for the same site and grid again and again (every test builds the same years). Both
functions are deterministic, so caching their results changes no value, only the run time.
"""

from __future__ import annotations

import functools

import pandas as pd
import pytest

_CACHE: dict = {}


def _memoise(fn, tag):
    @functools.wraps(fn)
    def wrapper(grid, *args, **kwargs):
        key = (
            tag,
            grid.tz is None,
            grid.asi8.tobytes(),
            args,
            tuple(sorted(kwargs.items())),
        )
        hit = _CACHE.get(key)
        if hit is None:
            hit = _CACHE[key] = fn(grid, *args, **kwargs)
        out: pd.DataFrame = hit.copy()
        return out

    return wrapper


@pytest.fixture(autouse=True)
def _cached_solar(monkeypatch):
    import importlib

    import meteoman.solar as solar
    import meteoman.solar.split as split

    qc = importlib.import_module("meteoman.preprocess.qc")

    interval_sun = _memoise(split.interval_sun, "sun")
    monkeypatch.setattr(split, "interval_sun", interval_sun)
    monkeypatch.setattr(qc, "interval_sun", interval_sun)
    monkeypatch.setattr(solar, "clear_sky", _memoise(solar.clear_sky, "cs"))
