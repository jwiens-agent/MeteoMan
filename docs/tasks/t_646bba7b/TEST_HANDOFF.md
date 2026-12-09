# T16 Gap filling: test handoff

Branch `feat/t16-gap-fill`. Code: `src/meteoman/preprocess/fill.py`. Tests: `tests/unit/preprocess/test_fill.py`.

## Setup
```
uv sync --locked
```

## API
`fill_gaps(data: HourlyData, era5: DataFrame | None, tz_offset_h, *, short_gap_hours=6, max_fill_share=0.20, min_overlap_hours=240) -> (HourlyData, FillStats)`.
ERA5 is a DataFrame on the same hour-ending UTC grid with canonical column names. A "gap" is a run of NaN values per variable.

## Cases (all in test_fill.py; run `uv run pytest tests/unit/preprocess/test_fill.py -v`)
| Criterion | Test | Expected |
|---|---|---|
| 6 h interpolated, 7 h ERA5 | `test_six_hour_gap_interpolated_seven_hour_filled` | 6 cells flag 1 (linear), 7 cells flag 2 |
| +1.5 K additive bias | `test_additive_bias_recovered` | `BiasModel.value` 1.5 ± 0.05 for DB, June |
| Wind ratio | `test_wind_ratio_recovered` | ratio 1.2 within 2 % |
| < 240 overlap | `test_insufficient_overlap_uncorrected_with_warning` | ERA5 value unchanged, `FILL_UNCORRECTED_REANALYSIS` warning and log record |
| exactly 240 | `test_exactly_240_overlap_hours_is_corrected` | corrected |
| 350°→10° | `test_wind_direction_interpolates_through_zero` | values within 10° of 0°, never near 180° |
| Exclusion 25 % / 15 % | `test_month_exclusion` | Jan excluded at 25 %, kept at 15 %; share = non-OBSERVED cells / (hours × DB, DP, wind speed, pressure) |
| Counts match flags | `test_counts_match_flags` | `FillStats.counts` equals independent tally of flags per variable/year/month |

## Edge cases
- Precipitation gap ≤ 6 h gives 0 and INTERPOLATED.
- Gap at start/end of series (no bound on one side) is not interpolated; goes to ERA5.
- No ERA5 (`None`): long gaps stay NaN/MISSING.
- OBSERVED values and the input object are never modified.
- Non-core variable gaps (precip) do not affect month exclusion.
- Non-UTC ERA5 index raises ValueError.

## Full suite
```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest
```
Expect all green (count: see CI on the final head).
