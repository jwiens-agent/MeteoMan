# T10: Station catalog and time-zone lookup (owner guide)

Kanban card: t_5ba4bb8f

## What changed and why
MeteoMan needs to let a user find a NOAA GHCNh weather station and know its time zone. This adds:
- `meteoman.stations.Catalog`: downloads NOAA's station list and the (93 MB) inventory once, reduces the inventory to a small per-station/year summary of how complete each year is, caches both for 30 days, and offers `search`, `nearby` and `get`.
- `meteoman.stations.standard_offset_h(lat, lon)`: the standard-time UTC offset (no daylight saving) of a point. The zone comes from `timezonefinder`, the offsets from the locked `tzdata` package (same answer on every machine), using the current UTC year (Asunción is -3 since 2025). Open ocean gives `round(lon/15)` and a warning.
- A recorded 49-station fixture, the recording script, a live test, and the owner's licensing decisions written into `docs/DATA_LICENSING.md` §8.

PLAN T10 says "owner approval before merge": please look at the manual check below, then approve.

## How to run on the Mac
```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan
git fetch && git checkout feat/t10-stations && uv sync --locked
uv run pytest -q tests/unit/stations          # 72 passed
uv run pytest -m live tests/live/test_ghcnh_catalog_live.py -q   # needs network, ~15 s, 1 passed
```

## Manual check (search a station, nearby, a time zone)
Needs network; the first run downloads about 93 MB and takes about 15 seconds, the second is instant (cache in the temp folder below).
```
mkdir -p /tmp/meteoman-cache && uv run python - <<'PY'
from pathlib import Path
from meteoman.core.cache import RawCache
from meteoman.stations import Catalog, standard_offset_h
c = Catalog.load(RawCache(Path("/tmp/meteoman-cache")))
print([s.id for s in c.search("chicago ohare", 3)])
o = c.get("USW00094846")
print([(n.station.id, round(n.distance_km, 1)) for n in c.nearby(o.lat, o.lon, 30, 5)])
print(standard_offset_h(27.72, 85.32), standard_offset_h(0, -30))
PY
```
Expected:
1. First line starts with `USW00094846` (Chicago O'Hare).
2. Second line lists `('USW00094846', 0.0)` first, then nearer-to-farther stations, all ≤ 30 km.
3. Third line prints `5.75` (Kathmandu), then a warning about "no time zone ... using round(lon/15)" and `-2.0`.
Run it a second time: it finishes in a second or two without downloading.

## Files worth reading, in order
1. `src/meteoman/stations/catalog.py`: download, inventory reduction (completeness = Σ min(count, hours in month) / hours in year), search ranking, nearby.
2. `src/meteoman/stations/timezone.py`: D21 offset rule and ocean fallback.
3. `tests/unit/stations/test_catalog.py`, `test_timezone.py`: the acceptance tests.
4. `scripts/record/ghcnh_catalog.py` and `tests/fixtures/ghcnh/*`: how the small fixtures were produced.
5. `tests/live/test_ghcnh_catalog_live.py`: the live check (marked `live`, never run in CI).
6. `docs/DATA_LICENSING.md`: the Decision column only.

## Decisions I made (not spelled out in the plan)
- Offset rule: smaller of the January and July offsets. Same as D21 (`utcoffset − dst` where `dst == 0`) except it also gives the right answer for Dublin, whose tzdata uses negative DST.
- Ocean test uses `timezone_at_land`; the plain `timezone_at` returns `Etc/GMT±N` for ocean and would never warn.
- Cache slots: `stations/station-list` and `stations/summary`, both under the fixed year slot 0. The raw 93 MB inventory is not stored, only the summary; both have the 30-day TTL.
- Search rank: exact ID, exact WMO/ICAO, name prefix, word prefix in the name, ID prefix, name substring, ISO code; ties by longer record then ID. (Round 1: an exact ID is still first, but a name such as CANBERRA now beats Canadian `CAN…` IDs for "can".)
- `country` is the 2-letter station-ID prefix (as the plan says); the list's ISO code is kept separately as `iso_code`.

## Known limits / not tested
- Station POR is whole years (first and last year with data), not months.
- Search is a linear scan over ~50 000 stations, fine for one query at a time.
- The live test and the manual check depend on NOAA being reachable; the fixtures are a snapshot taken 2026-12-09.
- No API or UI endpoint yet; this is the library layer only.

## Round 1 (review fixes)
- The full GHCNh list has about 38,900 stations; the live test and manual check search that list.
- Time zones: Asunción was wrong (-4 instead of -3) because fixed 2024 dates were used. Now the current UTC year is used and rules come from the `tzdata` package, not the Mac's zoneinfo. Check: `uv run python -c "from meteoman.stations import standard_offset_h as f; print(f(-25.28,-57.63), f(-25.28,-57.63,year=2024))"` prints `-3.0 -4.0`.
- Malformed station-list or summary rows now raise `StationCatalogError` that names the row.
- `tests/unit/test_ci_skeleton_tester.py` lists the allowed runtime dependencies; `tzdata` was added there (one line), since the plan now needs it as a direct dependency.
- Unit tests: 72 in `tests/unit/stations`; full suite 1627 passed, 8 skipped.
