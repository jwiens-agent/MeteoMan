# Test report: shared LST conversion (t_835b991a), PR #21

Developer head under test: 18eb042. Tester adds `tests/unit/test_lst_tester.py` and this report only.

## Sandbox results (fresh `uv sync --locked`, nothing to update)
| Case | Result |
|---|---|
| Grep `tz_convert\(None\) \+\|Timedelta\(hours=.*tz\|to_timedelta\(tz\|tz_offset.*- *1\)\|hours=.*offset` over `src` | PASS: no match (exit 1). Wider grep of `tz_localize/Timedelta` near tz/offset/lst: only `timegrid.py` (`_offset`, `to_lst`, `epw_fields`) and the `- Timedelta(hours=1)` after `to_lst` in 7 consumers. |
| Handoff 2: `tests/unit/test_timegrid_lst.py` (developer's 84 cases) | PASS (inside full suite) |
| All consumers (QC stats, fill_counts, fill shares, EPW `local_fields`, design `_hour_table`, TMY `daily_indices`) agree with `epw_fields` at 5.1, -9.3, 5.75, -3.5 over 2023-12-31..2024-01-01; Jan 1 hour 1 is in 2024-01 (`test_issue_scenario_new_year_all_consumers`, 4 cases) | PASS |
| `to_lst` lands on whole hours (4 cases) | PASS |
| QcConfig band: -0.1, nan, inf, -inf raise ValueError, 0.0 accepted; `stuck_tolerance=0` raises TypeError (`test_qc_config_followups`) | PASS |
| Mutation: `to_lst` rewritten as `Timedelta(hours=tz-1)+Timedelta(hours=1)` | my tests fail for 5.1 (as intended); restored |
| Full suite: `uv run ruff check .`, `ruff format --check .`, `scripts/check_licenses.py`, `uv run pytest -q` | PASS: 1287 passed (1278 + 9 mine) |

## Notes on the handoff
- Handoff said 84 cases and 1278 passed: both confirmed.
- `QcConfig.stuck_excluded_wind_speed` (default 0.0) still exists as a field; the calm exclusion is exact (== 0) by default. Not the removed knob; not a failure.
- My first draft of a single-value QC test was wrong (step check flags neighbours); replaced with the all-bad-grid count comparison.

## Uncovered criteria
None. Quarter-hour no-change is covered by the unchanged existing suite.

## CI (exact head)
Filled in below after the push.
