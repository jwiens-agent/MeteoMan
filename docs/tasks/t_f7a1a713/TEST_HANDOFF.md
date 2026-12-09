# T9 Test handoff

## Setup
```
cd <repo>   # branch feat/t9-solar
uv sync --locked
```

## Full suite
```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
```
Expected: lint clean, licenses OK, all tests pass (do not rely on a fixed count; read CI).
Solar tests only: `uv run pytest tests/unit/solar -q`.

## Test cases
| # | What | Where | Expected | AC |
|---|------|-------|----------|----|
| 1 | Solar noon hour at lon -87.9/UTC-6, -3.7/UTC+1, 151.2/UTC+10 and +5.5 (lon 82.5), five dates each | `test_solar_position.py::test_ac7_peak_ghi_hour_contains_solar_noon_lst` | Max clear-sky GHI lands in EPW hour `floor(noon_LST)+1`, noon from SPA transit | AC7 |
| 2 | Decomposition of clear-sky GHI | `test_solar_split.py::test_decomposition_...within_10_percent` | DNI within 10 % of pvlib clear-sky DNI where zenith < 60 | P7 |
| 3 | Closure after split, clear and noisy GHI | `test_closure_holds_after_split` | residual <= max(5 % GHI, 10) at zenith < 85; no NaN | 3.5 |
| 4 | Night zeroing | `test_night_is_zero_including_input_noise` | GHI=DNI=DHI=0 whole-night, model `night`, not flagged | P7 |
| 5 | Keep consistent values, flag inconsistent | `test_good_power_values...`, `test_inconsistent_values...` | `kept` unflagged; bad DNI replaced, `modelled` true | D12 |
| 6 | IR, 5 hand cases | `test_solar_sky.py::test_horizontal_ir_matches_hand_calculation_within_1_w_m2` | within 1 W/m2 of 341.21, 331.83, 464.94, 254.63, 222.29 | IR |
| 7 | Perez, 3 hand cases | `test_solar_illuminance.py::test_perez_illuminance_matches_hand_computed_table_cases_within_2_percent` | within 2 % | D14 |

## Independent checks to do by hand
* IR: pick two cases, recompute with EnergyPlus Engineering Reference "Infrared Radiation from the Sky"
  (eps = (0.787 + 0.764 ln(Tdp/273)) (1 + 0.0224N - 0.0035N^2 + 0.00028N^3), IR = eps sigma Tdb^4,
  sigma = 5.6697e-8, K = C + 273.15).
* Perez: pick two cases, recompute with Perez et al. 1990 Table 1, Table 4 and eqns (1)-(10); check
  the coefficient rows against the paper, including bin edges (right-closed: 1.065 is bin 1).
* Solar noon: try another longitude/zone (e.g. +5.5) with `solar_noon_lst_hour`.

## Edge cases
* Sunrise/sunset hours: `test_sun_up_fraction_partial...`, `test_sunrise_interval_with_midpoint_sun...`
  (midpoint sun below horizon, part of hour sunlit: not zeroed, all diffuse).
* Polar night/midnight sun: `test_polar_night_has_no_sun_and_midnight_sun_has_all`.
* Missing GHI stays NaN with model `missing`; missing DNI/DHI is decomposed.
* Non-UTC grid raises ValueError. Perez: dew point NaN gives NaN by day, 0 at night; DHI=0 stays finite.
* oktas: 9 means obscured (10 tenths); out of range gives NaN.
