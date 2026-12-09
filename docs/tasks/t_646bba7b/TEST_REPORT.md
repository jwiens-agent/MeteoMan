# T16 Gap filling: TEST_REPORT

## Sandbox results (fresh `uv sync --locked`)
Base: developer head 0eefb24. Added `tests/unit/preprocess/test_fill_tester.py` (4 cases, expected values recomputed by hand, not via code under test).

| Case | Result |
|---|---|
| 6 h gap interpolated (flag INTERPOLATED, matches hand linear values), 7 h gap FILLED_REANALYSIS; OBSERVED values unchanged; input not mutated | pass |
| Wind direction 350°→10° stays within 10° of 0° (through 0°), flag INTERPOLATED | pass |
| Independent additive bias (+1.5 K within 0.05) and wind ratio (1.25 within 2 %) recomputed with numpy; fill equals ERA5+bias / ERA5*ratio; exclusion share = 20/(hours×4) | pass |
| Exclusion share recomputed independently: 25 % excluded, 15 % kept | pass |
| Developer's 18 tests in test_fill.py (incl. <240 h overlap warning, exactly 240, counts vs flags) | 18 pass |

Commands: `uv run pytest -q tests/unit/preprocess/test_fill_tester.py` (4 passed); gate `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest` -> all clean, 929 passed.

## Acceptance coverage
All 7 criteria covered (6/7 h, +1.5 K, wind ratio, <240 h warning, 350→10 wrap, 25 %/15 % exclusion, counts vs flags). None uncovered.

## Handoff notes
Handoff was accurate and followable. Observation only: the card says branch `feat/t16-gap-fill`; PR #16 uses it.

## Exact-head CI
See final section appended below after CI completes.
