# TEST_HANDOFF – Cleanup 4 (t_6578273a), branch `wt/t_6578273a` (PR branch name per card: `chore/cleanup-4`)

Setup: `uv sync --locked`. Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q` (all green; take the count from the exact-head CI run, ~7.5 min).

## Implemented
| Item | Change | How to check |
|---|---|---|
| T20 m1 (AMY warnings scope) | `common.scoped_warnings`; `run_amy` passes `scope_warnings=True` and uses it for the COMMENTS codes. MONTH_EXCLUDED only for delivered months; GAPS_UNFILLED restated for the delivered rows, dropped when none. | `tests/unit/products/test_amy.py::test_gaps_unfilled_warning_is_scoped_to_the_delivered_rows`: holes on 2023-06-03/07; a June request gets `ghi_wh_m2: 2 hour(s)…`, a January request gets none. Fails if the whole history is used. |
| T20 m2 (elevation year) | `resolve_site(request, registry, years)` estimates the elevation from the first requested year ERA5 has; AMY, TMY, DDY pass their years. | existing elevation tests stay green |
| T20 m5 / D4-level validation in runners | `common.whole_number`, `common.iso_date`; `processing_options` and `tmy_weights`, `options` type checks raise `RequestError` | `tests/unit/products/test_cleanup4.py` |
| T22 m5 | `# type: ignore` removed in tmy.py (label handled), FEW_YEARS message lists the usable years | `test_tmy*` |
| T22 hold wording | `HOLD_NOTE` and OWNER_GUIDE now say "month boundary where a neighbouring hour was unavailable" | grep |
| T22 m6/tmy3 | duplicate empty-month check in `Tmy3Method.select_month` removed | `tests/unit/tmy` |
| T24 m1/m2 | cap of cooling DB wet bulb at T_p documented in `design/days.py` docstring and DDY OWNER_GUIDE; "nothing is ever clamped" reworded | `test_cleanup4.py::test_cooling_db_wet_bulb_cap_is_documented` |
| T24 m5 | `_check_encodable` message shortened (no repeated limit/“no DDY is written”) | `test_ddy*` |
| housekeeping | `.gitignore` gets `pytest-of-*/` | |

## Skipped (reason)
- T24 D1 WetBulb fallback, reanalysis month exclusion: excluded by the card.
- T24 m3 (stale TEST_REPORT CI placeholder): report is tester-owned history.
- T24 m4 (EnergyPlus high-side humidity-ratio test), T24 m6 (merge two run_ddy tests), T22 m6 (spliced-year fake registry, 40/41 boundary test, vacuous model_validate): not done in this round; tests untouched.
- T20 m3/m4/m6 and T22 m4 (`elevation_pressure_pa` is already gone from src): no change needed / not located.
- api/ jobs/ validation: out of scope.

## Edge cases
- `{"short_gap_hours": 2.5}`, `"3"`, `True` → RequestError; `3.0` accepted.
- Period `"2023-6-1"`, `20230601`, `"2023-02-30"` → RequestError.
