# TEST_REPORT: T10 station catalog and time-zone lookup (card t_5ba4bb8f)

Developer head tested: 2b13a66. Tester file added: `tests/unit/stations/test_stations_tester.py` (18 cases, independent of the developer's helpers: own great-circle formula, own completeness computation from the fixture).

## Sandbox results (local, after `uv sync --locked`)
Commands:
- `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`
- `uv run pytest -m live tests/live/test_ghcnh_catalog_live.py -q -rs`

Results: ruff clean, format clean, licences `OK: 46 packages checked`. pytest: **1610 passed, 8 skipped, 1 deselected** (1592 developer + 18 tester). Live catalog test: **1 passed in 13.27 s**, not skipped.

| Criterion | Case(s) | Result |
|---|---|---|
| Fixture ~50 stations | test_fixture_is_trimmed (49 stations, inventory < 200 kB) | pass |
| Search: exact ID first | test_search_exact_id_ranks_first_even_with_other_matches | pass |
| Search: name prefix before others | test_search_name_prefix_precedes_non_prefix (chicago, madrid); no-match/limit | pass |
| Nearby ordering and radius | test_nearby_matches_independent_great_circle_scan (set equality, ascending, ≤ radius, empty ocean) | pass |
| Completeness, hand-checked | test_completeness_hand_checked_value (Meigs 1970 = 3264/8760); independent recompute for 3 station-years incl. leap year | pass |
| Time zones | Chicago −6, Madrid +1, Mumbai +5.5, Kathmandu +5.75, Adelaide +9.5 (no warnings) | pass |
| Ocean fallback | (0,−30) → −2, (−40,−120) → −8 with OceanTimeZoneWarning | pass |
| Cache, no second HTTP | test_second_load_uses_cache_without_http (MockTransport) | pass |
| Live test | see above | pass |
| DATA_LICENSING §8 | `git diff main` shows only the Decision column and the "Owner decisions recorded" line | pass (inspected) |
| No change to pyproject/uv.lock/era5.py | `git diff main --stat` lists none | pass |

Uncovered criteria: none.

## Handoff notes
Handoff was accurate and followable. Its expected total 1592 matches the pre-tester count.

## Exact-head CI
Round 0 head d804529: `ci` run 48422154504, success.
Round 1 code head 0a5a91d: `ci` run 48425919029, job `ci` conclusion success. The head after it only changes this report; the tester records the final-head run in the Round 1 section.
