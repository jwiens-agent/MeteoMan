"""Live check of the GHCNh catalog against NOAA NCEI (T10). Never run in CI.

Run locally:  uv run pytest -m live tests/live/test_ghcnh_catalog_live.py
Downloads the station list (~2 MB) and streams the inventory (~93 MB); takes about 15 seconds.
"""

from __future__ import annotations

import pytest

from meteoman.core.cache import RawCache
from meteoman.stations import Catalog, standard_offset_h

pytestmark = pytest.mark.live


def test_live_catalog_search_nearby_and_cache(tmp_path):
    cache = RawCache(tmp_path)
    catalog = Catalog.load(cache)

    assert len(catalog) > 10_000
    ohare = catalog.get("USW00094846")
    assert (ohare.icao, ohare.wmo_id, ohare.country) == ("KORD", "72530", "US")
    assert ohare.por_start is not None and ohare.por_start <= 1950
    assert ohare.por_end is not None and ohare.por_end >= 2024

    assert catalog.search("USW00094846")[0].id == "USW00094846"
    assert catalog.search("KORD")[0].id == "USW00094846"
    assert catalog.search("chicago ohare")[0].id == "USW00094846"

    near = catalog.nearby(ohare.lat, ohare.lon, 50.0, limit=10)
    assert near[0].station.id == "USW00094846" and len(near) == 10
    assert [n.distance_km for n in near] == sorted(n.distance_km for n in near)

    assert catalog.completeness("USW00094846", 2023) > 0.9  # a full recent year
    assert standard_offset_h(ohare.lat, ohare.lon) == -6.0

    # the second load comes from the cache and gives the same catalog
    again = Catalog.load(cache)
    assert len(again) == len(catalog)
    assert again.completeness("USW00094846", 2023) == pytest.approx(
        catalog.completeness("USW00094846", 2023)
    )
