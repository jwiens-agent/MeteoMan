# T17 TEST_REPORT (tester)

## Sandbox results (fresh `uv sync --locked`)
Commands: `uv sync --locked`; `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`.
Developer head 9bbdd99: all green, 893 passed. With my added file: 901 passed (8 new).

Added `tests/unit/preprocess/test_derive_tester.py`, using my own formulas and pvlib, not the code under test:

| Case | Result |
|---|---|
| closure_every_daytime_hour_pvlib_zenith (pvlib zenith at hour midpoint, apparent zenith < 85°, all hours, tol max(5 % GHI, 10)) | PASS |
| night_exactly_zero_pvlib (apparent zenith > 90.5° at start, mid and end; GHI, DNI, DHI, both ETR and 3 illuminance columns == 0.0) | PASS |
| kusuda_two_depths_independent (0.5 m and 4 m, own formula, monthly means by fine integration, < 0.05 K) | PASS |
| monthly_mean_dry_bulb_matches_pandas | PASS |
| station_pressure_from_altimeter_independent (A=1015 hPa, H=200 m gives about 991.2 hPa, rel 1e-9; flag DERIVED) | PASS |
| ir_one_row_independent (Clark-Allen, rel 1e-6; flag DERIVED) | PASS |
| derived_flags (WB, W, h, RH, IR DERIVED; dry bulb OBSERVED) | PASS |
| core_complete (18 core columns without NaN, after derive) | PASS |

## Acceptance criteria coverage
All five criteria (core non-NaN, closure, night zero, Kusuda ≤ 0.05 K with formula and source, DERIVED flags) are covered by developer tests and by my independent tests. Uncovered: none.

## Handoff notes
The handoff was accurate and followable. One catch: `meteoman.preprocess.derive` as an attribute is the function (it shadows the submodule), so import names with `from meteoman.preprocess.derive import ...`. Not a defect.

## Exact-head CI results
See the Verification section of PR #15 (https://github.com/jwiens-agent/MeteoMan/pull/15).
