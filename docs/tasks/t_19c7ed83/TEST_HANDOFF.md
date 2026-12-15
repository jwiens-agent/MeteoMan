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
| 1 | Manifest sha256 equals case files | `uv run pytest -q tests/unit/ddy/test_ac11_manifest.py` | all pass (13 tests) | manifest + sha256 unit test |
| 2 | Change a case file, rerun 1 (append a space to `north.ddy`, then `git checkout` it) | same | `test_manifest_sha256_matches_the_case_files` FAILS naming north.ddy | hashes catch edits |
| 3 | References are complete | in 1: `test_committed_references_exist_with_24_hours_per_case_day` | passes: 4 CSVs, 7 north days and 4 south days, 24 rows each (168/96 data rows + header) | 24 hourly values |
| 4 | Eplus tests skip without install | `uv run pytest -q tests/eplus/test_ddy_profiles_eplus.py` | all skipped, message names ENERGYPLUS_DIR | |
| 5 | Wiring test | `uv run pytest -q tests/eplus/test_eplus_tester.py::test_ci_yaml_wiring tests/unit/test_ci_skeleton_tester.py tests/unit/test_ci_timeout_15_tester.py` | pass | T1 rules |
| 6 | Script usage | `env -u ENERGYPLUS_DIR uv run python scripts/ddy_profile_check.py --capture-refs /tmp/x; echo $?` | message naming ENERGYPLUS_DIR, exit 2 | |
| 7 | Lint | `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py` | clean | |

## CI cases (check the logs of the final head's `ci` run: `gh run view <id> --log`)
- `EnergyPlus check` step: `tests/eplus/test_ddy_profiles_eplus.py` tests PASSED (not skipped): 4x `test_case_runs_with_no_severe_or_fatal_errors`, 4x `test_every_case_day_has_24_hourly_values...`, `test_variable_names_are_listed_in_the_rdd`, `test_committed_references_equal_fresh_capture` (1e-9), `test_lists_weatherdata_ddy_files_of_the_install`.
- Log line `AC11 capture: 4 EnergyPlus runs in N s` (first run, historical: 1.4 s); `WeatherData folder exists: True; *.ddy files: 5`.
- `git diff main -- .github/workflows/ci.yml`: only `env: METEOMAN_EPLUS_REF_OUT` on the EnergyPlus step and one `actions/upload-artifact@v4` step (`if: failure()`, `retention-days: 3`, `if-no-files-found: ignore`). Still one job `ci`, same triggers, paths-ignore, concurrency, timeout 15.
- Failure path (already seen on the first CI run 49473347982): with the placeholder manifest the references test failed and artifact `eplus-references` held the 4 CSVs and manifest; those are the committed files.

## Edge cases
- N5 (WB near DB, large range), N6 (range 0, pressure blank, DST Yes), N7 (pressure 20 % off, EnergyPlus replaced it with 83011 Pa), S2 (WB = DB) all run with 0 severe.
- Full suite: `uv run pytest -n auto --dist loadfile`; historical first-round figures on CI: 3061 passed, 28 skipped; eplus step: 22 passed. Round 1 figures are below.

## Round 1 (architect CHANGES, comment 7726270194)
Setup as above (`git fetch origin && git checkout feat/t36-ac11-harness && git pull --ff-only`). Use `export TMPDIR=$HOME/scratch/t36test`.

### Offline cases (no EnergyPlus)
| # | What | Command / input | Expected | Covers |
|---|------|-----------------|----------|--------|
| R1 | Swapped hour labels are caught | `uv run pytest -q tests/unit/ddy/test_ac11_manifest.py -k "swapped or reordered or duplicated or missing_hour or short_final or split_environment or names_the_environment"` | 7 pass. By hand: swap the `hour` cells of rows 2 and 3 in a copy of `north_ts1.csv`, call `dpc.read_reference_csv`: `ValueError` naming `north_ts1.csv`, the environment and `row 2` | item 2 |
| R2 | Gate is absolute 1e-9 | `... -k gate` | 4 pass. By hand: add `0.00005` to `pressure` hour 1 of one day in a loaded reference, `dpc.compare_days(committed, fresh, "x")` returns one problem; `+5e-10` returns none | item 3 |
| R3 | ci.yml wiring | `uv run pytest -q tests/eplus/test_eplus_tester.py::test_ci_yaml_wiring tests/unit/test_ci_skeleton_tester.py tests/unit/test_ci_timeout_15_tester.py tests/unit/ddy/test_ac11_tester.py` | pass. Read ci.yml: `Tests` has `id: tests`; `Cache EnergyPlus`, `EnergyPlus check` have `if: ${{ !cancelled() && steps.tests.outcome != 'skipped' }}`; `Download EnergyPlus` has the same plus `cache-hit != 'true'`; upload step still `if: failure()` | item 1 |
| R4 | A hash mismatch no longer blocks EnergyPlus | read the CI run 49484463057 below | `Tests: failure`, then `Cache EnergyPlus`, `EnergyPlus check`, `Upload fresh EnergyPlus references` all `success` | item 1 |
| R5 | README unchanged | `git diff origin/main...HEAD -- README.md` | empty | item 4 |
| R6 | Lint | `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py` | clean | |

### CI runs for the refresh route (item 1)
1. **49484463057** (head 9b67ad8): code fixes plus a TEMPORARY comment-only first line in `north.ddy`. `Tests` failed with exactly 2 offline failures (`test_manifest_sha256_matches_the_case_files`, `test_manifest_sha256_independent`), the EnergyPlus step still ran (22 passed, `AC11 capture: 4 EnergyPlus runs in 1.0 s`) and the artifact `eplus-references` held 4 CSVs plus `manifest.json` (north.ddy sha256 `98da9d0d...`). The 4 CSVs were byte-identical to the committed ones (a comment changes no result).
2. **49485487136** (head 46db63e): that artifact's `manifest.json` committed: green.
3. **49486724048** (head 1b21ef8): temporary edit and manifest reverted: green. Tests 3381 passed, 28 skipped; EnergyPlus step 22 passed in 21.45 s (step 22 s), `AC11 capture: 4 EnergyPlus runs in 1.1 s`. These are the figures of the reviewed code.
4. The final head is a merge of origin/main (T35, PR #55) on top of 1b21ef8, which CI already tested through the PR merge ref; its own `ci` run is the one for the head sha (check `gh run list --branch feat/t36-ac11-harness`).
Artifacts expire after 3 days; the facts above are recorded here.

### Edge cases
- Round 1 reader: an extra 25th row of one day, a blank hour cell, a lower/upper-case environment name that returns later: all `ValueError` naming file and row.
- Full suite on a small machine: `-n 2` or per folder; `tests/unit/api` can be killed by memory (exit 137) on the sandbox, not related.
- Full suite: `uv run pytest -n auto --dist loadfile`; CI expected: 3381 passed, 28 skipped (includes T35); eplus step 22 passed.
