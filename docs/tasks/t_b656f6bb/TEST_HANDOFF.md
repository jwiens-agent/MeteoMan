# T14 round 1 — test handoff

Branch `feat/t14-regularise`, PR #17. Changes follow the architect's five required changes
(PR #17 comment 7540362635).

## Setup
```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/<your worktree>
git fetch origin && git reset --hard origin/feat/t14-regularise
uv sync --locked
```

## Full suite
`uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`
Expected: all green, 986 passed locally (use the CI run's count for the Verification section).

## Test cases (tests/unit/preprocess/test_regularise.py)
| # | Test | Input | Expected | Item |
|---|------|-------|----------|------|
| 1 | `test_precip_takes_closest_hourly_total_and_ignores_multi_hour` | FM15 11:35 1.0 (1h), FM16 12:20 0.5 (1h), 6h/3h totals | 12:00 = 1.0 (no sum), 13:00 = 7.0, 10:00 MISSING | 1 |
| 2 | `test_precip_rolling_totals_are_not_summed` | FM15 at 11:40/12:00/12:20 = 1.0/1.1/0.9 | 12:00 = 1.1 (the 12:00 report) | 1, 4 |
| 3 | `test_precip_fm15_preferred_over_closer_speci` | FM15 11:52 1.2; FM16 12:03 0.3 | 1.2 | 1, 4 |
| 4 | `test_precip_speci_only_takes_closest` | FM16 only at 11:40, 12:05, 12:25 | 0.7 (12:05) | 1, 4 |
| 5 | `test_precip_multi_hour_total_does_not_beat_hourly_speci` | FM15 3h total 12:01; FM16 1h 12:20 | 0.4 | 1 |
| 6 | `test_same_observation_as_fm15_and_fm16_is_one_duplicate[both orders]` | identical FM15/FM16 rows | duplicates_dropped 1, multi_report_hours 0, FM15 kept | 2, 4 |
| 7 | `test_duplicate_across_three_types_counts_each_dropped_row` | FM12/FM16/FM15 identical | duplicates_dropped 2 | 2 |
| 8 | `test_empty_untyped_frame_gives_all_missing` | `pd.DataFrame(columns=[...])` object dtype | no raise; variable columns, all MISSING | 3, 4 |
| 9 | `test_empty_frame_still_needs_required_columns` | empty frame lacking `obs_time_utc` | ValueError | 3 |
| 10 | `test_non_empty_untyped_frame_still_raises` | one row, string `obs_time_utc` | ValueError | 3 |

tests/unit/preprocess/test_regularise_tester.py: only `test_precip_hourly_sum_and_6h_ignored`
was renamed `test_precip_closest_hourly_total_and_6h_ignored`; its first assertion now expects
0.4 (closest FM15 at 11:55) instead of 1.0. Nothing else changed.

## Docs (item 5)
Module docstring of `src/meteoman/preprocess/regularise.py` and
`docs/tasks/t_decf999a/OWNER_GUIDE.md`: input is from T11; T10 only gives the offset via
`lst_grid`; rules 1 and 4 as above. Check by reading.

## Edge cases to probe
- 2-hour total next to a closer hourly SPECI: SPECI wins.
- Object-dtype empty frame; non-empty untyped frame still raises.
- Duplicate with NaN in `precip_period_h` on both rows is a duplicate.
- Optional Etc/UTC acceptance was NOT done (grid check unchanged: `str(tz) == "UTC"`).
