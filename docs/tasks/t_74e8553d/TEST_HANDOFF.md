# T24 DDY products: tester handoff (card t_74e8553d)

Branch `feat/t24-ddy`. Push your changes with `git push origin HEAD:feat/t24-ddy`.

## Setup
```
git fetch origin && git checkout feat/t24-ddy
uv sync --locked
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py
uv run pytest -q
```
Expected: lint clean, licenses OK, `2246 passed, 11 skipped, 7 deselected` (the developer's count; the
eplus-marked tests are deselected by default and the skips are the older optional ones). 0 warnings, 0 failures. `tests/unit/design/test_days.py` (12),
`tests/unit/products/test_ddy.py` (32), `tests/unit/products/test_common.py` (8) and
`tests/eplus/test_ddy_eplus.py` (1 runs + 3 eplus).

## Manual run (fake sources and an upload)
```
uv run python docs/tasks/t_74e8553d/manual_run.py ~/scratch/t_74e8553d/man
```
Expect `history:` listing `MeteoMan_DDY_N41.98_W087.91_2022-2023.ddy`, `..._design_stats.csv`, `.zip`; then
`upload:` with the same three kinds named for the EPW's site and years, and
`upload warnings: ['TYPICAL_YEAR_INPUT']`. Open `report.md` in the output folders: "Design days" section.
The upload's first design-days entry is the eligibility policy line (`kind: policy`).

## Test cases (AC = T24 acceptance)
| # | Test | Input | Expected | AC |
|---|------|-------|----------|----|
| 1 | 120 days | fake-source history, defaults | 120 `SizingPeriod:DesignDay` with unique names; 36 cooling DB, 36 cooling enthalpy, 24 heating DB, 24 heating enthalpy | 120 days |
| 2 | Heating DB | each of 24 heating DB days | `Max DB - range*max(multiplier)` = T_p within 0.05 K; W(Max DB, WB) = W(T_p, MCWB) within 1e-5 | heating DB |
| 3 | Cooling enthalpy | 36 days | written `Enthalpy at Maximum Dry-Bulb` = h_p within 100 J/kg; Max DB = MCDB | cooling enthalpy |
| 4 | Cold site h < 0 | `test_cold_site_heating_enthalpy_below_zero_is_written_as_humidity_ratio` (and your own site at -25 C) | `HumidityRatio` field, comment `Original enthalpy: -...`, name unchanged, h_p in CSV and report (`enthalpy_h_p_j_kg`) | option A |
| 5 | `?9` upload | `tmyx_small.epw` with every flag `?9` | stats rows = 120 under the upload rule, 0 under observed-only; flags stay MODELLED, never OBSERVED | `?9` |
| 6 | Typical year | `tmyx_small.epw` | DDY + one warning `TYPICAL_YEAR_INPUT`; `mode` is `null` in report.json | upload |
| 7 | AMY upload | the AMY product of the fake sources | DDY, no warnings | upload |
| 8 | Policy in report | any upload | `report.md` and `report.json` state the eligibility rule | policy |
| 9 | Naming/bundle | any run | `MeteoMan_DDY_<site>_<years>.ddy`, `_design_stats.csv`, zip holds both plus `report.json`, `report.md` | files |

Use your own cold-site and hot-humid synthetic histories (change `tests/support/synth.py` style inputs in a
scratch copy, not the repo) and a real-style `?9` EPW.

## EnergyPlus (arm64 26.2.0 in `~/scratch/t_74e8553d/`, delete afterwards)
```
export ENERGYPLUS_DIR=~/scratch/t_74e8553d/<install dir>
uv run pytest -q tests/eplus/test_ddy_eplus.py -rs
```
Expect 4 passed, none skipped. Also run `scripts/eplus_check.py` on a generated `.ddy` (see
`tests/eplus/test_energyplus.py` for the EPW to pair it with). In the CI log of the final head, quote
`tests/eplus/test_ddy_eplus.py` passing in the eplus step.

## Edge cases
- Month with too many ineligible values: dropped, listed in `excluded_months`, `MONTH_EXCLUDED` warning
  (`test_month_exclusion_follows_the_modes_eligibility`).
- Reanalysis mode: gridded values count (D23), no month is excluded for being "not observed".
- Bad requests (period order, options) are `RequestError` (parametrised test).
- Upload with an unreadable EPW or no eligible hours: `RequestError`, no partial output.
- A one-day EPW gives only that month's 10 days (documented, tested).
- `common.py`: T20's `test_amy.py` passes unchanged.

## Round 2 fixes

- Heating DB: the mean coincident wet bulb is no longer clamped to T_p, so the written day has W = W(T_p, MCWB) at any site (the clamp caused the cold-site miss).
- Cooling enthalpy writes h_p unchanged; heating enthalpy keeps the W_p >= 0 floor. Superseded by the Round 1 section below: nothing is limited; an out-of-range humidity ratio raises `RequestError`.
- The two strict-xfail tests in test_ddy_tester.py are now plain tests.

## Round 1 (architect decision on PR #35: no clamp, typed errors)

Setup: `uv sync --locked`. Full suite: `uv run pytest -q` (expected: all pass, 0 warnings; the eplus DDY test runs only where EnergyPlus is installed).

| # | What | Input | Expected |
|---|------|-------|----------|
| R1 | Very humid site raises | `tests/unit/products/test_ddy_tester.py::test_very_humid_site_raises_request_error_naming_h_p_and_limit_and_writes_no_ddy` (fake reanalysis bias +9) | `RequestError`; message has the month, kind, percentile, `h_p`, `Max DB`, `humidity ratio` needed and `0.03`; no `.ddy` in the job dir |
| R2 | Days level raise | `test_days.py::test_cooling_enthalpy_needing_w_over_limit_raises_naming_the_row` (h 160000, MCDB 30) | `ValueError` naming month 1, cooling, Enthalpy, 0.4, 160000, 30.0, 0.03 |
| R3 | h > 130000 with W <= 0.03 | `test_days.py::test_cooling_enthalpy_above_130000_with_w_in_range_is_humidity_ratio_day` (MCDB 58, h 135000) | `HumidityRatio` day = W(58, 135000), name has "Enthalpy", comment "Original enthalpy", report has h_p and no `enthalpy_written_j_kg` |
| R4 | Normal sites unchanged | `cold`/`hot` fixtures in test_ddy_tester.py | 120 days; every enthalpy day is h_p of the CSV (no clamp) |
| R5 | Sparse month upload | `test_upload_with_a_sparse_month_is_a_request_error_and_writes_no_ddy` (tmyx_small with July reduced to one dry-bulb hour a day) | `RequestError` containing "month 7"; no `.ddy` |

Also check: `run_ddy` raises `RequestError` (not `ValueError`) for the same causes; the upload report's policy entry name is the rule text with no doubled "Eligibility rule:" prefix. EnergyPlus: run `scripts/eplus_check.py` on a generated DDY with a HumidityRatio-encoded day (the existing eplus test covers it).
