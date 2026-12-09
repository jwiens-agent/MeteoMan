# T4 round 1: test handoff (items 1-3 only)

Setup: `git fetch origin && git checkout feat/t4-timegrid && uv sync --locked`

## 1. `utc_years_needed(lst_years, tz, *, keyed_by, margin_h=0.0)`
- Full LST 2023, `keyed_by="valid_time"`: tz 0 -> [2023, 2024]; +1 -> [2023]; +1 with margin_h=0.5 -> [2022, 2023]; -6 -> [2023, 2024]; +5.75 -> [2022, 2023]; +0.5 -> [2023, 2024]; +14 -> [2022, 2023].
- `keyed_by="interval_start"` unchanged: +1/+5.5/+5.75/+12/+14 -> [2022, 2023]; -10/-6/-3.5 -> [2023, 2024]; 0 -> [2023].
- Omitting `keyed_by` -> TypeError. `keyed_by="start"`, `""`, `None` -> ValueError. `margin_h` of -0.5, nan, inf -> ValueError.
- Architect probe: tz 0 with hourly data covering only [2023] leaves 2023-12-31 hour 24 NaN in `align_instantaneous`; with the years from `valid_time` ([2023, 2024]) no NaN. Same at tz 5.75 (no NaN).
- Margin rounding: widening is applied after floor(first)/ceil(last), so +1 with margin 0.5 ends in 2023, not 2024.

## 2. Off-hour source index
`align_instantaneous` / `align_interval` with a source index on :30 -> ValueError "source data must be on whole UTC hours" (previously 8760 NaN).

## 3. Module docstring
Open the top of src/meteoman/timegrid.py: the GHCNh line says nearest report within +-30 min (PLAN 3.2, T14), and `align_instantaneous` is named for ERA5 instantaneous.

## Full suite
`uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q` -> all pass (count from the CI run is in the PR body).
