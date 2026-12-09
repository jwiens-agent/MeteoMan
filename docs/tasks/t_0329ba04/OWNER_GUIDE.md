# T15 Quality control: owner guide

## What changed and why
`src/meteoman/preprocess/qc.py` adds `qc(data, site, config)`. It checks hourly weather values
against PLAN §3.3 and turns every bad value into NaN (flag `MISSING`, `qc_failed` True) so gap
filling (T16) can replace it. It returns the cleaned `HourlyData` plus `QcStats`, a table of counts per
variable, month and check. All thresholds are in `QcConfig` with the §3.3 defaults. The input is
never modified.

Checks, in this order (a value failing several is counted once, under the first):
1. **range** – DB, DP, pressure, wind speed/direction, sky cover; GHI ≤ 1.1 × extraterrestrial
   horizontal + 50 W/m² and DNI ≤ extraterrestrial DNI (both from `solar/position.py`); negatives fail.
2. **step** – DB, DP > 10 K/h, pressure > 1000 Pa/h versus both neighbours (spike only).
3. **stuck** – DB, DP or wind speed identical for ≥ 12 consecutive non-null hours; wind speed 0 is exempt.
4. **consistency** – DP above DB by more than 0.5 K fails; DP in (DB, DB+0.5 K] is set to DB, stays
   observed and is counted as `consistency_corrected` (not a failure).

## Run it
```
uv sync --locked
uv run pytest tests/unit/preprocess/test_qc.py -q
```
Example:
```
uv run python -c "
import numpy as np
from meteoman.core import variables as v
from meteoman.core.model import HourlyData, Site
from meteoman.preprocess import qc
from meteoman.timegrid import lst_grid
g = lst_grid('2023-06-01', '2023-06-02', 0.0)
hd = HourlyData.empty(g, (v.DRY_BULB,))
hd.values[v.DRY_BULB] = np.linspace(10, 20, len(g)); hd.values.iloc[10, 0] = 35
out, st = qc(hd, Site(40, 0, 0, 0.0, 'x'))
print(st.counts)
"
```
Expected: one row, `dry_bulb_c, 2023, 6, step, 1`.

## Manual checks
- 20 h of wind speed 0 → nothing flagged. 20 h of wind speed 2.0 → all 20 hours fail "stuck".
- DP = DB + 0.3 → DP becomes DB, counted `consistency_corrected`. DP = DB + 2 → NaN, `consistency`.
- A single +12 K DB hour between normal hours → only that hour is NaN.

## Files to read
1. `src/meteoman/preprocess/qc.py` – the implementation (`QcConfig`, `QcStats`, `qc`).
2. `src/meteoman/preprocess/__init__.py` – exports.
3. `tests/unit/preprocess/test_qc.py` – tests for every check, positive and negative.

## Choices where §3.3 is silent (please confirm)
- **Step** flags only a *spike*: more than the limit away from both neighbours in the same direction.
  A sustained jump or a steep one-way ramp (e.g. +11 K/h for three hours) flags nothing. A value with a
  missing neighbour cannot be compared and passes.
- **Stuck** uses exact equality (`stuck_tolerance` 0.0); every hour in the run fails.
- Months in the stats are local standard time, with a year column (same convention as `fill_counts`).
- Checks 2–4 run on data after the range check, independently of each other.
- Missing columns are skipped; already-NaN values are never counted.
- Direction 360 is accepted. Opaque sky cover uses the same 0–10 range as total.
- `Site` is a required argument (needed for solar limits and LST months).

## Limits
Not tested against real station data. Illuminance, IR, precipitation and other columns have no §3.3
checks and pass through.
