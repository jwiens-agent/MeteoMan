# T14 Regularisation (owner guide)

## What changed and why
`src/meteoman/preprocess/regularise.py` is new. It turns raw station reports (irregular times, several reports per hour, duplicates, 3-hourly synoptic stations) into one value per variable per hour on the LST grid, following PLAN §3.2. Every value is flagged `OBSERVED` or `MISSING`; the result also carries how many exact duplicates were dropped and how many hours had more than one report. Gap filling (T16) and QC (T15) come later and are not touched. There is no network and no source adapter: the input is a plain DataFrame, whose layout is written at the top of the module (this is what the T11 GHCNh adapter will emit; T10 only supplies the time-zone offset, which becomes the grid through `lst_grid`).

## Rules in plain language
- Exact duplicates are removed first: same time and same values in every column (the report type is ignored). The best type is kept (FM15, FM16, FM12, other), then the first in input order.
- Each grid hour `t` looks at reports in `[t − 30 min, t + 30 min)`. A METAR at 09:51 therefore serves 10:00. A report at exactly `t − 30` counts for `t`; at exactly `t + 30` it counts for the next hour.
- Per variable, the closest report that has a value wins. Equal distance: FM15 (METAR), then FM16 (SPECI), then FM12 (SYNOP), then anything else, then input order.
- Synoptic stations just leave `MISSING` hours.
- Precipitation is one hourly total, never a sum (overlapping past-hour totals would be counted twice). Among reports with `precip_period_h` 1 the closest FM15 wins; with no FM15, the closest hourly total of any type. 3, 6 and 24-hour totals are ignored, not spread out.
- An empty input (any dtypes, but with `obs_time_utc` and `report_type`) gives all `MISSING`.

Decision to check: the contract has an optional `precip_period_h` column to say which period a precipitation total covers. If a source does not supply it, precipitation is left missing rather than guessed. If T11 will emit this differently, tell the architect.

## Try it on the Mac
```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/t_decf999a
uv sync --locked
uv run pytest tests/unit/preprocess/test_regularise.py -v
```
Each test name states the case (for example `test_metar_at_51_lands_on_next_hour`, `test_plus_5_5_offset_grid`). All should pass.

Quick manual check:
```
uv run python -c "
import pandas as pd
from meteoman.preprocess.regularise import regularise
from meteoman.timegrid import lst_grid
g = lst_grid('2023-06-21','2023-06-21',5.5)
r = pd.DataFrame({'obs_time_utc': pd.to_datetime(['2023-06-20 19:20'], utc=True), 'report_type':['FM15'], 'dry_bulb_c':[30.0]})
res = regularise(r, g)
print(res.data.values.head(2)); print(res.duplicates_dropped, res.multi_report_hours)"
```
Expected: 30.0 at the first grid instant (19:30 UTC = 01:00 LST at +5.5), NaN after, `0 0`.

## Files to read, in order
1. `src/meteoman/preprocess/regularise.py` — module docstring (input contract and rules), then `regularise()`.
2. `tests/unit/preprocess/test_regularise.py` — hand-built cases, one per acceptance criterion plus boundaries.

## Known limits
- Not exported from `preprocess/__init__.py` (off limits for this card); import from `meteoman.preprocess.regularise`.
- Not tested against real GHCNh data (T11 not started). Totals are never summed; this settles a plan erratum in §3.2 step 4 (architect's PR #17 comment).
- The grid must be hourly or wider.
