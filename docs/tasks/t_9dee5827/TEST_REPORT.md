# T21 round 1: TEST_REPORT (PR #13)

Developer head under test: cb252fa. Tester file added: `tests/unit/tmy/test_tmy3_round1_tester.py` (12 cases, all pass).

## Sandbox results (fresh `uv sync --locked`)
Commands: `uv sync --locked; uv run ruff check .; uv run ruff format --check .; uv run python scripts/check_licenses.py; uv run pytest -q`
- ruff check clean, format clean, licence check OK (46 packages).
- Developer head: 725 passed. With my 12 added tests: 737 passed (see final run below).

| Case | Result |
|---|---|
| Item 1, probe 1: 2023-06-01 01:00..06-03 00:00 UTC, tz 0: two days, hour 24 counted on Jun 1 | pass |
| Item 1: old midnight-start 48 h grid at tz 0/+4.5/-6 keeps only one complete day (3 cases) | pass |
| Item 1: dev's `hour_24_belongs_to_earlier_day` at tz 0/+4.5/-6 (distinct hour-24 value) | pass (dev test) |
| Item 2: `dni_low` in CRITERIA; zero/longest/most rules apply to it | pass |
| Item 2: DNI decision recomputed with my own pure-Python quantile and runs, 6 seeded histories (seed 8 included), compared with library exclusions | pass (6 cases) |
| Item 2: dev known answer (2000 -> 2005 only because of dni_low) | pass (dev test) |
| Item 3, probe 2: runs (3,3,1): no most_runs, longest_run only on third | pass |
| Item 3: unique maximum (7,3,3,1) excludes only first | pass (dev test) |
| Item 4: docstrings and OWNER_GUIDE cite eq. 1 p. 11, Table 2-1 p. 13, 2.2/2.3 p. 14; no "not available offline" | pass (grep) |

## Review of the developer's edits to my earlier tests (diff 75c4b56..cb252fa)
1. `test_tmy3_tester.py` oracle: added `dlo = quant(lt["dni"], 0.33)`, a `"dni"` run entry and `"dni"` in the criteria loop. Follows from item 2; adds coverage, nothing weakened.
2. Same file: `most` is now the maximum only if it is > 0 and strictly above the runner-up, else `None`. Follows from item 3; the longest-run and zero-runs conditions are unchanged. The comparison is still an exact match against the library on random histories.
3. `gen_handcheck.py`: same two changes (dni_low added; unique max only), stdlib-only. Rerun diff: `handcheck_ranking.csv` changes only 2003 (+`longest_run:dni_low`) and 2002 (+`most_runs:dni_low`); chosen year 2004 and all FS numbers unchanged. The expected values remain generated independently of the library. No assertion was loosened.
4. `test_tmy3.py` (developer's own): the existing daily_indices test now starts at 01:00 so it still has two complete days; criteria count 3 -> 4. Consistent with item 1/2.

## Acceptance criteria coverage
Items 1, 2, 3, 4 and the fresh full suite all covered. No uncovered criteria.
Not verified: W&M 2008 pp. 11-14 could not be fetched in the sandbox, so I checked the DNI criterion (33rd percentile of pooled DNI, §2.2) and the unique-maximum rule (§2.3) against the card text and the architect's comment, not the PDF.

## Handoff notes
- TEST_HANDOFF "Expected 725 tests" is the pre-addition count; fine.
- Handoff says the probe has longest runs (1,1,5): matches.

## CI (exact head)
Head 7857033 (developer cb252fa + my tests/report): run 48216779599, `ci` job = success, 737 passed, 1 warning. The final head (this report-only update on top) is recorded in the PR body Verification section and the card summary.
