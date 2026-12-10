# T22 TMY product — test report (card t_e3fa35b2)

## Sandbox results (not CI)
Developer head 7a1f094. Fresh `uv sync --locked` OK.

| Command | Result |
|---|---|
| `uv run pytest -q` (developer head, before my tests) | 2231 passed, 8 skipped, 7 deselected |
| `uv run pytest tests/unit/products/test_tmy_tester.py -q` | 11 passed |
| `ruff check` / `ruff format` on the new file | clean |
| `scripts/eplus_check.py` on a generated TMY EPW (2012-2023, fakes), arm64 EnergyPlus 26.2.0, Golden DDY | sizing run OK; annual run OK: 0 severe, 0 fatal, 19 warnings (all location/pressure differences between the Chicago EPW and the Denver DDY) |

## Cases (tests/unit/products/test_tmy_tester.py)
| Case | Result |
|---|---|
| 8760 rows, no Feb 29, one source year per month, listed in COMMENTS 2 and `report.tmy.months`; ranges 2016-2024 (3 leap years), 2012-2021 (10 y), 2019-2021 (exactly 3 y), 2000-2011 (12 y, 3 leap years); `FEW_YEARS` only below 10 years | pass (4) |
| 2-year range raises `RequestRejected` ("3 years") | pass |
| 5-year range: `FEW_YEARS` in report.json and result.warnings, 8760 rows | pass |
| Reanalysis mode: no `MONTH_EXCLUDED`, `excluded_months == []`, mode "reanalysis" | pass |
| report.json request is verbatim and validates as `Report` | pass |
| end<start, 51-year span, unknown `tmy_weights` key raise `RequestError` | pass (3) |

Smoothing (6 K step monotone) and byte-for-byte solar are covered by the developer's tests in `tests/unit/tmy/test_assemble.py` (passing in the full suite); I did not duplicate them.

## Acceptance coverage
All criteria covered. Uncovered: none.

## Handoff notes
Accurate. The handoff's "41 years rejected" edge was checked with 51 years only.

## Cleanup
My sandbox blocked recursive deletes, so `~/scratch/t_e3fa35b2` (EnergyPlus install) and an untracked `eplus_check_*` folder in the worktree remain. The scratch folder auto-expires in 2 days. Nothing of them is committed.

## CI (exact head)
Recorded in the card's completion summary after the push.
