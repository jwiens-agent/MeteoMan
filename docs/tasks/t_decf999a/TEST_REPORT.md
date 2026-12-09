# T14 Regularisation: test report

Base: developer commit 50a251c. Tester adds only `tests/unit/preprocess/test_regularise_tester.py` and this report. No application code changed.

## Sandbox results (fresh `uv sync --locked`)
Commands:
- `uv sync --locked`
- `uv run pytest -q tests/unit/preprocess/test_regularise_tester.py` -> 7 passed
- `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q` -> all clean, 976 passed (969 developer head + 7 tester)

Developer's `test_regularise.py` (19 cases) passes inside the full suite.

| Tester case (own oracle, not the code under test) | Result |
|---|---|
| `test_window_boundaries_exact`: report at t-30 min goes to t, at t+30 min to next instant | pass |
| `test_boundary_just_inside_and_outside`: 09:29:59 out, 10:29:59 in, 10:30:00 out | pass |
| `test_per_variable_pick_null_in_closest`: closest report has null dew point; temp from closest, dew point from next closest | pass |
| `test_all_null_variable_is_missing` | pass |
| `test_plus_5_5_grid_against_oracle`: 120 random reports on a real `lst_grid(..., 5.5)` grid vs a brute-force loop oracle (values, flags, multi-report count; types FM15/FM16/FM12/other, nulls) | pass |
| `test_duplicate_and_multi_counts`: 3 duplicates (incl. NaN==NaN), 2 multi-report hours, input not mutated | pass |
| `test_precip_hourly_sum_and_6h_ignored` | pass |

## Acceptance criteria coverage
| Criterion | Covered by |
|---|---|
| METAR at :51 lands on next hour | dev `test_metar_at_51_*` |
| SPECI wins only when closer | dev `test_speci_wins_only_when_closer`; tester oracle test |
| Tie goes to FM15 | dev `test_tie_*` |
| Synoptic 3-hourly gaps | dev `test_synoptic_three_hourly_station_leaves_gaps` |
| Hourly precip summed, 6 h ignored | dev test + tester `test_precip_hourly_sum_and_6h_ignored` |
| +5.5 h grid | dev `test_plus_5_5_offset_grid` + tester oracle test |

All six covered. Uncovered: none.

## Handoff notes
Handoff was clear and accurate. Observation (not a defect): `multi_report_hours` counts distinct reports (after dedupe) per instant regardless of type; documented in the module.

## Exact-head CI results
Recorded in the PR #17 Verification section and the kanban completion summary (the `ci` job on the final pushed head), to avoid a second push that would change the head.
