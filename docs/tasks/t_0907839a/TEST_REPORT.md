# Test report: Cleanup 2 (t_0907839a), PR #24

Tests: `tests/unit/test_cleanup2_tester.py` (28 cases, all pass).

## Sandbox results (not CI)
Fresh `uv sync --locked`, then `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`: all clean, **1555 passed, 8 skipped, 0 warnings**.
`git diff a2064c9 -- tests/fixtures` is empty (golden files unchanged).

## Cases
| # | Case | Result |
|---|---|---|
| 1 | W = 1.2345e-6, 2.3456e-9, 7.7e-10, 3.3e-7, 4.4444e-5: nonzero, fixed notation, rel. error < 5e-4 | pass |
| 2 | Sweep of 2500 log-spaced W from 1e-10 to 0.03: fixed notation, rel. error < 5e-4 | pass |
| 3 | Decade boundaries 1e-10..1e-2, nextafter on both sides, and 9.9999 x 10^(k-1) | pass |
| 4 | W = 0.0 gives `0.0`; None gives empty | pass |
| 5 | 4000 values W in [1e-4, 0.03] equal `_num(W, 8)` (byte-identical) | pass |
| 6 | W = 1.23456789e-5 gives `0.000012346` (documented deviation, see below) | pass |
| 7 | Comment enthalpy round-trips exactly: -1e-7, nextafter(130000, inf), 123456.789012345, -39500, 0.0 | pass |
| 8 | Comment accepts a numpy float64 enthalpy | pass |
| 9 | `from_lst` in `timegrid.__all__` and via `import *` | pass |
| 10 | OWNER_GUIDE check 1 command (t_a3105fed) prints `True`; guide has no "1475" | pass |
| 11 | No-false-night on my own windows: 89.5N 03-12..03-22 and 89.0N 03-08..03-24; positive hours exist and are all `sun_up` | pass |
| 12 | Item 5: `-k "filtered or lookalikes"` 3 pass; t_a3105fed TEST_REPORT cites 48405976382 (success) | pass |

## Acceptance coverage
Items 1 to 5 are all covered. No uncovered criteria.

## Handoff notes
- Deviation confirmed: for 1e-5 <= W < 1e-4 the architect's formula gives 9 decimals, so that decade is not byte-identical to the old 8 decimals; W >= 1e-4 is. The card's two statements conflict. The formula is the one that guarantees the 5e-4 bound (8 decimals at W=1e-5 sits exactly on the bound). I accept it; no golden file is affected. The owner may want to confirm.
- Developer notes two scratch files left in /root; not in the repo.
- Handoff said 1527 passed; with my 28 added tests the total is 1555.

## Exact-head CI results
(see section appended after the push)
