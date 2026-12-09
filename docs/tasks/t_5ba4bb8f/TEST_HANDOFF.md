# T10 test handoff: station catalog and time-zone lookup

Branch `feat/t10-stations`, PR "T10: Station catalog and time-zone lookup" (draft). Card t_5ba4bb8f.

## Setup
```
cd <repo checkout of feat/t10-stations>
uv sync --locked
```

## Full suite (CI command) and expected count
```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
```
Expected: ruff clean, licence check passes, pytest ends with `1592 passed, 8 skipped, 1 deselected` (the deselected one is the live test).
**37 tests** (`tests/unit/stations/`: 23 in `test_catalog.py`, 14 in `test_timezone.py`);
the developer's total is recorded in the PR description / hand-off summary.
Only `tests/unit/stations/test_stations_tester.py` may be added by the tester.

## Test cases (acceptance criteria of PLAN T10)
Fixtures: `tests/fixtures/ghcnh/station-list.csv` (49 real stations) and `inventory.txt` (1 834 real rows),
produced by `scripts/record/ghcnh_catalog.py`.

| # | What | Input | Expected | Criterion |
|---|---|---|---|---|
| 1 | Exact ID first | `search("USW00094846")` and lower-case | only/first `USW00094846` | search ranking |
| 2 | ICAO / WMO | `search("KORD")`, `search("72530")` | `["USW00094846"]` each | search by ICAO/WMO |
| 3 | Name prefix before word/substring | `search("chicago", 50)`; `search("madrid", 50)` | all names starting `CHICAGO` precede the rest (`PORT CHICAGO` later); `VALMADRID` is last for madrid | search ranking |
| 4 | Nearby order and radius | O'Hare (41.9603, −87.9317), 30 km | first hit O'Hare at 0 km; ascending distances; all ≤ 30; Midway 24.4 km, DuPage 27.4, Meigs 28.1 included; set equals a brute-force scan using an independent formula | nearby |
| 5 | Radius cut | radius = d(O'Hare, Midway) ± 0.01 km | Midway in / out | nearby |
| 6 | Completeness, hand-checked | `completeness("USW00094866", 1970)` | 3264/8760 = 0.37260 (Meigs; counts 558 504 558 541 558 540 5) | completeness |
| 7 | Completeness with capping and leap year | `completeness("USW00094846", 2024)` | exactly 1.0 (every month capped; 8784 h) | completeness |
| 8 | Time zones | Chicago, Madrid, Mumbai, Kathmandu, Adelaide | −6, +1, +5.5, +5.75, +9.5 (also Honolulu −10, Dublin 0, Sydney +10) | time zone |
| 9 | Ocean fallback | (0, −30), (−40, −120) | −2.0 and −8.0 with `OceanTimeZoneWarning` ("round") | time zone |
| 10 | Cache | `Catalog.load(cache, MockTransport client)` twice | first call: 2 requests (list, inventory); second call: **0 requests** | cache |
| 11 | Live test | `uv run pytest -m live tests/live/test_ghcnh_catalog_live.py -q` (network, ~15 s, 93 MB download) | `1 passed` (not skipped) | live test |

## Edge cases and failure paths (all in the unit tests)
- HTTP 503 or a connection error → `StationCatalogError`, nothing cached.
- Cache entries older than 30 days are re-downloaded.
- Malformed inventory line / station list without required columns → `StationCatalogError`.
- List rows without usable coordinates are skipped; elevation `-999.9` → `None`.
- Stations without inventory rows have `por_start`/`por_end` = `None`.
- Antimeridian distance (179.9 E vs 179.9 W = 22.2 km), out-of-range lat/lon → `ValueError`.
- Live test is marked `live`, so CI deselects it (`addopts = "-m 'not live and not external'"`).

## Other changes to check
- `git diff main -- docs/DATA_LICENSING.md`: only the Decision column (`(b)`, `exclude`, `yes`, `approved`, `approved`, `approved`, `yes`) and the line "Owner decisions recorded 2026-12-09 (all recommendations approved)." change.
- `git diff main --stat` shows no change to `pyproject.toml`, `uv.lock`, `src/meteoman/sources/era5.py`.
