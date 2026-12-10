# T11 — GHCNh observation adapter: test handoff

Card t_aabd2b77, branch `feat/t11-ghcnh` (from main d34ea5b). Files: `src/meteoman/sources/ghcnh.py`,
`tests/unit/sources/test_ghcnh.py`, `tests/fixtures/ghcnh/USW00094846_2023-01-01_03.psv`,
`tests/live/test_ghcnh_live.py`, `scripts/record/ghcnh.py`.

## Setup
```
git fetch origin && git checkout feat/t11-ghcnh
uv sync --locked
```

## Full suite (expected: all pass; the T11 file alone has 90 tests)
```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest
uv run pytest tests/unit/sources/test_ghcnh.py -q      # expect: 90 passed
```
Record the total pass count of `uv run pytest` in TEST_REPORT.md (live and external tests are deselected).

## Live test (needs the network, NOAA NCEI; ~5 s, downloads ~12 MB)
```
uv run pytest -m live tests/live/test_ghcnh_live.py -s -q
```
Expect `2 passed` (not skipped) and a printed line `GHCNh USW00094846 <last year>: <N> reports`
with N > 8 000 (developer run: 13 532 reports for 2025). Quote N in the report.

## Acceptance criteria and where to check them
Test names are in `tests/unit/sources/test_ghcnh.py`. To re-derive a value by hand, open the
fixture (pipe-separated, header on line 1, columns found by name) and compare.

| # | Criterion | Check | Expected |
|---|---|---|---|
| 1 | Fixture (3 days, USW00094846, duplicate + SPECI + SYNOP) parses to expected values | `test_fixture_row_counts_and_types`, `test_metar_row_expected_values`, `test_synop_row_has_no_hourly_precip_period`, `test_speci_rows_and_exact_duplicate` | 160 rows: 72 FM15, 77 FM16, 11 FM12; row 0 (2023-01-01T00:51Z) T 2.2 °C, DP −1.7 °C, station pressure 98 780 Pa, wind 2.1 m/s from 120°, sky 8.75 tenths, precip 0.0 mm; last row is a verbatim copy of the first SPECI (07:18Z) |
| 2 | Units vs GHCNh doc v1.1.0 Table 1 | `test_units_follow_table_1`, `test_precipitation_is_mm_and_snow_depth_mm_become_cm` | °C→°C, hPa×100→Pa, m/s, degrees, km, m unchanged; precipitation mm; snow depth mm÷10→cm |
| 3 | Header in another column order parses identically | `test_reordered_header_parses_identically` | frames equal (reversed header, rotated header) |
| 4 | Missing column → NaN, no exception | `test_missing_column_gives_nan_not_error`, `test_element_with_all_its_columns_missing_has_empty_source_codes`, `test_missing_wind_speed_column_still_gives_direction_without_calm` | variable all NaN; other columns unchanged |
| 5 | Every variable column has `<var>_source_code` = row's `<var>_Source_Code` unchanged | `test_every_variable_column_has_its_source_code_unchanged`, `test_source_code_is_kept_even_when_the_value_fails_qc` | lists equal to the raw column for 11 elements; kept even when the value fails QC |
| 6 | `precip_mm` only from `precipitation` with `precip_period_h == 1`; no `precipitation_N_hour` column | `test_precip_comes_only_from_precipitation_with_period_one` | no column containing `precipitation`/`_hour`/`minute`; `precip_period_h` is 1.0 exactly where `precip_mm` has a value; a 3-hour total in the file does not leak in |
| 7 | 404 year → empty frame, same typed schema | `test_404_gives_empty_typed_frame_and_a_warning`, `test_empty_frame_dtypes_for_a_subset` | 0 rows, identical columns and dtypes (`obs_time_utc` is `datetime64[ns, UTC]`), warning logged and in `meta["warnings"]`, nothing cached |
| 8 | Drop `*_source_code` → passes `preprocess.regularise` unchanged | `test_frame_without_source_codes_passes_regularise_unchanged`, `test_regularise_rejects_the_frame_with_source_code_columns`, `test_empty_year_passes_regularise_as_all_missing` | input frame not modified; `duplicates_dropped == 1`; 01:00Z dry bulb 2.2; 09:00Z precip 2.0 (closest FM15 hourly total) |
| 9 | Live: > 8 000 reports for USW00094846 | live test above | N > 8 000, second fetch is a cache hit |

## Other behaviour worth probing
- Cache: `test_second_fetch_comes_from_the_cache_without_http` (second call sends no request, `meta["cache_hit"]` True, key = station ID) and `test_cache_ttl_follows_d10` (old year permanent, current year 24 h).
- QC (Table 3): `test_quality_code_table` lists each code per source; `test_failed_values_are_dropped_and_counted_per_variable`.
- Report-type spellings: `test_report_type_spellings`.
- Wind: direction 999 (variable) → NaN; calm (speed 0) → direction 0 (`test_variable_wind_is_nan_and_calm_is_zero_direction`).
- Sky cover: `test_sky_cover_in_tenths` (oktas×1.25; code 9 → 10; summation/layer max; `sky_condition` only as fallback).
- Errors: HTTP 5xx and network failures raise `GhcnhError`; a file without `DATE` raises `GhcnhFormatError`; unknown variable or a site without `station_id` raises `ValueError`.

## Edge cases / failure paths to try by hand
- Edit one fixture cell (e.g. `temperature_Quality_Code` to `3`) in a copy under `~/scratch/<card>/` and parse: that value becomes NaN, `meta["qc_failed"]["dry_bulb_c"]` counts it, the source code stays.
- `fetch_year` with a made-up station ID against the live server: HTTP 404 → empty frame (not an exception).
- Do not commit a full-year PSV; keep any local one under `~/scratch/<card>/`.

## Not covered by the unit tests
- Real multi-year behaviour, non-US stations (other source codes and report types), and the `sky_cover_layer_*` fields on real data (the U.S. fixture only has `sky_cover_summation_*`; layers are tested with synthetic cells).

## Round 1 (architect CHANGES on PR #29)
Setup as above. Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest` (developer run: 1869 passed, 8 skipped, 5 deselected). `uv run pytest tests/unit/sources/test_ghcnh.py -q` → 129 passed. Live test: `uv run pytest -m live tests/live/test_ghcnh_live.py -s -q` → 2 passed, 13532 reports for 2025. No sleeping happens in the retry tests (the `sleep=` argument is injected).

| # | Item | Test(s) in test_ghcnh.py | Expected |
|---|---|---|---|
| 1 | Cache only parsed payloads | `test_html_200_is_not_cached_and_the_next_call_recovers`, `test_unparsable_cache_entry_is_refetched_and_replaced`, `test_bad_cache_entry_stays_when_the_refetch_is_also_unparsable` | HTML 200 raises `GhcnhFormatError`, nothing cached; next call parses; bad seeded entry refetched and replaced; if the refetch is bad too, the old entry stays |
| 2 | Accumulations | `test_precip_accumulations` (parametrised), `test_accumulations_reach_meta_and_not_qc_failed` | 220–223/347/348 code 4, 382 hours ≠ 1, 382 QC `A` → NaN value and period, `meta["precip_accumulations_dropped"]` counts them, `qc_failed["precip_mm"]` does not; 382 hour 1 kept; 382 QC `X` is a normal QC failure |
| 3 | Sky max | `test_sky_total_is_the_max_with_the_winning_source_code`, `test_sky_cover_in_tenths` (last case) | FEW:02 + SCT:04 + sky_condition 08 → 10.0 with the sky_condition source code; with sky_condition 02 the SCT layer's code wins |
| 4 | Okta code 2 | `test_summation_okta_code_2_wins_over_code_1` | `;06` → 7.5, `FEW:02;01` → 1.25, `FEW:02;` → 2.5 |
| 5 | `FM12:` | `test_report_type_spellings` | `FM12:FM12-SYNOP-fixed-land-stn` → `FM12` |
| 6 | Client + retries | `test_retries_503_503_200_…`, `test_three_failures_raise_ghcnh_error` (500/503/429), `test_transport_error_is_retried_then_recovers`, `test_other_4xx_raises_at_once` (400/401/403/410), `test_404_is_not_retried`, `test_the_client_the_adapter_creates_is_closed`, `test_an_injected_client_is_left_open` | 3 attempts, waits [2.0, 4.0]; 404 → empty frame after 1 call; other 4xx 1 call; created client closed, injected one left open |
| 7 | Calm provenance | `test_calm_direction_takes_the_wind_speed_source_code`, `test_calm_direction_provenance_without_wind_speed_requested` | direction 0 with the `wind_speed` source code; a reported direction keeps its own |
| 8 | Docs | read `output_columns` docstring, TEST_REPORT "CI (exact head)" | no dangling "appended below" |

## Round 1 fix 2
Tester defect: parse_psv raised AttributeError when no summation cell contains ";". Fixed in _sky_tenths (split result filled with "" before the regex). Regression tests: test_summations_with_no_semicolon_anywhere_do_not_crash and the tester test_sky_parses_when_no_summation_has_a_second_code. Full suite: 1906 passed, 8 skipped.
