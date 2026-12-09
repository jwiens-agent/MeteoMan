# T16 round 1 test report

Head under test: c133e13 (developer). Tester adds `tests/unit/preprocess/test_fill_round1_tester.py` and this report.

## Sandbox (fresh `uv sync --locked`)
| Case | Result |
|---|---|
| Item 1: absent vs all-MISSING pressure -> same share 0.25, both exclude 2023-01, no raise | PASS |
| Items 2-4: +inf: 239 pairs, corrected False, finite uncorrected fills, FILL_UNCORRECTED_REANALYSIS, inf gap hour stays MISSING | PASS |
| Items 2-4: -inf, same expectations | PASS |
| NaN-only ERA5 gap stays NaN/MISSING (neighbouring finite hours fill) | PASS |
| Overflowing ratio (1e100 * 1e300/1e-10) not written, stays MISSING | PASS |

Mutation check: with the pre-round-1 fill.py (4c02306) restored temporarily, 4 of 5 tests fail (item 1, +inf, -inf, overflow); the NaN-only case already passed before the change, as expected. fill.py was restored; no application file changed.

Commands: `uv sync --locked`; `uv run pytest tests/unit/preprocess/test_fill_round1_tester.py -q` (5 passed); `uv run ruff check .`, `uv run ruff format --check .`, `uv run python scripts/check_licenses.py` (all OK); `uv run pytest -q` -> 940 passed (935 developer + 5 mine).

Edits to test_fill_tester.py by developer: none (diff 4c02306..c133e13 does not touch it). Developer's new tests are in test_fill.py.

## Uncovered criteria
None: items 1-4, NaN-only gap and overflow are each covered.

## Handoff notes
- TEST_HANDOFF.md says "CI on head 775910b reported 978 passed"; the local suite has 935 (940 with my tests). The count is stale/wrong but harmless.
- Scope: diff touches only fill.py, test_fill.py, OWNER_GUIDE and docs/tasks, as allowed.

## Exact-head CI
(see below)
