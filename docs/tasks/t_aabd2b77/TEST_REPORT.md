# T11 GHCNh adapter — TEST_REPORT

## Sandbox results (fresh `uv sync --locked`, developer head 5382576 + tester test file)
- `uv run ruff check .` clean; `ruff format --check .` clean; `scripts/check_licenses.py` OK (46 packages).
- `uv run pytest -q`: see final line below (developer-only run: 1740 passed, 8 skipped, 3 deselected; with my 8 tests: 1748 passed, 8 skipped, 3 deselected).
- Developer's `tests/unit/sources/test_ghcnh.py`: 90 passed (part of the full suite).
- Live: `uv run pytest -m live tests/live/test_ghcnh_live.py -s -q` -> `2 passed` (not skipped).
  `GHCNh USW00094846 2025: 13532 reports` (> 8 000).

## Tester cases (tests/unit/sources/test_ghcnh_tester.py, 8 passed)
| Criterion | Test | Result |
|---|---|---|
| 1 fixture values (dup, SPECI, SYNOP), compared with independent csv read | test_fixture_values_match_independent_csv_read | pass |
| 2 units (°C, hPa→Pa) | same test (T, DP, pressure×100, wind) | pass |
| 3 reordered header | test_reordered_header_identical (fully reversed) | pass |
| 4 missing column → NaN | test_missing_column_is_nan_not_error (all visibility columns removed) | pass |
| 5 source codes unchanged | test_every_variable_has_unchanged_source_code | pass |
| 6 precip only period 1, no precipitation_N_hour | test_precip_only_hourly_and_no_n_hour_columns | pass |
| 7 404 empty typed frame | test_404_gives_same_typed_schema | pass |
| 8 regularise passes after dropping `*_source_code` | test_regularise_accepts_frame_without_source_codes_unchanged | pass |
| 9 live > 8 000 reports | live test, 13532 | pass |
| cache | test_cache_hit_on_second_fetch_keyed_by_station | pass |

Uncovered criteria: none. Handoff: accurate and followable; no problems found.

## CI (exact head)
See the PR #29 checks and the card handoff for the exact-head `ci` run; it is not repeated here.
