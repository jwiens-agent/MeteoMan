# T14 Regularisation: test handoff

## Setup
```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/t_decf999a   # or your own checkout of feat/t14-regularise
uv sync --locked
```

## Full suite
```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest
```
Expected: everything passes, no failures or skips caused by this card. Compare the pass count with the CI `ci` run on the head commit (not pinned here).

Only `src/meteoman/preprocess/regularise.py`, `tests/unit/preprocess/test_regularise.py` and `docs/tasks/t_decf999a/` should differ from main.

## Contract (module docstring is authoritative)
`regularise(reports, grid, *, source="ghcnh") -> Regularised(data: HourlyData, duplicates_dropped, multi_report_hours)`.
Input: columns `obs_time_utc` (tz-aware UTC), `report_type`, numeric variable columns, optional `precip_period_h`. `grid` = tz-aware UTC hour-ending instants (`timegrid.lst_grid`).

## Acceptance cases (all in `uv run pytest tests/unit/preprocess/test_regularise.py -v`)
| Criterion | Test | Input → expected |
|---|---|---|
| METAR at :51 lands on next hour | `test_metar_at_51_lands_on_next_hour`, `..._also_on_next_hour_...` | FM15 09:51 → value at 10:00 UTC, flag OBSERVED, nothing else; FM15 10:51 → 11:00 |
| SPECI wins only when closer | `test_speci_wins_only_when_closer` | FM15 11:51 (9 min) vs FM16 12:05 (5 min) → SPECI; vs FM16 12:20 (20 min) → METAR |
| Tie → FM15 | `test_tie_goes_to_fm15_whatever_the_input_order`, `test_tie_priority_fm15_fm16_fm12_other` | 11:50 FM16 vs 12:10 FM15 → FM15 in either row order; ranking FM15 > FM16 > FM12 > other |
| Synoptic gaps | `test_synoptic_three_hourly_station_leaves_gaps` | FM12 at 03,06,09,12 on a 12-hour grid → 4 OBSERVED, 8 MISSING (NaN) |
| Precip hourly summed, 6 h ignored | `test_precip_sums_hourly_totals_and_ignores_multi_hour` | 1.0 + 0.5 (period 1) → 1.5 at 12:00; 6 h and 3 h totals ignored; hour with only a 6 h total stays NaN/MISSING |
| +5.5 grid | `test_plus_5_5_offset_grid` | grid instants at :30 UTC; reports pick up per ±30 min; a report exactly at t+30 goes to next instant |

## Extra cases and edge/failure paths to try yourself
- Window boundary: report at exactly t−30 min belongs to t; at exactly t+30 min to the next instant (`test_window_is_half_open`).
- Per-variable pick: closest report with a null dew point still supplies dry bulb; dew point comes from the next closest (`test_per_variable_pick_skips_null_of_closest_report`).
- Duplicates: build rows with identical values, differing only in report_type case/whitespace (counted as duplicates) and NaN-vs-NaN (duplicate); verify `duplicates_dropped`. `multi_report_hours` counts grid instants with ≥ 2 distinct reports (once per instant, not per report); reports outside the grid are ignored.
- Same distance and same type: first row in the input wins.
- No `precip_period_h` column: precipitation all MISSING, other variables unaffected.
- Errors (`ValueError`): naive or non-UTC `obs_time_utc`, NaT times, missing `report_type`, non-numeric variable column, naive grid, grid spacing under 1 h.
- Input DataFrame is not modified.
