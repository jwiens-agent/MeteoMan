# T7 test handoff: DDY model and writer

Card t_8815f7d5. Branch `feat/t7-ddy-writer`. Counts are not pinned here: run the suite and expect 0 failures.

## Setup
```
git fetch origin && git checkout feat/t7-ddy-writer
uv sync --locked
```
Do not install EnergyPlus (first run is T8).

## Full suite and gates
```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
```
Expected: all green, 0 failures. DDY tests: `uv run pytest tests/unit/ddy -q`.

## Test cases
1. **IDD extract vs official file** (AC: vendored IDD). Download
   `https://raw.githubusercontent.com/NREL/EnergyPlus/v26.2.0/idd/Energy%2B.idd.in` (do not commit). Compare
   `SizingPeriod:DesignDay,` and `Site:Location,` objects with `tests/fixtures/ddy/designday_idd_26_2.txt` (below the `!` header
   lines it must be verbatim). The fixture header gives URL, tag `v26.2.0`, commit `4bd7a1f2…`. Expected: identical. The
   object has 28 fields (A1..A13, N1..N15 interleaved); Site:Location has 6.
   Note: the released `Energy+.idd` is generated from `Energy+.idd.in`; these two objects contain no `${...}` substitutions.
   If you have a released 26.2 `Energy+.idd`, compare against it as well.
2. **Field count and order** (`test_design_day_field_count_and_order_match_idd`, `test_written_design_day_has_idd_fields_in_order`).
   Every written design day has 28 fields with the IDD names, order and units.
3. **Golden file** (`test_golden_file_matches_exactly`): `tests/fixtures/ddy/golden_four_days.ddy` is the exact output for
   Site + 4 days. Check by eye:
   - Cooling DB `MeteoMan Jul Cooling DB 0.4% MCWB`: SummerDesignDay, month 7, day 21, Max DB 33.3, range 10.2, `WetBulb`, WB 23.8,
     enthalpy and humidity ratio blank, `ASHRAEClearSky`, Sky Clearness 1.0.
   - Cooling enthalpy `MeteoMan Jul Cooling Enthalpy 0.4% MCDB`: `Enthalpy`, 78500.0 in the Enthalpy field, wet-bulb blank, clearness 1.0.
   - Heating DB `MeteoMan Jan Heating DB 99.6% MCWB`: WinterDesignDay, Max DB -12.2, range 8.4 (non-zero), min = -20.6, `WetBulb` -13.5, clearness 0.0.
   - Heating enthalpy `MeteoMan Jan Heating Enthalpy 99.6% MCDB`: `Enthalpy` -9650.0, Max DB -13.7, range 8.4, clearness 0.0.
4. **Names** (`test_names`): `MeteoMan {Mon} {Cooling|Heating} {DB|Enthalpy} {p}% {MCWB|MCDB}`; 1.0 prints as `1`, 99.6 as `99.6`.
5. **Humidity fields**: DB day writes only the Wetbulb field; Enthalpy day only the Enthalpy field; Humidity Ratio, schedule names
   and Daily Wet-Bulb Range stay blank.
6. **Heating range**: `DesignDay` accepts `daily_range_k > 0` for heating; the writer writes it.

## Edge and failure cases
- Duplicate design-day names raise `ValueError`.
- DB day without wet-bulb, or with an enthalpy; Enthalpy day without enthalpy, or with a wet-bulb: `ValueError`.
- Month outside 1..12, 31 April, percentile 0 or 100, unknown kind/metric, Max DB outside -90..70, NaN, negative range,
  pressure outside 31000..120000, wind speed > 40, direction > 360, clearness > 1.2: `ValueError`.
- Site name containing `, ; !` or a newline is cleaned so it cannot break the object; fractional time zone (5.75) is kept.
- Negative enthalpy (cold winter day) is accepted.
- Output has `\n` line ends only.

## Files you may add
`tests/unit/ddy/test_writer_tester.py` (tests/unit/ddy is a package, so the name does not clash with epw tests); scripts under
`docs/tasks/t_8815f7d5/tester/`.
