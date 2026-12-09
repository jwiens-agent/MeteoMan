# T12 NASA POWER adapter: test handoff

Branch `feat/t12-power` (worktree branch `wt/t_c9e0a27d`). Files: `src/meteoman/sources/power.py`,
`tests/unit/sources/test_power.py`, `tests/fixtures/power/*.json`, `tests/live/test_power_live.py`,
`scripts/record/power.py`. No key is needed; the live test needs network access to power.larc.nasa.gov.

## Setup
    git checkout feat/t12-power
    uv sync --locked

## Full suite (expected: 1762 passed, 8 skipped, 5 deselected; the T12 file adds 30 tests)
    uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q

## Live test (not skipped; expected `2 passed`)
    uv run pytest -q -m live tests/live/test_power_live.py -s

## Test cases (all in tests/unit/sources/test_power.py unless noted)
| # | What | Expected | Criterion |
|---|------|----------|-----------|
| 1 | `test_parse_real_day_labels_interval_end_utc`: parse `chicago_2023-06-21.json` | 24 rows, UTC index, first label 2023-06-21 01:00, last 2023-06-22 00:00 | interval-end UTC |
| 2 | `test_maximum_is_in_interval_containing_1753_utc` | max GHI 937.12 labelled 18:00, i.e. interval [17:00,18:00) containing 17:53 | max in interval with 17:53 |
| 3 | `test_fill_values_become_nan_and_real_values_survive`: real day + all-fill day merged | 48 rows, first 24 finite, last 24 NaN, no -999 | fill day |
| 4 | `test_year_request_url_is_exactly_section_2_3` | URL equals the §2.3 string with `longitude=-87.90&latitude=41.98&start=20230101&end=20231231` | URL asserted |
| 5 | `test_429_then_200_succeeds_after_a_backoff` | 2 requests, one sleep of 2.0 s, 24 rows | 429 then 200 |
| 6 | `test_three_failures_raise_source_unavailable` | `SourceUnavailable` after 3 requests, 2 sleeps | 3 failures |
| 7 | `test_second_fetch_year_makes_no_http_request` | 1 request in total; second call `meta["cache_hit"]` True, same frame, same `url` and `retrieved_utc` | cache |
| 8 | clamp tests: `test_current_year_end_is_clamped`, `test_nothing_published_sends_no_request_and_is_not_cached`, `test_rows_after_the_clamp_are_dropped` | now 2026-12-09, year 2026 requests `end=20260811`; now 2026-03-01, year 2026 sends no request, empty frame, warning, no cache dir | clamp |
| 9 | `tests/live/test_power_live.py::test_live_two_day_fetch_chicago` | 48 rows 2023-06-21..22, peak labelled 18:00, no NaN | live 2 days |
| 10 | `test_live_two_days_ending_at_latest_available_date` | the 2 days at the clamp edge hold real values | clamp choice |

## Edge cases and failure paths
- 5xx and network errors are retried; other 4xx (404) fail at once without retry (`SourceUnavailable`).
- `Retry-After` honoured, capped at 30 s. A failed year and an all-fill year are not cached.
- Years outside 2001..current raise `ValueError` without a request; unknown variables raise `ValueError`.
- A cached year younger than 120 + 90 days expires after 24 h; older years never (D10, see the guide).
- Design points to check: `SourceUnavailable` lives in `power.py` (there is no shared definition; T18 imports it from there). The clamp is now minus 120 days, chosen from a live probe (below).

## Live probe behind the clamp (2026-12-09)
Latest non-fill hourly value for Chicago: 2026-08-31 23 UTC, about 100 days old; September to December were all -999.0. To repeat it, request the same URL as `scripts/record/power.py` prints, with `start=20260825&end=20260905` and only `ALLSKY_SFC_SW_DWN`, and look for the last stamp whose value is not -999.0. The date will have moved on; expect the newest value to be at least about 90 days old.
