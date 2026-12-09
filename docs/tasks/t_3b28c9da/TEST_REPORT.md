# T4 round 1: test report

Tests: `tests/unit/test_timegrid_round1_tester.py` (34 cases, all pass).

## Sandbox (fresh `uv sync --locked`, head 1a1e130 + tester tests)
- `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py`: clean.
- `uv run pytest -q`: 467 passed, 1 warning.

| Item | Cases | Result |
|---|---|---|
| 1 seven valid_time expectations (tz 0, +1, +1/0.5, -6, +5.75, +0.5, +14) | 7 | pass |
| 1 interval_start unchanged | 1 | pass |
| 1 keyed_by omitted -> TypeError; bad keyed_by ("start", "", None, wrong case) -> ValueError | 5 | pass |
| 1 margin -0.5, -1e-9, nan, +-inf -> ValueError, for both keyings | 10 | pass |
| 1 end-to-end no NaN (tz 0, 5.75, 1, -6, 14, 0.5) | 6 | pass |
| 1 architect probe: years [2023] at tz 0 leave exactly the last (12/31 hour 24) NaN; [2023, 2024] none | 1 | pass |
| 2 off-hour (:30) index raises ValueError "whole UTC hours" in align_instantaneous and align_interval; :15 DataFrame also | 3 | pass |
| 3 module docstring names GHCNh +-30 min and align_instantaneous | 1 | pass |

All acceptance items 1-3 are covered. The margin rounding (applied after floor/ceil) matches the listed +1/0.5 -> [2022, 2023]. Handoff was clear and correct.

## Exact-head CI
Head 9b61d0dea9b2b6bd36f44b9d23a9501ff32833b5 (the developer's 1a1e130 plus the tester's tests; this report is added after). CI run 48200781283, job `ci`: success; 523 passed, 1 warning. The count is higher than the sandbox 467 because the CI checkout is the PR merge ref with main, which has more tests than the branch alone.
