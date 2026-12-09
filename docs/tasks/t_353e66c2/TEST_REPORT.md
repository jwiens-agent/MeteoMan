# T17 round 1 — TEST_REPORT (card t_353e66c2, PR #15)

Developer head under test: ba4e15e. Tester adds `tests/unit/preprocess/test_derive_round1_tester.py` (8 cases) and this report.

## Sandbox (fresh `uv sync --locked`)
Commands: `uv sync --locked`; `uv run ruff check .`; `uv run ruff format --check .`; `uv run python scripts/check_licenses.py`; `uv run pytest -q`.
- ruff check: pass. ruff format: pass. licenses: OK.
- pytest on ba4e15e: 906 passed. With the 8 tester cases: 914 passed, 0 failed.

## Cases (all PASS)
| Case | Result |
|---|---|
| test_altimeter_1015_at_200m_and_round_trip (own script: 1015 hPa @ 200 m = 99146.02 Pa ±0.01; forward formula round trip to 1e-9 hPa at 9 A/H combos) | PASS |
| test_diffusivity_conversion (0.025 ft²/h × 0.3048² × 24 = 0.0557418 m²/day) | PASS |
| test_kusuda_two_depths_new_constant (own fit + Kusuda at 0.5 m and 4 m, ±0.006 °C; 4 m damping differs from old constant) | PASS |
| test_regression_a_ghi_observed_dni_dhi_modelled (local-noon, GHI 700 OBSERVED stays; DNI/DHI MODELLED) | PASS |
| test_regression_b_nan_split_flagged_missing (GHI NaN, DNI 600/DHI 150: DNI/DHI NaN and MISSING) | PASS |
| test_night_zeroing_derived_and_exact_zero_keeps_flag | PASS |
| test_missing_required_column_raises_naming_it[dry_bulb_c, dew_point_c] | PASS |

Mutation check: with a08fcad's derive.py/ground.py restored, 7 of the 8 tester cases fail (as intended), then restored.

## Edits to test_derive_tester.py since a08fcad (`git diff a08fcad -- tests/unit/preprocess/test_derive_tester.py`)
1. `ALPHA = 0.025 * 0.09290304 * 24` (diffusivity constant).
2. `test_station_pressure_from_altimeter_independent`: oracle now the exact inverse, expects 99146.02 Pa (altimeter case).
Nothing else changed: within the permitted scope.

## Other checks
- Only permitted paths changed (derive.py, ground.py, tests/unit/preprocess/*, t_ca821d47 OWNER_GUIDE/TEST_REPORT pointer, docs/tasks/t_353e66c2). TEST_REPORT pointer of t_ca821d47 now points to the PR Verification section.
- Not in the handoff: the developer also changed `altimeter_to_station_pressure(101325, 0) == 101325` to 101355 in test_derive.py; correct (inverse adds 0.3 hPa), and disclosed in the card summary.
- All card criteria 1–4 covered. Uncovered: none.

## Exact-head CI
A report cannot name its own commit SHA, so the exact-head SHA, CI run id and `ci` conclusion are recorded in the PR #15 Verification section and the card's completion summary. Prior commit 12348c2 (developer ba4e15e + tester tests) had `ci` success (run 48225708947, 950 passed in CI vs 914 in the sandbox; the difference was not investigated). This report-only commit's CI result is quoted in the PR body.
