# T13 ERA5 adapter: test report

Tester run on developer head d10e0bf (plus tester files).

## Sandbox results (not CI)
Fresh `uv sync --locked`; key present (`test -n "$CDSAPI_KEY"` -> set).
- `ruff check`, `ruff format --check`, `check_licenses.py`: clean.
- `uv run pytest -q`: 1591 passed, 8 skipped, 1 deselected (before tester file).
- Live: `uv run pytest -m live tests/live/test_era5_live.py -s -rs` -> `grid point used: 42.0, -88.0`, `1 passed in 2.27s` (not skipped).
- Key leak grep (full key and token part) over live output and `git diff origin/main...HEAD`: absent.

## Acceptance criteria
| Criterion | Covered by | Result |
|---|---|---|
| fake-client tests with recorded 3-day CSV | developer `test_era5.py`; tester `test_three_day_fetch_shape_and_utc_hourly_index` | pass |
| request dict field by field | `test_request_dict_field_by_field` (dev); tester asserts dataset + date | pass |
| accumulations interval end | `test_accumulations_are_labelled_interval_end` (dev) | pass |
| elevation within 30 m synthetic | `test_elevation_estimate_within_30_m_synthetic` (dev); tester sanity on fixture | pass |
| missing key -> CredentialsMissing naming vars | dev test; tester `test_missing_key_names_both_variables` | pass |
| key absent from logs and meta | dev test; tester `test_key_absent_from_logs_and_meta` | pass |
| live test runs and passes | sandbox run above | pass |
| live marked / not in CI | 1 deselected by default | pass |

Uncovered criteria: none.

## Tester tests
`tests/unit/sources/test_era5_tester.py`: 6 cases, all pass.

## Handoff notes
Handoff was accurate and followable. `CredentialsMissing` lives in `meteoman.sources.era5` (as stated). Developer disclosed that a token portion of the key was printed in their session log; owner may wish to rotate it.

## CI (exact head)
Round 1 code head a30f317e855521b41ff986b1f5cd1030c6bd0f74: `ci` run 48427282677, conclusion `success` (job `ci` = success). The final head after this docs-only report commit has its own `ci` run: see the PR checks.
Earlier head 672ed57: run 48422209180, `success`.

## Round 1 (tester)

### Sandbox results (not CI)
After a fresh `uv sync --locked` on developer head 804c6dc:
- `uv run ruff check .`, `ruff format --check .`, `scripts/check_licenses.py`: clean.
- `uv run pytest -q`: 1637 passed, 8 skipped, 2 deselected (includes my 16 new tests).
- `uv run pytest -q -m live tests/live/test_era5_live.py -rA`: both live tests PASSED, not skipped
  (`test_live_three_day_fetch_chicago`, `test_live_three_days_ending_at_latest_available_date`).
  Grid point 42.0, -88.0; clamp window 2026-11-30..2026-12-02. The key was never printed
  (checked only with `test -n "$CDSAPI_KEY"`; output was filtered).

### Cases in tests/unit/sources/test_era5_tester_r1.py (all pass)
| Item | Case |
|---|---|
| 1 | latest_available_date = UTC date - 7 d (incl. non-UTC tz, naive rejected) |
| 1 | current-year request with pinned now ends at 2026-12-02 |
| 1 | range end clamped; fully past range untouched |
| 1 | unpublished range: no client call, typed empty UTC frame, elevation None, warning logged |
| 1 | year with nothing published: no call, nothing cached |
| 1 | years 1939, 2027, 0, -1 raise ValueError before any call (fetch_year and fetch_range); 1940 accepted |
| 2 | cache hit (meta cache_hit, sidecar retrieved_utc, equal frame); old year not refetched with a 10-day-old sidecar |
| 2 | recent year refetched after 25 h, hit before |
| 2 | fetch_range never touches the cache |
| 2 | cache files hold no dummy key; sidecar has url, dataset, request, grid_lat, grid_lon |
| 2 | empty reply is not cached |
| 3/4 | real client built with retry_max=3, sleep_max<=30; lock held during retrieve, released after a failure, reusable; dummy key absent from the error |

Mutation checks (temporary, reverted, app code unchanged): LATENCY_DAYS=6 -> 3 tests fail;
retry_max=9 -> 1 fails; removing the lock -> 1 fails.

### Uncovered criteria / handoff notes
None uncovered. Handoff was followable. Note: cache expiry uses the real wall clock, not the
injected now (documented by the developer), so my 24 h test backdates the sidecar.
