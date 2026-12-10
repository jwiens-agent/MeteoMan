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
- Design points to check: `SourceUnavailable` lives in `core/errors.py`; `power.py` re-exports it (T18 imports it from `core.errors`). The clamp is now minus 120 days, chosen from a live probe (below).

## Live probe behind the clamp (2026-12-09)
Latest non-fill hourly value for Chicago: 2026-08-31 23 UTC, about 100 days old; September to December were all -999.0. To repeat it, request the same URL as `scripts/record/power.py` prints, with `start=20260825&end=20260905` and only `ALLSKY_SFC_SW_DWN`, and look for the last stamp whose value is not -999.0. The date will have moved on; expect the newest value to be at least about 90 days old.

## Round 1 (fix round, architect decision on PR #30)

Setup: `uv sync --locked`. Full suite: `uv run pytest -q` (expect 1975 passed, 8 skipped, 7 deselected). Live: `uv run pytest -m live tests/live/test_power_live.py -q` (needs network; must not skip).

New tests are in `tests/unit/sources/test_power_r1.py` and `tests/unit/core/test_cache.py::test_entry_max_age_is_judged_from_retrieval_not_from_now`. Adapter tests inject `now` and hand-write sidecars (`RawCache.put(..., meta)`); the adapter now judges age from its injected `now`, so the old tests that aged sidecars against the wall clock now age them against the pinned `now`.

| # | Case | Input | Expected |
|---|------|-------|----------|
| 1 (a) | Feb→Aug | fetch 2026 with now=2027-02-01 (sidecar `end` = 2026-10-04), read with now=2027-08-01 | miss; exactly one more request, URL `end=20261231`; sidecar `end` becomes 2026-12-31 |
| 1 (b) | end=Dec 31 but retrieved 2027-03-01 (before final) | read at 2028-01-01 | miss, one request |
| 1 (c) | end=Dec 31, retrieved 2027-09-01 (after final+90 d) | read at 2031-06-01 | hit, no request, `retrieved_utc` from the sidecar |
| 1 (d) | sidecar with no `end` / unparseable `end` / `end` earlier than clamp | read | miss, one request |
| 1 | naive or unparseable `retrieved_utc` | read | miss |
| 1 | recent entry | retrieved 2027-03-01: hit at +23 h, miss at +25 h | as stated |
| 1 | helper `entry_max_age` | see cache test | permanent only after year end + latency + 90 d from retrieval; naive datetime raises ValueError |
| 2 | HTTP 200 with HTML body | `fetch_year` 2023 | raises `SourceUnavailable` (also `PowerFormatError`, `ValueError`); nothing cached |
| 3 | `attribution_years` | whole-year fetch of 2023; frame whose last label is Jan 1 00:00 | `"2023"`; `"2023-2024"` for a frame spanning both |
| 4 | OWNER_GUIDE freezing text | read the guide | describes the sidecar `end` + retrieval rule |
| D3 | `SourceUnavailable` | `meteoman.core.errors.SourceUnavailable is meteoman.sources.power.SourceUnavailable` | true |
| m3 | empty `variables` | `fetch_year`/`fetch_range` | empty frame, no request |
| m4 | `Retry-After` as an HTTP date | 429 | backoff used, info log line |
| m5 | recording script | docstring says the fill fixture is frozen | |

Edge: `fetch_year` for a year with nothing published still sends no request and caches nothing (existing tests). Not changed: `era5.py`, `ghcnh.py`, `pyproject.toml`, `uv.lock`.
