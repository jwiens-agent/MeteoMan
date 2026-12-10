"""Synthetic sites, registries and station frames for pipeline tests (PLAN T18).

Nothing here reads the network. ``from support.synth import ...`` works because
``tests/`` is on ``sys.path`` (pytest rootdir conftest).
"""

from __future__ import annotations

import pandas as pd

from meteoman.core.model import Site
from meteoman.sources.fake import (
    FakeReanalysisAdapter,
    FakeSolarAdapter,
    FakeStationAdapter,
    synthetic_weather,
)
from meteoman.sources.registry import SourceRegistry

__all__ = [
    "ADELAIDE",
    "CHICAGO",
    "GREENWICH",
    "AUCKLAND",
    "make_registry",
    "synthetic_weather",
]

CHICAGO = Site(
    lat=41.98,
    lon=-87.91,
    elevation_m=201.8,
    tz_offset_h=-6.0,
    name="Chicago O'Hare",
    station_id="USW00094846",
)
ADELAIDE = Site(
    lat=-34.95,
    lon=138.52,
    elevation_m=4.0,
    tz_offset_h=9.5,
    name="Adelaide",
    station_id="ASN00023034",
)
GREENWICH = Site(
    lat=51.48,
    lon=0.0,
    elevation_m=46.0,
    tz_offset_h=0.0,
    name="Greenwich",
    station_id="UKM00003772",
)
AUCKLAND = Site(
    lat=-37.0,
    lon=174.8,
    elevation_m=7.0,
    tz_offset_h=12.0,
    name="Auckland",
    station_id="NZM00093110",
)


def make_registry(
    *,
    gaps: list[tuple[str, str]] | None = None,
    has_key: bool = True,
    station_frame: pd.DataFrame | None = None,
    solar_error: Exception | None = None,
    solar_fail_years: list[int] | None = None,
    bias_k: float = 1.5,
) -> SourceRegistry:
    """A registry of the synthetic fakes. ``gaps`` are UTC ``(start, end)`` station outages."""
    station = FakeStationAdapter(station_frame, gaps=gaps or [])
    era5 = FakeReanalysisAdapter(has_key=has_key, bias_k=bias_k)
    solar = FakeSolarAdapter(fail_with=solar_error, fail_years=solar_fail_years)
    return SourceRegistry.fakes(station=station, reanalysis=era5, solar=solar)
