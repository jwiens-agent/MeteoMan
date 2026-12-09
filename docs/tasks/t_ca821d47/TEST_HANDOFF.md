# T17 Derived quantities: test handoff

Branch `feat/t17-derive` (PR "T17: Derived quantities"). New code: `src/meteoman/preprocess/{__init__,derive,ground}.py`.
Tests: `tests/unit/preprocess/test_derive.py`, `test_ground.py`. Nothing else is changed.

## Setup

```
cd <worktree>
git fetch origin && git checkout feat/t17-derive
uv sync --locked
```

## Full suite (all offline)

```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest
```
Expected: every command exits 0 and pytest reports no failures. Do not compare against a fixed count; the count of record is the final head's `ci` run.

## Public API

* `derive(data: HourlyData, site: Site) -> HourlyData` (new object, input untouched).
* `ground_temperature_layers(monthly_mean_db_c, depths_m=(0.5, 2, 4), diffusivity_m2_day=0.02322576) -> list[GroundTemperatureLayer]`,
  `monthly_mean_dry_bulb(data, tz_offset_h)`, `fit_surface`, `kusuda`.
* Optional input columns `altimeter_setting_pa`, `sea_level_pressure_pa` (constants `ALTIMETER`, `SEA_LEVEL_PRESSURE`).

## Acceptance criteria and where they are tested

| Criterion | Test | Expected |
|---|---|---|
| Every EPW core field non-NaN after derive (gap-filled synthetic year, 8760 h) | `test_every_core_field_is_complete` | 0 NaN in 21 core columns |
| GHI ≈ DNI·cos z + DHI, all daytime hours | `test_closure_holds_for_every_daytime_hour` | every hour with midpoint zenith < 85° within max(5 % GHI, 10 Wh/m²) |
| Night solar exactly 0 | `test_night_solar_is_exactly_zero` | GHI, DNI, DHI, both ETR, 3 of the illuminance columns `== 0.0` for every hour where `interval_sun.sun_up` is False |
| Ground temps vs Kusuda ≤ 0.05 K | `test_layers_match_kusuda_formula_within_0_05_k` | max abs error < 0.05 K at 0.5, 2, 4 m; formula and source are quoted in the test file header |
| Derived columns flagged DERIVED | `test_derived_columns_are_flagged_derived` | WB, W, h, RH, IR, ETR, illuminance, derived pressure and sky cover are `Flag.DERIVED` (4); untouched observed values keep `OBSERVED` |

Other tests: bad DNI/DHI become `MODELLED` and consistent ones are kept; psychrometrics equal `meteoman.psychro`; IR equals the Clark–Allen formula; observed RH/IR are not overwritten; pressure priority (observed > altimeter > sea level > elevation); sky-cover copy and default (5 tenths); missing input columns are created; a daytime hour with NaN GHI stays NaN while night is 0.

## Independent checks for the tester (do not use the code under test)

1. Kusuda at two depths: `T(z,t) = Tm − As·exp(−z·√(π/(365α)))·cos(2π/365·(t − t0 − z/2·√(365/(πα))))`, α = 0.02322576 m²/day, t in days since 1 Jan, evaluated at mid-month (day 15.5, 45.0, 74.5, …). Build a sinusoidal dry-bulb year (e.g. Tm 11.5, As 14, t0 26), feed `monthly_mean_dry_bulb` → `ground_temperature_layers`; compare at 0.5 m and 4 m. Expected < 0.05 K.
2. Station pressure from altimeter: `P = (A^n − K·H)^(1/n)` with n = 0.190284, K = 8.417286e-5, P and A in hPa, H in m. E.g. A = 1015 hPa, H = 200 m gives about 991.2 hPa; call `altimeter_to_station_pressure(101500, 200)`.
3. IR: ε = (0.787 + 0.764·ln(T_dp/273))·(1 + 0.0224N − 0.0035N² + 0.00028N³), IR = ε·5.6697e-8·T_db⁴ (K, N = opaque tenths). Compare to one row of `derive` output.
4. Closure on every daytime hour and exact zeros at night: recompute zenith with pvlib yourself.

## Edge cases / failure paths

* Pressure present in the input is never replaced; flags stay `OBSERVED`.
* DNI/DHI missing everywhere → decomposed (`MODELLED`); GHI missing in daytime stays NaN (derive does not fill GHI).
* Dew point above dry bulb is capped at dry bulb for the psychrometric calls only.
* `monthly_mean_dry_bulb` raises `ValueError` when a month has no data; `fit_surface` raises on ≠ 12 or non-finite values.
* The input `HourlyData` must not be modified (`test_input_is_not_modified`).
