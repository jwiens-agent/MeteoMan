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
