# T4 Time grid and conventions: test report

Tester added `tests/unit/test_timegrid_tester.py` (60 cases, written independently from PLAN 3.1 and the acceptance text). No application code changed.

## Sandbox results (developer head 3a9c1de + tester test file)
Environment: `uv sync --locked` into a fresh venv (`UV_PROJECT_ENVIRONMENT=$PWD/.venv2`; /tmp was full, so not /tmp).
Commands:
- `uv run ruff format --check . && uv run ruff check . && uv run python scripts/check_licenses.py` -> clean, licences OK
- `uv run pytest -q tests/unit/test_timegrid_tester.py` -> 60 passed
- `uv run pytest -q` -> 415 passed, 1 warning (355 dev + 60 tester)

| Case (all nine offsets -10, -6, 0, +1, +5.5, +5.75, -3.5, +12, +14 unless noted) | Result |
|---|---|
| Grid length 8760 (2023) / 8784 (2024), UTC, regular 1 h steps | pass |
| First EPW row `Y/1/1 h1`, last `Y/12/31 h24`, all years = Y, (month,day,hour) unique | pass |
| First instant = 01:00 LST - tz | pass |
| `utc_years_needed([2023])`: prev year for +1/+5.5/+5.75/+12/+14, next year for -10/-6/-3.5, same for 0 | pass |
| Daily-sum conservation vs exact integral of the LST day: < 1e-9 whole-hour, < 1 % fractional; mean == sum; annual total too | pass |
| POWER start stamp (+1 h) and ERA5 end label give identical aligned series; for whole-hour zones the value lands in the expected EPW hour/day | pass |
| Fractional overlap weights by hand (+5.75: ending 02:15 -> 0.75*20+0.25*30; 03:45 -> 0.25*30+0.75*40) | pass |
| Instantaneous: linear interp, exact pick, NaN neighbour -> NaN, no extrapolation | pass |
| Offsets outside +-14, NaN, inf -> ValueError | pass |

Independent check of the formula: PLAN 3.1 writes weights with `f` = fractional part of the offset. For +5.75 that would weight 0.75 on the later hour; the correct overlap is 0.25. The developer's `g = (-tz) mod 1` matches my hand derivation and my tests (the dev note on this deviation is right). PLAN text should be corrected eventually.

## Acceptance coverage
All T4 acceptance items and the card's extra checks (nine offsets, 8760/8784, first/last rows, utc_years_needed both signs, 1e-9 / 1 % conservation, start vs end stamp same hour) are covered by at least one case. Uncovered: none. Out of scope by design: solar zeroing below horizon (needs solar geometry).

## Handoff notes
Handoff was clear and accurate. Fresh `.venv` deletion was blocked by the sandbox, so a second venv in the worktree was used (not committed).

## Exact-head CI results
Head 82ea10a (developer 3a9c1de + tester test file + this report): CI run 48196733870, job `ci` conclusion success, 415 passed, 1 warning, lint clean.
The commit that adds this section is docs-only; its own CI run is quoted in the PR body Verification section and the card summary.
