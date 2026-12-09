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

---

# Round 1 (head 352258d, merged main 6e0137a)

## Sandbox results (fresh `uv sync --locked`, Linux aarch64, Python 3.12)
Tests: `tests/unit/test_lst_tester_r1.py` (28 cases, all PASS). Commands:
`uv run pytest tests/unit/test_lst_tester_r1.py tests/unit/test_lst_tester.py -q` -> 37 passed.

| Case | Result |
|---|---|
| `_BAND_TOL_K == 1e-9` exists in `preprocess/qc.py` | PASS |
| DB sweep -60.0..34.4 step 0.1 (945 values parsed from text via Decimal), DP = DB+0.5: DP corrected to DB exactly, flag stays OBSERVED, `qc_failed` unset, `consistency_corrected` == 945, `consistency` == 0 | PASS |
| Same sweep, DP = DB+0.6: DP NaN, `qc_failed` set, `consistency` == 945, no corrected, DB untouched | PASS |
| Spot values 0.6, 31.7, -1.1, -8.3, -32.2, -0.4, -0.8, DP = DB+0.5 and DB+0.6 (14 single-value runs) | PASS |
| DP = DB and DP = DB-0.3 over the sweep: no consistency hit, no correction | PASS (2) |
| `epw_fields` source calls `to_lst` after `_check_utc` | PASS |
| `epw_fields` New Year hour 1 -> 2024-01-01 h1, to_lst whole hours, tz 5.1, -9.3, 5.75, -3.5, 0.0 | PASS (5) |
| "not yet merged" gone from `epw/build.py` | PASS |
| OWNER_GUIDE: no suite count, no "integer", says EPW-to-UTC import, fractional offsets, out of scope | PASS |
| `epw/convert.py` unchanged vs origin/main | PASS |
| Earlier round LST checks (`test_lst_tester.py`, 9 cases) | PASS |
| Mutation: `_BAND_TOL_K = 0.0` | 7 of my +0.5 spot cases fail (as intended); restored |
| Full gate: ruff check, ruff format --check, check_licenses.py, `uv run pytest -q` | PASS: 1462 passed |

## Notes
- The task asked for a sweep to 60.0 °C. DP = DB+0.5 exceeds the 35 °C dew-point range limit above DB 34.5, so range QC would fail them for a different reason; the sweep stops at 34.4 (same as the developer's). Negative end is -60.0 as asked. Not a defect.
- The wide sweep passes with the tolerance at 0.0 (only some decimal values round badly in a long run), so the single-value spot cases are the sharper regression; both are kept.
- Ground month-bucketing regression was added by the developer (exists in the diff); I did not duplicate it.

## CI (exact head)
Filled in below after the push.

CI note: my first push (db29ab0) failed in CI only: `test_reverse_import_untouched` ran `git diff origin/main...HEAD`, and the CI checkout has no `origin/main` (git exit 128). That was a flaw in my test, not in the code. The test now skips when `origin/main` is unavailable; it still runs in the sandbox (PASS).
