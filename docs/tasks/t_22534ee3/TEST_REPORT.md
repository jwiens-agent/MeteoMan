# TEST_REPORT: T9 round 3 (t_22534ee3), PR #12

Developer head under test: 77fb86e. Tester adds `tests/unit/solar/test_solar_round3_tester.py` (5 cases), edits my own `test_solar_round2_tester.py`, and adds this report.

## Sandbox results (fresh `uv sync --locked`, linux aarch64, python 3.12)
Commands: `uv sync --locked`; `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`.
- ruff check, ruff format --check, licence check (46 packages): clean.
- Full suite: **657 passed** (652 developer + 5 mine).

| Case | Result |
|---|---|
| Item 1: HORIZON_TOL_DEG = 0.05; sun_up from three probes only; sun_up_fraction sample-based; "exact" removed from docstring/comments | PASS (developer test_solar_round3.py, 6 cases, and code read) |
| Architect rows 69.40905N 5W 2024-01-15 13:00 and 88.74769N 5W 2024-03-15 13:00: sun_up True, GHI 5 kept, model != night | PASS (both) |
| Row with three-probe max < -0.06 deg is still night, GHI zeroed (developer test asserts probe max) | PASS |
| My independent row: 69.40905N 5W 2024-01-05 12:00, 10 s scan max < -0.06: night, GHI 0 | PASS |
| Independent SPA scan, no false night (scan max > 0 => sun_up), at 84N 30E 2024-02-20..26 (10 s), 75N 100W 2024-01-25..31 (10 s), 80S 120E 2024-08-28..09-03 (10 s), 89.9N 0E 2024-09-21..25 (60 s) | PASS (4) |
| Same scans: no row is sun_up with scan max below -(0.05+0.01) deg (false day limited to the stated tolerance) | PASS (same 4) |
| Round 2 tester tests incl. 10 s scan at 7 locations, with the tightened check below | PASS |
| Item 3 docs: t_4a4d25d4 and t_680128c0 owner guides no longer say exact and state 0.05 deg | PASS |
| Scope: diff touches only solar/position.py, tests/unit/solar, named docs, docs/tasks/t_22534ee3 | PASS |

## Edit to a round-2 test (requested by the architect's comment)
The developer changed `test_sun_up_matches_10s_scan` (my file) to allow a false day when scan min zenith < 90 + 2×HORIZON_TOL_DEG (0.10°). I checked whether 2× is needed: it is not. I tightened it to `90 + HORIZON_TOL_DEG + SCAN_ALLOW_DEG` (0.05 + 0.01 for the 10 s scan step and probe-versus-scan difference) and all 7 locations still pass. Stated limit of 0.05° therefore holds on those scans.

Criteria not covered: none. Handoff issues: the handoff says the round-2 test allows 2× tolerance; that was looser than the stated limit (fixed above). Test counts and 652 baseline were accurate.

## CI (exact head)
Filled in after push; see the PR #12 Verification section.
