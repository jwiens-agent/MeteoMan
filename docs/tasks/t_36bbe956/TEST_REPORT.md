# T23 round 1 — test report

Head under test: developer aff4b25 on feat/t23-design-stats (PR #14). Tester file: `tests/unit/design/test_stats_round1_tester.py`.

## Sandbox results (fresh `uv sync --locked`)
Command: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`
Result: ruff and format clean, licence check OK (46 packages), **773 passed** (768 developer + 5 mine).

| Case | Result |
|---|---|
| Probe via `compute_design_stats`: default PCWD 90, with INTERPOLATED 270, same `n_coincident_hours` (9), `n_hours` (24), `wind_speed_ms` (3.0), value, band | pass |
| Mask without `wind_dir` column: PCWD NaN, every other CSV column identical to the default run, hours stay in pool | pass |
| All directions interpolated (ineligible), default: no vote, `n_coincident_hours` > 0, speed intact | pass |
| NaN direction on an eligible hour: no vote, counts and speed equal the reference | pass |
| Custom rule marking `wind_dir` eligible on its own: 270 | pass |
| Developer's two new tests (`-k wind_dir_eligibility`, `without_wind_dir_column`) | pass (in full suite) |
| Docstrings (`compute_design_stats`, `pcwd`) and OWNER_GUIDE carry the sentence | pass (read in diff) |

Mutation check: with the round-0 `stats.py` (50a137b) swapped in, 3 of my 5 tests fail (probe, no-column, ineligible-direction); the other 2 are guard cases that also hold there. The file was restored after.

## Edits to my earlier tests
`tests/unit/design/test_stats_tester.py` is byte-identical to 50a137b: no edits, no weakened assertions.

## Acceptance coverage
Items 1, 2 and 3 are each covered. Unchanged daily-range cutoff, PCWD sector convention and default eligibility are covered by the existing tests, which still pass. No uncovered criteria.

## Handoff notes
The handoff was accurate. Its "768 passed" matched my run before my additions. The CI count (902) differs because CI checks out the PR merge ref, as the developer stated.

## CI (exact head)
Exact-head CI results (final SHA, `ci` job conclusion, run id, count) are in the PR #14 Verification section; a report cannot contain its own commit SHA. They were checked against the pushed head before the verdict.
