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

## Round 1 (tester, developer head 09d5f2e)

### Sandbox (fresh `uv sync --locked`, own synthetic histories; not CI)
New file `tests/unit/products/test_tmy_tester_r1.py`, 8 cases, all pass (`uv run pytest tests/unit/products/test_tmy_tester_r1.py -q` -> 8 passed). Histories use a distinct level per source year (14/3/7/11/20 C) so splices and holds are observable.

| Case | Result |
|---|---|
| Item 1: Jan from first year, Dec from last (20 C -> 14 C): 12 hours smoothed, strictly monotone, max step <= 6/13 K, `hold_used` True, no change outside the window | pass |
| Item 1: `hold_used` False when every neighbour is in range | pass |
| Item 1: NaN neighbour (Feb 2019 hours 1-6): Feb start holds Jan's last spliced value (exact blend values), Jan end uses its real lead-in, all finite, `hold_used` True | pass |
| Item 2: one thin month (Mar 2021 mostly filled): 3-year range rejected "Only 2 usable year" | pass |
| Item 2: 5-year range -> "Usable years: 4 of 5." | pass |
| Item 2: 10-year range, one thin month: clean run has no FEW_YEARS; gappy run has FEW_YEARS "Only 9 usable year" and "Usable years: 9 of 10." (distinguishes min-over-months from any-month counting) | pass |
| Item 3: COMMENTS 2 "Short gaps interpolated" / "Gaps filled from ERA5" equal the sums over `report.fill`, gaps across Feb 27-Mar 2 of leap years 2020/2024 | pass |
| Hold note in COMMENTS 2 and `report.tmy.smoothing` appears exactly when Jan/Dec comes from the range edge | pass |

Commands: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py` clean; full suite `uv run pytest -q` -> **2262 passed, 8 skipped, 7 deselected, 0 warnings** (2254 + my 8).

EnergyPlus: generated a 2012-2023 TMY from the current head and ran `scripts/eplus_check.py` with arm64 EnergyPlus 26.2.0 and a synthetic DDY: sizing run OK, annual run OK (0 severe, 0 fatal, 0 warnings), exit 0. Scratch folders removed.

### Acceptance coverage
Items 1, 2, 3 (and the hold note) are covered; none uncovered.

### Notes
- The handoff's expected suite count (2254) matched. Developer left an untracked `pytest-of-root/` in the worktree; it is not committed and I did not commit it.
- The sandbox /tmp (512 MB) filled up and made the first full run fail with OSError in tmp_path fixtures (154 failures, environmental); the rerun with TMPDIR elsewhere passed fully.
- m5 (type: ignore in common.py) is deferred to T24 as the developer said.

### CI (exact head)
Recorded in the card's completion summary after the push.
