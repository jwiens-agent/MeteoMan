# T24 DDY products: owner guide

## What changed and why
MeteoMan can now write EnergyPlus design-day files (`.ddy`). `run_ddy` builds them from a weather history
(a station or a point), `run_ddy_upload` from an uploaded EPW. Each run gives the DDY, a CSV of the design
statistics, a report (JSON and Markdown) and a zip with all of it. The default is 120 design days:
12 months x (3 cooling dry-bulb, 3 cooling enthalpy, 2 heating dry-bulb, 2 heating enthalpy).

Very cold sites can have a heating enthalpy design day with h_p below 0 J/kg, and very hot ones a cooling day above 130000 J/kg; EnergyPlus rejects an enthalpy outside that range.
A day is written with a humidity ratio instead (comment line with the original enthalpy) only when the enthalpy actually written is outside the range. For heating enthalpy days that written value is taken at Max DB, so a day with h_p < 0 is often still written as `Enthalpy`. The CSV and the report keep the enthalpy h_p. Two physical bounds apply and are documented in
`design/days.py`: the cooling DB wet bulb is capped at the dry bulb (T_p), and the heating enthalpy day has W >= 0. Nothing else is clamped. If the humidity
ratio that encoding needs is outside 0..0.03 (only a very humid summer month, a dew point of about 32 C or
more), the run fails with a clear error naming the month, kind, percentile, h_p, Max DB, the ratio needed and
the 0.03 limit, and no .ddy is written. Days are never skipped either: one month with too little data (no
usable daily range) fails the whole DDY. Owner question D1: a wet-bulb fallback for the humid case is not built.

For uploads the rule is explicit and printed in the report: every value that is not missing counts, so
`?9` (modelled) values in typical-year files are used and are never relabelled "observed". A typical-year
file gets the `TYPICAL_YEAR_INPUT` warning; a real-year (AMY) file gets none. The report has no weather
mode for uploads.

`products/common.py` was extended, not copied (architect note D2): one naming function, a report builder
that works without a history, and extra report sections.

## Run it
```
uv run python docs/tasks/t_74e8553d/manual_run.py ~/scratch/t_74e8553d/man
```
Look in `man/history` and `man/upload`: the `.ddy`, `_design_stats.csv`, `report.md`, `report.json`, zip.

## Manual checks
1. The run prints three history files and three upload files, then `['TYPICAL_YEAR_INPUT']`.
2. `grep -c "SizingPeriod:DesignDay," man/history/*.ddy` gives 120.
3. In `man/upload/report.md` the "Design days" section starts with the upload eligibility rule.
4. `man/upload/report.json` has `"mode": null`.
5. `uv run pytest -q tests/unit/design tests/unit/products` passes.
6. EnergyPlus (optional): with `ENERGYPLUS_DIR` set, `uv run pytest -q tests/eplus/test_ddy_eplus.py`.

## Files worth reading, in order
1. `src/meteoman/products/common.py`: `product_name`, `select_rows`, `month_keys`, and `build_report` (optional history, `mode=None`, `extra_sections`).
2. `src/meteoman/design/days.py`: turns each statistics row into a design day (PLAN 3.7, D24).
3. `src/meteoman/products/ddy.py`: the two runners, the eligibility rules, the file writing.
4. `tests/unit/design/test_days.py`, `tests/unit/products/test_ddy.py`, `tests/unit/products/test_common.py`: acceptance tests.
5. `tests/eplus/test_ddy_eplus.py`: EnergyPlus check, including the cold site.

## Known limits
- EnergyPlus tests skip locally without `ENERGYPLUS_DIR`; CI runs them. I did not run EnergyPlus in my sandbox.
- A heating enthalpy day whose humidity would be negative uses a humidity ratio of 0 (the coldest hour is then slightly above h_p).
- The API/UI wiring is not part of this card.

## Round 2 fixes

- Heating DB: the mean coincident wet bulb is no longer clamped to T_p, so the written day has W = W(T_p, MCWB) at any site (the clamp caused the cold-site miss).
- Cooling enthalpy writes h_p unchanged; heating enthalpy keeps the W_p >= 0 floor. Nothing is clamped (round 1): a needed humidity ratio outside 0..0.03 raises `RequestError` (month, kind, percentile, h_p, Max DB, W needed, 0.03) and no .ddy is written. The report has no `enthalpy_written_j_kg`. Any other content-driven failure while building the days (for example a sparse month with no usable daily range) is also a `RequestError`, so one sparse month fails the whole DDY (D4).
- The two strict-xfail tests in test_ddy_tester.py are now plain tests.
