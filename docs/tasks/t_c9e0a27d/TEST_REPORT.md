# T12 NASA POWER adapter: test report

Developer head tested: 132f303. Tests added: `tests/unit/sources/test_power_tester.py` (25 cases). No application code was changed.

## Sandbox results (fresh `uv sync --locked`)
| Command | Result |
|---|---|
| `uv run ruff check .` | pass |
| `uv run ruff format --check .` | pass (156 files, before my file) |
| `uv run python scripts/check_licenses.py` | OK, 46 packages |
| `uv run pytest -q` (developer head) | 1762 passed, 8 skipped, 5 deselected |
| `uv run pytest -q -m live tests/live/test_power_live.py` | 2 passed (not skipped, real NASA calls) |
| `uv run pytest -q tests/unit/sources/test_power_tester.py` | 25 passed |

Mutation check: setting `LATENCY_DAYS = 0` made 4 of my tests fail (clamp, no-request, rows dropped); source restored.

## Cases (all pass)
- Interval end: recorded Chicago day gives UTC index 2023-06-21 01:00..06-22 00:00; GHI peak labelled 18:00 (interval containing 17:53); stamp HH shifts +1 h; fill values become NaN, no -999 left.
- URL: year request equals the §2.3 string exactly; point rounded to 0.01°; meta holds request URL, retrieval time, cache_hit False.
- Retries: 429 then 200 succeeds with one sleep; 429/503/500 raises `SourceUnavailable` after 3 requests; failure is not cached; network error retried 3 times; 404 fails with one request.
- Clamp: `latest_available_date` = UTC date minus 120 days (also for a non-UTC `now`); current year requests `end=20260811`; past year unclamped; nothing published sends no request, returns empty, caches nothing; rows after the clamp dropped; all-fill reply empty and not cached; out-of-range year and unknown variable raise `ValueError` with no request.
- Cache: second `fetch_year` makes no request (same frame, url, retrieved_utc, cache_hit True); keyed per location and year; no cache means each call requests; current-year entry expires after 24 h; old year never expires; a year still inside the 120-day lag expires after 24 h.

## Acceptance coverage
All six criteria (fixture/interval end/17:53 peak, URL, 429→200, three failures, live 2 days, cache) are covered. Uncovered: none.

## Handoff notes
The handoff was accurate and reproducible; every number matched. Design choices noted, not defects: `SourceUnavailable` is defined in `power.py`; clamp 120 days from a live probe.

## CI
Sandbox results above are separate from CI. The report cannot hold the CI result of the commit that contains it; the exact-head `ci` conclusion for that commit is quoted in the card's completion summary. The developer's head 132f303 had `ci` success.

# Round 1 (fix round: architect items 1–4)

Reviewed head 3a9d3d5. Tests: `tests/unit/sources/test_power_tester_r1.py` (31 tests, own payload builder and server, every clock pinned through `now`, sidecars hand-written).

## Sandbox results (not CI)
| Command | Result |
|---|---|
| `uv sync --locked` then `uv run ruff check .` / `ruff format --check .` / `scripts/check_licenses.py` | clean (165 files formatted, 46 packages OK) |
| `uv run pytest -q tests/unit/sources/test_power_tester_r1.py` | 31 passed |
| `uv run pytest -q` (full) | 2006 passed, 8 skipped, 7 deselected (developer's 1975 + my 31) |
| `uv run pytest -q -m live tests/live/test_power_live.py -rs` | 2 passed, none skipped (real NASA calls) |

Mutation checks (source restored by `git checkout` each time): dropping the `entry_end < end` test fails 1 test; computing attribution years from labels instead of interval starts fails 2; making every entry permanent (`max_age = None`) fails 4.

## Cases (all pass)
- Item 1: Feb→Aug: fetch 2026 at 2027-02-01 (sidecar `end` 2026-10-04), read at 2027-08-01 = exactly one new request with `end=20261231`, sidecar `end` becomes 2026-12-31; a third read in 2032 makes no request and is a hit. End Dec 31 but retrieved 2027-03-01: fresh at +23 h, miss at +25 h, still a miss in 2030. Retrieved 2027-09-01 with `end` Dec 31: permanent hit in 2040, `retrieved_utc` taken from the sidecar. Boundary: retrieved 2027-07-29 is a miss, 2027-07-31 a hit (year end + 120 d + 90 d = 2027-07-30). Entry `end` later than the clamp is a hit. Sidecar `end` missing, empty, garbage, `2026/12/31`, null, or earlier than the clamp is a miss, refetched with sidecar rewritten. `retrieved_utc` missing, empty, garbage, naive or null is a miss. Corrupt gz payload under a permanent sidecar is refetched.
- Item 2: HTTP 200 with HTML, empty, `[]`, `{}`, invalid bytes: raises `SourceUnavailable` that is also `PowerFormatError` and `ValueError`; no sidecar, no payload, no `.gz` written. Same from `fetch_range`. A bad 200 during a stale refetch leaves the old entry unchanged. `core.errors.SourceUnavailable is power.SourceUnavailable`.
- Item 3: whole-year 2023 (last label 2024-01-01 00:00) gives `"2023"`; range 2023-12-31..2024-01-01 gives `"2023-2024"`; single day `"2023"`; a cache hit gives the same value as the fresh fetch.
- Item 4: OWNER_GUIDE (docs/tasks/t_c9e0a27d) now describes the sidecar `end` and the retrieval rule; checked by reading the text, with a weak automated check only.

## Acceptance coverage
Items 1–4 and the named scenarios are all covered. Uncovered: none.

## Handoff notes
- The handoff is accurate; the 1975 count reproduced.
- The developer edited my earlier file `test_power_tester.py` (age sidecars against the pinned `now`, 6 lines). Reasonable: the adapter now uses its injected clock. Those tests still pass and still check expiry.
- My first draft asserted that the integer `20261231` as sidecar `end` is a miss; it parses as an ISO basic date, so the adapter reads it as 2026-12-31. That is my test error, not a defect; I removed the case.

## CI
Sandbox results above are separate from CI. The exact-head `ci` conclusion is quoted in the card's completion summary.
