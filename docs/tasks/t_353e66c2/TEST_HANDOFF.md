# T17 round 1: test handoff (card t_353e66c2)

Branch `feat/t17-derive`, PR #15. Architect's four changes: https://github.com/jwiens-agent/MeteoMan/pull/15#issuecomment-7539611261

## Setup
    git fetch origin && git checkout feat/t17-derive && git pull
    uv sync --locked

## Full suite
    uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
Expected: all green, 906 passed on the developer's sandbox run.

## Cases
1. Solar flags (derive.py). Tests `test_solar_flags_ghi_observed_dni_dhi_modelled` (a) and `test_solar_nan_split_is_flagged_missing` (b) in tests/unit/preprocess/test_derive.py.
   (a) Local-noon hour with GHI = 700 observed and DNI/DHI NaN: GHI stays 700 with flag OBSERVED; DNI and DHI become MODELLED.
   (b) Local-noon hour with GHI NaN and DNI = 600, DHI = 150: DNI/DHI end NaN and flagged MISSING (not OBSERVED).
   Also: night values zeroed are DERIVED; an exact 0 keeps its flag.
2. Diffusivity. `SOIL_DIFFUSIVITY_M2_DAY` = 0.025 * 0.09290304 * 24 = 0.0557418 m2/day. Recompute independently, then check Kusuda at two depths (e.g. 0.5 m and 4 m) with this value.
3. Altimeter. 1015 hPa (101500 Pa) at 200 m gives 99146.02 Pa (abs 0.01). `test_altimeter_round_trip_through_forward_formula` round-trips through A = (P-0.3)(1 + cH/(P-0.3)^n)^(1/n). Note: at 0 m the inverse adds 0.3 hPa (101325 -> 101355 Pa).
4. Missing columns. `test_missing_required_columns_raise[dry_bulb|dew_point]`: derive raises ValueError naming the missing column; input is not modified.

## Edits to test_derive_tester.py
Exactly two: `ALPHA = 0.025 * 0.09290304 * 24`, and the altimeter case (`test_station_pressure_from_altimeter_independent` now uses the exact inverse, expects 99146.02 Pa). Verify with `git diff a08fcad -- tests/unit/preprocess/test_derive_tester.py`.

## Other doc edits
OWNER_GUIDE.md of t_ca821d47 (diffusivity note); TEST_REPORT.md of t_ca821d47 (pointer only).
