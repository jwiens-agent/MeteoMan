# TEST_REPORT: T9 round 2 (t_4a4d25d4), PR #12

Developer head under test: 44d4efa. Tester adds `tests/unit/solar/test_solar_round2_tester.py` (15 cases) and this report.

## Sandbox results (fresh `uv sync --locked`, linux aarch64, python 3.12)
Commands: `uv sync --locked`; `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`.
- ruff check, ruff format --check, licence check (46 packages): clean.
- Full suite with my file: **646 passed** (631 on the developer head + 15 mine).

| Case | Result |
|---|---|
| Item 1: 0N 2E, row 03-20 06:00 alone and with extra 03-21 03:00: sun_up True, etr_dni 1378.6 both | PASS |
| Item 1: row 03-20 03:00 alone and with extra 03-20 12:00: sun_up False, etr_dni 0 both | PASS |
| Each of these four also matches an independent 10 s SPA scan | PASS |
| Item 2: 67.1303N 5W contiguous 10–15 UTC 2023-12-21: 12–13 row (labelled 13:00) sun_up True, GHI kept, model != night; 10 s scan agrees | PASS |
| Item 2: 10 s SPA scan vs `sun_up` for every hourly row 2023-12-19..23 at (66.0N 20E, grazing miss, min zenith 90.155), (66.3N 20E, graze, 89.551), (66.5N 20E), (66.2N 178W), (66.4N 179.5E) date line, (45N 10E sunrise and sunset), (33.9S 151.2E): 0 mismatches in each | PASS (7) |
| Row independence under 5 random sub-grids at 3 locations (45N 10E, 66.3N 20E, 0N 179.9E) | PASS (3) |
| Item 3 docs: interval_sun docstring, t_f7a1a713 OWNER_GUIDE and t_680128c0 OWNER_GUIDE line 6 read and match the request | PASS |
| Scope: diff against round 1 touches only solar/position.py, tests/unit/solar, the named docs and docs/tasks/t_4a4d25d4 | PASS |

Scan coverage: sunrise and sunset intervals (45N, 33.9S), polar grazing at 66.0/66.3/66.5N (different from the architect's 67.13N), and date-line longitudes.

Optional item (varying pressure/dew point in the reversed-Series test) is present in the developer's test_solar_round2.py.

Criteria not covered: none. Handoff issues: none; the handoff was accurate. My first draft of a test used `is True` on numpy bools (my bug, fixed).

## CI (exact head)
Filled in after push; see the PR #12 Verification section.
