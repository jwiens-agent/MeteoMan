# T36 test handoff: AC11 harness and EnergyPlus reference capture

Branch `feat/t36-ac11-harness`, PR #56. Card t_19c7ed83. Plan: docs/PLAN.md §17, §18, §20 T36.

## Setup (offline, aarch64 is fine)
```
git fetch origin && git checkout feat/t36-ac11-harness
export TMPDIR=$HOME/scratch/t36test && mkdir -p $TMPDIR
uv sync --locked
```
EnergyPlus cannot run locally (x86-64 only); the EnergyPlus tests skip with a message. Use CI for them.
Note: the full suite needs RAM; if workers die with exit 137 or `INTERNALERROR ... KeyError: WorkerController`, use `-n 2` or run folders separately.

## Offline cases
| # | Test | Command | Expected | Covers |
|---|------|---------|----------|--------|
| 1 | Manifest sha256 equals case files | `uv run pytest -q tests/unit/ddy/test_ac11_manifest.py` | all pass (14 tests) | manifest + sha256 unit test |
| 2 | Change a case file, rerun 1 (append a space to `north.ddy`, then `git checkout` it) | same | `test_manifest_sha256_matches_the_case_files` FAILS naming north.ddy | hashes catch edits |
| 3 | References are complete | in 1: `test_committed_references_exist_with_24_hours_per_case_day` | passes: 4 CSVs, 7 north days and 4 south days, 24 rows each (168/96 data rows + header) | 24 hourly values |
| 4 | Eplus tests skip without install | `uv run pytest -q tests/eplus/test_ddy_profiles_eplus.py` | all skipped, message names ENERGYPLUS_DIR | |
| 5 | Wiring test | `uv run pytest -q tests/eplus/test_eplus_tester.py::test_ci_yaml_wiring tests/unit/test_ci_skeleton_tester.py tests/unit/test_ci_timeout_15_tester.py` | pass | T1 rules |
| 6 | Script usage | `env -u ENERGYPLUS_DIR uv run python scripts/ddy_profile_check.py --capture-refs /tmp/x; echo $?` | message naming ENERGYPLUS_DIR, exit 2 | |
| 7 | Lint | `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py` | clean | |

## CI cases (check the logs of the final head's `ci` run: `gh run view <id> --log`)
- `EnergyPlus check` step: `tests/eplus/test_ddy_profiles_eplus.py` tests PASSED (not skipped): 4x `test_case_runs_with_no_severe_or_fatal_errors`, 4x `test_every_case_day_has_24_hourly_values...`, `test_variable_names_are_listed_in_the_rdd`, `test_committed_references_equal_fresh_capture` (1e-9), `test_lists_weatherdata_ddy_files_of_the_install`.
- Log line `AC11 capture: 4 EnergyPlus runs in N s` (first run: 1.4 s); `WeatherData folder exists: True; *.ddy files: 5`.
- `git diff main -- .github/workflows/ci.yml`: only `env: METEOMAN_EPLUS_REF_OUT` on the EnergyPlus step and one `actions/upload-artifact@v4` step (`if: failure()`, `retention-days: 3`, `if-no-files-found: ignore`). Still one job `ci`, same triggers, paths-ignore, concurrency, timeout 15.
- Failure path (already seen on the first CI run 49473347982): with the placeholder manifest the references test failed and artifact `eplus-references` held the 4 CSVs and manifest; those are the committed files.

## Edge cases
- N5 (WB near DB, large range), N6 (range 0, pressure blank, DST Yes), N7 (pressure 20 % off, EnergyPlus replaced it with 83011 Pa), S2 (WB = DB) all run with 0 severe.
- Full suite: `uv run pytest -n auto --dist loadfile`; expected 3059+14 passed, 28 skipped on CI (3059 passed on the first run, before the added tests).
