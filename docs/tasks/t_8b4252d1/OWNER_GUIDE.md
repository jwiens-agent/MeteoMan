# T23: Design-day statistics: owner guide

## What changed and why
New module `src/meteoman/design/stats.py`. From hourly history it computes, for each month, the
numbers a design day is built from (SPEC §4.5 D2, D3, D7; PLAN §3.7): the dry-bulb and enthalpy
percentiles (cooling 0.4/1/2 %, heating 99.6/99 %, configurable), the mean coincident values
(wet bulb, dry bulb, dew point, enthalpy, wind speed), the prevailing coincident wind direction,
and the typical daily range. It also writes the traceability CSV. It builds **no** design days and
no DDY (T24 and T7); enthalpy is a plain J/kg number and negative values are kept.

Decisions you may want to know about (all documented in the module docstring):
- **Eligibility (D23)** is a parameter. The default accepts only `OBSERVED` values. T24 can pass
  another set of flags or a rule function for uploaded EPW files; the policy itself is not decided here.
  An hour counts only if dry bulb, dew point, wind speed and pressure are all eligible and finite.
  Wind direction is eligible on its own flag, and an hour whose direction is ineligible still counts for all other statistics.
- **Heating percentile** is reported as the level (99.6), cooling as the exceedance (0.4).
- **Band widening:** ±0.5 K (DB) or ±1000 J/kg (enthalpy), doubled up to 4 times while under 10 hours.
  The final band is in the CSV; `band_widenings` on the row says how many doublings.
- **PCWD:** sectors centred on multiples of 10° (95° to <105° is "100"); north is reported as 360,
  because 0 means calm in EPW; ties go to the lowest sector. Empty when no coincident hour exceeds 0.5 m/s.
- **Enthalpy rows' daily range:** exceedance hours are defined on enthalpy (≥ h_p cooling, ≤ h_p
  heating); the range itself is dry bulb. The plan only spells this out for DB; this is the natural reading.
- **CSV:** `years` and `excluded_months` use `;` (e.g. `2019;2020`, `2020-01`); an empty number is blank.
  `excluded_months` on a row lists only the excluded (year, month) pairs of that row's calendar month.
- Months and days are local standard time; hour 24 of the last day belongs to that month.

## Run it
```
uv sync --locked
uv run pytest tests/unit/design -q
uv run python - <<'PY'
import numpy as np, pandas as pd
from meteoman.core import variables as v
from meteoman.core.model import HourlyData
from meteoman.design.stats import compute_design_stats
idx = pd.date_range("2020-01-01 01:00", periods=744, freq="h", tz="UTC")
db = np.linspace(-10, 30, 744)
vals = pd.DataFrame({v.DRY_BULB: db, v.DEW_POINT: db - 5, v.WIND_SPEED: 3.0,
                     v.WIND_DIR: 90.0, v.PRESSURE: 101325.0}, index=idx)
data = HourlyData(vals, pd.DataFrame(0, index=idx, columns=vals.columns).astype("uint8"), {},
                  pd.DataFrame(False, index=idx, columns=vals.columns))
print(compute_design_stats(data, 0.0).to_csv())
PY
```

## Manual checks
1. Run the snippet: header line is exactly the §3.7 column list, then 10 rows for January
   (cooling 0.4/1/2 and heating 99.6/99, each for DB and Enthalpy).
2. The cooling 0.4 % DB row value is 29.84 (= `numpy.quantile(db, 0.996)`), 13 coincident hours, band 0.5, wind direction 90.
3. Change `eligibility={0, 1}` in the call: n_hours stays the same here (all observed); flag some hours as 1 and
   they are dropped by default and used with `{0, 1}`.

## Files to read, in order
1. `src/meteoman/design/stats.py`: everything; start with the module docstring, then `compute_design_stats`.
2. `tests/unit/design/test_stats.py`: one test per acceptance criterion, with hand values in comments.

## Known limits
- No real-station data was run; tests use constructed hourly series.
- Wet bulb is computed from dew point and pressure (T3), not read from the `wet_bulb_c` column.
- Month exclusion is passed in by the caller (`excluded_months`); this module does not decide which months to exclude.
