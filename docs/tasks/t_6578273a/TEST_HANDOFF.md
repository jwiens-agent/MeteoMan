# TEST_HANDOFF – Cleanup 4 (t_6578273a), branch `chore/cleanup-4`, draft PR #36

Setup: `uv sync --locked`. Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q` (expected: all pass, 0 warnings; the count is in the exact-head CI run and the card summary).

## Implemented (PR / item)
| PR / item | Change | How to check |
|---|---|---|
| #33 T20 m1 | `common.scoped_warnings`; AMY COMMENTS codes and `report.warnings` follow the delivered rows (MONTH_EXCLUDED for delivered months only, GAPS_UNFILLED recounted per file) | `test_amy.py::test_gaps_unfilled_warning_is_scoped_to_the_delivered_rows` (June request gets the warning, January gets none) |
| #33 T20 m2 | `resolve_site(request, registry, years)` estimates elevation from the first requested year ERA5 has | existing elevation tests |
| #33 T20 m3 | test: GHCNh and timezonefinder attributions (all `report.sources`) are in COMMENTS 1 of every file | `test_amy.py::test_comments_hold_the_ghcnh_and_timezonefinder_attributions` |
| #33 T20 m4 | test: fill counts and qc `n_values` cover only delivered days (Jan outage, June request). Shown to fail when `build_report` gets the whole history (`hourly=data`): `assert all((s.year, s.month) == (2023, 6) ...)` fails | `test_amy.py::test_station_run_fill_counts_and_qc_cover_only_the_delivered_days` |
| #33 T20 m5 | runners reject wrong option types, non-integer floats, malformed period strings with `RequestError` (`common.whole_number`, `common.iso_date`) in AMY, TMY and DDY | `test_cleanup4.py` (unit tests of helpers + `test_every_runner_raises_request_error_for_bad_options_and_periods`: 54 cases over all three runners) |
| #33 T20 m6 | filler asserts (`isleap`, `isinstance(Timestamp)`) and unused imports removed | `test_amy.py` end of file |
| #33 housekeeping | `.gitignore` gets `pytest-of-*/` | `git check-ignore pytest-of-root/x` |
| #34 T22 m1/D1 | hold note wording covers range edge and missing data (`HOLD_NOTE`, TMY OWNER_GUIDE) | `test_tmy_round1.py` |
| #34 T22 m2 | wind speed and direction are held from the same hour (`assemble.py`) | `tests/unit/tmy` |
| #34 T22 m3 | duplicate empty-month guard in `Tmy3Method.select_month` removed | `tests/unit/tmy` |
| #34 T22 m4 | test pins Feb 29 removal in `_select_slice` (Feb forced from leap years, Feb 29 gap must not appear in Feb fill counts). Fails with the Feb 29 line removed | `test_tmy_round1.py::test_feb_29_of_a_leap_source_year_is_not_counted_in_the_fill_totals` |
| #34 T22 m5 | FEW_YEARS message lists the usable years; one name (`usable`) instead of `thinnest`/`usable`; `# type: ignore` on `epw_name` removed | `test_tmy*.py` |
| #34 T22 m6 (review) | per-year-offset fake + check that each month's mid-month value is the chosen year's history value and not another year's; 41-year rejection test; `model_validate(doc) is not None` replaced by `== res.report` | `test_tmy_tester.py::test_each_month_is_spliced_from_the_chosen_year`, `::test_forty_one_years_are_rejected`, `::test_report_round_trips_and_request_is_verbatim` |
| #34 nit | `pytest-of-*/` in `.gitignore` | see above |
| #35 ACCEPT m1 | cooling DB wet-bulb cap (`min(MCWB, T_p)`) documented in `design/days.py` and the DDY OWNER_GUIDE | `test_cleanup4.py::test_cooling_db_wet_bulb_cap_is_documented` |
| #35 ACCEPT m2 | OWNER_GUIDE "nothing is ever clamped" reworded (cap + W floor named) | `docs/tasks/t_74e8553d/OWNER_GUIDE.md` |
| #35 ACCEPT m3 | stale "(see below, filled in after the push)" CI placeholder in T24 TEST_REPORT replaced with the ACCEPT's recorded run | `docs/tasks/t_74e8553d/TEST_REPORT.md` |
| #35 ACCEPT m5 | `_check_encodable` message no longer repeats the limit / "no DDY is written" | `test_ddy*.py` |
| #35 ACCEPT m6 | duplicate full `run_ddy` +9 K error test removed from `test_ddy_tester.py` (`test_ddy_tester_r1.py` covers fields, numbers and no leftover files) | – |
| #35 round-1 m5 | "never relabelled" check now spies on the `hourly` passed to `compute_design_stats` by `run_ddy_upload` | `test_ddy.py::test_question_mark_9_flags_are_eligible_and_never_relabelled` |
| #35 round-1 m6 | OWNER_GUIDE heading/lines about enthalpy below 0 J/kg corrected (a heating day with h_p < 0 is often still `Enthalpy`); `enthalpy_written_j_kg` line already gone | `docs/tasks/t_74e8553d/OWNER_GUIDE.md` |

Already done on main before this card (verified, no change): #35 round-1 m1 (very humid site test now asserts the `RequestError`), m2 (`enthalpy_written_j_kg` removed, test asserts absent), m3 (sparse upload month is `RequestError`, `test_ddy_tester.py::test_upload_with_a_sparse_month_is_a_request_error_and_writes_no_ddy`), m4 (rule entry text), m7 (`extra_sections` keys restricted).

## Skipped (reason)
- T24 D1 WetBulb fallback; T20 D1 / T22 D3 / T24 D2 reanalysis month exclusion: excluded by the card.
- T20 D4 period check and API-level m5 validation: `api/`, `jobs/` are out of scope (T26).
- #35 ACCEPT m4 (EnergyPlus CI test for a high-side HumidityRatio day): the test would live in `tests/eplus/`, outside the allowed `tests/unit/`. Needs a follow-up card.
- #34 T22 m4 (reviewer's `elevation_pressure_pa` dead parameter): already gone from src, nothing to do.
- #35 ACCEPT D-c (CI close to the 10 minute timeout) is a plan decision, not a cleanup.

## Edge cases
- `{"short_gap_hours": 2.5}`, `"3"`, `True` → RequestError; `3.0` accepted.
- Period `"2023-6-1"`, `20230601`, `"2023-02-30"` → RequestError (AMY); TMY/DDY years `2015.5`, `"2015"`, `True` → RequestError.
- To see the m4 test fail: in `products/amy.py` change `hourly=_slice(data, in_range),` of the `build_report` call to `hourly=data,` and run the test (revert afterwards).

## CI infrastructure fix (Maxwell's request)
`tests/unit/test_ci_skeleton_tester.py::test_live_marker_collects_zero_and_exits_zero` ran `pytest -m live/external/eplus` for real, so every unit run hit noaa.gov/NASA/CDS and ran EnergyPlus tests twice. It is now two tests that use `--collect-only -q` (nothing is executed, no network):
- `test_marked_tests_are_collect_only_and_registered`: `--strict-markers` accepts live/external/eplus, exit code 0 or 5, no "passed"/"failed" in output.
- `test_default_collection_deselects_live_and_external_tests`: a default `pytest --collect-only` reports "deselected" and contains none of the live test ids.
Full suite now: 2418 passed, 11 skipped, 7 deselected; local run 4m30s.
CI Tests-step duration: before 9m42s (run 48486023335, failed on a NOAA timeout); after: see PR comment / below.

### Second CI fix: product test speed
The collect-only change alone was not enough: exact-head run 48488181338 (head 9f0372a) was cancelled at the 10-minute cap with the Tests step 45% through, inside tests/unit/products (pvlib solar position dominates: the fakes and the pipeline recompute the same series per test). Added `tests/unit/products/conftest.py`, an autouse fixture that memoises `interval_sun` and `clear_sky` (deterministic, returns copies) for the product tests only. No source change, no value change.
Local: products dir 172s -> 72s; full suite 270s -> 173s (2418 passed, 11 skipped, 7 deselected).
CI Tests-step: before 9m42s (failed) / >10m (cancelled); after: see the final CI run on the PR.
