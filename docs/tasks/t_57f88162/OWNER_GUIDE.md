# T4 Time grid and conventions: owner guide

## What changed and why
`src/meteoman/timegrid.py` now holds the one place where time is handled. It builds the hourly grid in local standard time (hour 1 to 24, EPW style), converts it to UTC, and moves source data onto it. Instantaneous values (GHCNh, ERA5 temperature) are interpolated in time when the zone has a fractional offset (India +5:30, Nepal +5:45, Newfoundland −3:30). Hour-long amounts (solar, rain) are blended by how much each source hour overlaps the target hour, so totals are kept. NASA POWER stamps mark the start of the hour, so they are moved forward one hour; ERA5 accumulations are already labelled at the end. After that, both land in the same EPW hour.

## Run it
```
uv sync --locked
uv run pytest -q tests/unit/test_timegrid.py
uv run python - <<'EOF'
import datetime as dt
from meteoman.timegrid import lst_grid, epw_fields, utc_years_needed
g = lst_grid(dt.date(2023,1,1), dt.date(2023,12,31), 5.75)
print(len(g), g[0], g[-1])
y, m, d, h = epw_fields(g, 5.75)
print((y[0], m[0], d[0], h[0]), (y[-1], m[-1], d[-1], h[-1]))
print(utc_years_needed([2023], 5.75, keyed_by="interval_start"), utc_years_needed([2023], 0, keyed_by="valid_time"))
EOF
```

## Manual checks
1. Nepal: prints `8760 2022-12-31 19:15:00+00:00 2023-12-31 18:15:00+00:00`, first and last EPW rows year 2023, 1/1 hour 1 and 12/31 hour 24 (numbers print wrapped as `np.int32(...)`), then `[2022, 2023] [2023, 2024]`.
2. Change the offset to 0 and year to 2024: length 8784, years `[2024]`.
3. Test run: all tests pass.

## Files to read, in order
1. `src/meteoman/timegrid.py`: module docstring (conventions), then `lst_grid`, `_hourly_blend` (the single blending rule), `align_*`, `utc_years_needed`, `epw_fields`.
2. `tests/unit/test_timegrid.py`: nine-offset tests, conservation test with its exact-integral profile, POWER/ERA5 test.

## Notes and limits
- The "mean" and "sum" modes use the same arithmetic. For one-hour source intervals the overlap-weighted mean and sum are the same formula; the argument records intent and is validated.
- PLAN says `f` is "the fractional part of the offset"; the code uses `g = (−tz) mod 1`, the fractional part of the UTC instant, which is the mathematically correct overlap (for +5.75, g = 0.25).
- `utc_years_needed` needs `keyed_by`: `"interval_start"` counts a source interval by its start year (POWER); `"valid_time"` (ERA5, GHCNh) returns the years of every timestamp read, floor(first grid instant) to ceil(last), widened by `margin_h` (GHCNh passes 0.5). Tz range is limited to −14…+14.
- Not here: zeroing solar when the sun is below the horizon all hour (needs solar geometry, later task). Not tested against real source data (no network).
