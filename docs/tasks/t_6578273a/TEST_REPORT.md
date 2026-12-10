# TEST_REPORT – Cleanup 4 (t_6578273a), PR #36, branch `chore/cleanup-4`

Tested developer head `254d164`. Tester file: `tests/unit/test_cleanup4_tester.py` (58 cases, own inputs).

## Sandbox results (fresh `uv sync --locked`, linux/aarch64)

Commands:
- `uv sync --locked`
- `uv run pytest tests/unit/test_cleanup4_tester.py -q` → 58 passed
- `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q` → ruff clean, licences OK, **2476 passed, 11 skipped, 7 deselected, 0 warnings** (185 s)

| Case | Result |
|---|---|
| T20 m1: hole in July, request March only → no GAPS_UNFILLED in report, COMMENTS 2 or report.md | pass |
| T20 m1: March request counts the 2 March holes only (not December's 3) | pass |
| T20 m1: March–December request counts 5 | pass |
| T20 m1: Dec 2023 + Jan 2024 → 2023 file warns, 2024 file does not (per-file scoping) | pass |
| T20 m3: GHCNh and timezonefinder name + attribution in COMMENTS 1 (tz derived from coordinates) | pass |
| T20 m4: fill counts and qc `n_values` cover only the delivered month (March outage, September request) | pass |
| T20 m4 mutation: `build_report(hourly=data)` (whole history) in `products/amy.py`, then reverted (`git checkout src`) → 5 failures: dev's `test_station_run_fill_counts_and_qc_cover_only_the_delivered_days`, dev's `test_gaps_unfilled_warning_is_scoped_to_the_delivered_rows`, and 3 of mine | pass (test is no longer vacuous) |
| T20 m5: AMY/TMY/DDY × 7 bad option shapes (1.5, "2", [2], "0.2", False, list, int) → `RequestError` | pass (21) |
| T20 m5: AMY malformed `start`/`end` (`2023/01/01`, `01-01-2023`, `2023-1-01`, month 13, 1.5, "") → `RequestError` | pass (12) |
| T20 m5: TMY and DDY `start_year`/`end_year` as 1999.25, "2000", False, [2000] → `RequestError` | pass (16) |
| T20 m5: integral float `4.0` accepted | pass |
| DDY upload of a garbage file → `RequestError` | pass |
| `.gitignore` ignores `pytest-of-*/` | pass |

The developer's tests for T20 m6, T22 m4–m6 (splice, 41 years, report round trip) and T24 m1–m7 ran in the full suite and passed; I did not mutate them.

## Exact-head CI (separate from the sandbox)

See the verdict comment on the card for the final head, `headRefOid` and the `ci` job conclusion (added after the push, so this file does not name its own commit).

## Coverage of acceptance criteria
All listed items are covered by a test or a doc check (developer list in TEST_HANDOFF.md). No uncovered criteria. Skipped by the card/developer with reasons: WetBulb fallback, reanalysis month exclusion, api/jobs items, T24 ACCEPT m4 (eplus test outside allowed paths).

## Handoff notes
- Tests-step "after" duration was left out of TEST_HANDOFF.md (it says "see the final CI run"); the PR comment holds it.
- /tmp in the sandbox filled up during my run (stale venv `/tmp/t1venv_*` from an earlier card); I moved it to `~/scratch`. Not a code issue.
