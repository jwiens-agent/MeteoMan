# T16 Gap filling: owner guide

## What and why
New module `meteoman.preprocess.fill` turns an hourly station history with holes into a complete one. Holes of up to 6 hours are interpolated; longer holes are filled from ERA5 after correcting ERA5's typical offset against the station for that calendar month. Months where more than 20 % of the core values (temperature, dew point, wind speed, pressure) are not real observations are listed as excluded, so TMY and design days can skip them. A value stays missing when ERA5 has no usable (finite) value for that hour. Every filled value is flagged, and counts per variable and month are returned.

## Run it
```
uv sync --locked
uv run pytest tests/unit/preprocess/test_fill.py -v
```
Expect all tests passing. Nothing needs the network.

## Manual checks
1. In `uv run python`, build a `HourlyData` (see `_hd` in the test file), blank 6 hours of `dry_bulb_c`, call `fill_gaps(hd, None, 0.0)`: the hole is a straight line, flag 1.
2. Blank 7 hours and pass an ERA5 frame: filled from ERA5, flag 2.
3. Check `stats.bias_models[("dry_bulb_c", month)].value` equals station mean minus ERA5 mean.
4. Raise `min_overlap_hours` to 10000 (above the 240 default) to force uncorrected fills: ERA5 is used uncorrected and `stats.warnings` has a warning.

## Files to read
1. `src/meteoman/preprocess/fill.py`: all logic (`fill_gaps`, `BiasModel`, `ExcludedMonth`, `FillStats`).
2. `tests/unit/preprocess/test_fill.py`: one test per acceptance criterion.

## Choices and limits
- A gap is a NaN run per variable; the ≤ 6 h rule is per variable.
- Bias is per calendar month over all years given, using only OBSERVED hours.
- Exclusion share counts hours × four core variables, so a month where only one variable is filled counts a quarter of it.
- Wind direction is interpolated via u/v weighted by (interpolated) wind speed; ERA5 direction, sky cover and precipitation are never bias-corrected.
- ERA5 loading is T13, not here. Not wired into the pipeline yet (T18). `preprocess/__init__.py` is not created here (namespace package; it comes with T17).
