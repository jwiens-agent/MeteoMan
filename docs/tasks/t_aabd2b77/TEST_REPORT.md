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

## Round 1 (tester, developer head d274cfc + tests/unit/sources/test_ghcnh_tester_r1.py)

### Sandbox results (fresh `uv sync --locked`)
- ruff check clean, `ruff format --check` clean, `check_licenses.py` OK (46 packages).
- `uv run pytest -q tests/unit/sources/test_ghcnh_tester_r1.py`: **35 passed, 1 FAILED**.
- Full suite: **1904 passed, 1 failed, 8 skipped, 5 deselected** (the one failure is mine, below).
- Live: `uv run pytest -m live tests/live/test_ghcnh_live.py -s -q` -> `2 passed` (not skipped; USW00094846 2025: 13532 reports).

### Items (own inputs, built PSV rows from the fixture header; no real sleeping, `sleep` injected)
| Item | Tests | Result |
|---|---|---|
| 1 HTML 200 not cached; then valid 200 cached | test_html_200_not_cached_and_valid_retry_is_cached | pass |
| 1 pre-seeded bad cache entry, complete year 2022, refetched, then real hit | test_bad_cache_entry_for_complete_year_is_refetched | pass |
| 2 Measurement_Code 4 for 220/221/222/223/347/348 -> NaN + counted; code 2 kept | test_accumulation_code_4_*, test_non_accumulation_code_kept | pass |
| 2 source 382 hours != 1 and QC `A` -> dropped, counted, not in qc_failed; 1 hour kept | test_382_hour_counts_and_quality_a, test_accumulation_meta_via_adapter | pass |
| 3 sky max incl. sky_condition, winner's source code | test_sky_max_picks_* | pass |
| 4 okta code 2 over code 1 (both orders) | test_sky_summation_okta_code_2_wins_over_1 | pass |
| 5 `FM12:...` -> FM12 (+ FM-15, METAR, SPECI, SYNOP, unknown) | test_report_types, test_report_type_in_parsed_frame | pass |
| 6 500,429,200 -> 3 attempts, 2 increasing sleeps; transport errors x3; 503 x3 raises; 404 -> empty, 1 call; 400/401/403/410 raise at once; created client closed, injected client left open | 8 tests | pass |
| 7 calm direction source = wind_speed source; non-calm keeps own | 2 tests | pass |
| NEW regression: sky parse when no summation has a `;` second code | test_sky_parses_when_no_summation_has_a_second_code | pass (after fix ff32f75; failed on a81141b) |

### Defect found (blocks PASS)
`parse_psv` raises `AttributeError: Can only use .str accessor with string values, not floating` from
`_sky_tenths` (ghcnh.py ~L293, summation branch of the okta-code-2 change): `text.str.split(";").str[1]`
is all-NaN (float dtype) whenever no row of a summation column contains `;`, and `.str.extract` then fails.
Repro: any PSV whose `sky_cover_summation_*` columns are empty or absent (a station-year without
summations), default variables. Input: one row with only `sky_cover_layer_1=BKN:06`, variables `{total_sky}` -> crash;
expected 7.5. It is not an unparsable-file case, so it is not caught as GhcnhFormatError. The fixture and the live
file both have `;` values in every summation column, so existing tests miss it. Fix: coerce to string (e.g.
`.astype("string")` / `.str.split(";", expand=True)` with column check) before `.str.extract`.
To keep other items independently checked, my sky tests fill every summation with `CLR:00;00`.

### Handoff
Followable and accurate except the missed crash above.

### CI (exact head)
Recorded in the card verdict.


### Round 1 re-test on ff32f75 (developer's fix for the defect above)
Sandbox (fresh `uv sync --locked`):
- `uv run pytest -q` -> 1905 passed, 1 failed, 8 skipped, 5 deselected. The one failure,
  tests/unit/test_ci_skeleton_tester.py::test_live_marker_collects_zero_and_exits_zero, is unrelated to T11
  (a subprocess test that takes ~142 s alone here); re-run alone it passed (1 passed). Treated as a
  load-related flake in the sandbox, not a T11 defect.
- `uv run pytest -q tests/unit/sources/test_ghcnh_tester_r1.py tests/unit/sources/test_ghcnh.py` -> 166 passed
  (includes test_sky_parses_when_no_summation_has_a_second_code, now passing).
- `uv run pytest -q -m live tests/live/test_ghcnh_live.py -rs` -> 2 passed, none skipped.
The defect is fixed; items 1-8 still pass. No test changes were needed; this section only updates the report.
Exact-head CI result is recorded in the card verdict.
