# T14 round 1 — test report

Developer head 0ef6d2e. Tester file: `tests/unit/preprocess/test_regularise_round1_tester.py` (13 cases, all pass).

## Sandbox (fresh `uv sync --locked`)
Commands: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`
- Developer head 0ef6d2e: lint, format, licences OK; 986 passed.
- With my file: 999 passed (986 + 13), ruff clean.

## Cases
| Case | Result |
|---|---|
| Architect probe: rolling 1 mm totals 11:40/12:00/12:20 -> 1.0, OBSERVED | pass |
| Rolling totals take the 12:00 report's value (1.1) | pass |
| FM15 11:52 (1.2) beats closer SPECI 12:03 (0.3) -> 1.2 | pass |
| SPECI-only hourly totals -> closest (0.7) | pass |
| 2 h total next to a closer hourly SPECI -> SPECI wins (0.4) | pass |
| Only multi-hour totals -> MISSING | pass |
| Architect probe: identical FM15/FM16, both input orders -> dropped 1, multi 0, FM15 kept | pass (2) |
| Same time, differing values -> not duplicates (dropped 0, multi 1) | pass |
| Duplicates with NaN precip_period_h -> duplicate | pass |
| Empty object-dtype frame -> variable columns, all MISSING, counts 0 | pass |
| Empty frame lacking obs_time_utc -> ValueError | pass |
| Non-empty frame with string obs_time_utc -> still ValueError | pass |

## Developer's edit to test_regularise_tester.py
`git diff 9917097 0ef6d2e`: 2 changed lines only, both in the precipitation test: it was renamed
`test_precip_closest_hourly_total_and_6h_ignored`, and its first assertion changed 1.0 -> 0.4 (closest
FM15 at 11:55). The OBSERVED/MISSING assertions and every other test are untouched. No weakening.

## Docs (item 5)
Read the module docstring and OWNER_GUIDE diff: both say input is from T11, T10 only gives the offset via
`lst_grid`, and rules 1 and 4 match the card text. Scope: diff touches only the allowed files.

## Acceptance coverage
Items 1-5 covered. Optional Etc/UTC not implemented (allowed). Handoff accurate; nothing unclear.
Handoff test 1 comment "13:00 = 7.0" etc. not independently re-derived beyond the suite passing.

## Exact-head CI
Recorded in the PR #17 body Verification section and the card summary (the report cannot contain the result of its own commit's CI).
