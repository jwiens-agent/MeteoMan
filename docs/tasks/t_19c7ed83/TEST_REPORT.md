# T36 test report (card t_19c7ed83, PR #56)

Developer head under test: 2dba829. Tester file added: `tests/unit/ddy/test_ac11_tester.py` (5 tests).

## Cases
| # | Case | Result |
|---|------|--------|
| 1 | Manifest sha256 test (`tests/unit/ddy/test_ac11_manifest.py`, 13 tests) | PASS |
| 2 | Mutation: appended a space to `north.ddy` | PASS (expected failure): `test_manifest_sha256_matches_the_case_files` and my independent hash test both FAIL; file restored with `git checkout` |
| 3 | References: 4 CSVs, 24 hourly rows per case day, hours 1..24, 7 north / 4 south days, ts1 and ts4 same environments, no NaN (my tests) | PASS |
| 4 | Eplus tests skip offline with ENERGYPLUS_DIR message (11 skipped, aarch64) | PASS |
| 5 | `test_ci_yaml_wiring`, `test_ci_skeleton_tester`, `test_ci_timeout_15_tester` | PASS |
| 6 | `env -u ENERGYPLUS_DIR scripts/ddy_profile_check.py --capture-refs X` | PASS: message "set ENERGYPLUS_DIR ...", exit 2 |
| 7 | ruff check, ruff format --check, `check_licenses.py` | PASS (48 packages) |
| 8 | ci.yml diff vs §17.4 and T1 rules (diff plus my regex test): one job `ci`, same triggers, paths-ignore, concurrency, timeout 15; only env var on the EnergyPlus step and one `actions/upload-artifact@v4` step (`if: failure()`, retention-days 3, if-no-files-found ignore) | PASS |

Commands: `uv run pytest -q tests/unit/ddy/test_ac11_manifest.py tests/unit/ddy/test_ac11_tester.py tests/eplus/... -rs` (32 passed, 11 skipped before my file; my file 5 passed), ruff and licence commands from the handoff.

## CI (run 49476322886, headSha 2dba829, job `ci`: success)
- Tests step: 3061 passed, 28 skipped.
- EnergyPlus check step: `tests/eplus/test_ddy_profiles_eplus.py` 11 PASSED, none skipped (4x no severe/fatal, 4x 24 hourly values, rdd variable names, references equal fresh capture within 1e-9, WeatherData listing); step total 22 passed in 23.5 s.
- `AC11 capture: 4 EnergyPlus runs in 1.2 s` (added time far under 60 s); `WeatherData folder exists: True; *.ddy files: 5`.
- The skipped steps were "Download EnergyPlus" (cache hit) and the failure-only upload.

## Full suite
Local `uv run pytest -n 2 --dist loadfile`: 3022 passed, 22 skipped, 8 failed in 13 min, all 8 in unrelated TMY/solar/ERA5 tests (e.g. test_tmy_round1, test_history_era5_batch). The PR changes no `src/` code. Re-running some of them alone was killed by this sandbox (memory), so the cause is not isolated; the same suite is green on CI at the same head (3061 passed), so I treat these as sandbox load artefacts, not T36 defects.

## Coverage of acceptance criteria
All covered: CI green with committed references; PR description items; wiring test; T1 rules; manifest sha256; 24 hourly values; 1e-9 equality; WeatherData listing.
Uncovered: none. The PR description contents were not re-read by me beyond the card summary.

## Notes on the handoff
- `README.md` changed (a 7-line paragraph) although it is not in T36's Files list; harmless docs, but scope drift.
- The handoff test count for the manifest file (13) and the commands were correct.
- Local full-suite runs need `-n 2` because of memory.

## Round 1 (tester)
Developer head under test: ebada04. New file: `tests/unit/ddy/test_ac11_tester_r1.py` (8 cases, all PASS).

| # | Case | Result |
|---|------|--------|
| R1 | Committed references load through `read_reference_csv` (24 values per variable) | PASS |
| R2 | Swapped `hour` cells of two rows in a copy of `north_ts1.csv` -> `ValueError` naming file and row | PASS |
| R3 | Whole rows swapped in `south_ts4.csv` -> `ValueError` | PASS |
| R4 | `+0.00005` Pa on one pressure hour -> `compare_days` returns exactly 1 problem | PASS |
| R5 | `+5e-10` and identical data -> no problems | PASS |
| R6 | Gate is absolute: `INTEGRITY_TOLERANCE == 1e-9`, `+8e-5` Pa on ~83400 Pa (would pass a relative 1e-9) still fails | PASS |
| R7 | ci.yml: `Tests` has `id: tests`; Cache/Download/EnergyPlus-check use `!cancelled() && steps.tests.outcome != 'skipped'` (no `success()`); upload still `failure()`; one `ci` job; timeout 15 | PASS |
| R8 | `git diff origin/main...HEAD -- README.md` is empty | PASS |
| R9 | Refresh route proven in CI: run 49484463057 (head 9b67ad8, temporary north.ddy edit): Tests failure; Cache EnergyPlus success; Download skipped (cache hit); EnergyPlus check success; Upload fresh EnergyPlus references success; artifact `eplus-references` 27422 bytes (not expired). Run 49486724048 (head 1b21ef8, edit reverted): success | PASS (checked with `gh run view`, `gh api .../artifacts`) |

Commands: `uv run pytest -q tests/unit/ddy tests/eplus tests/unit/test_ci_skeleton_tester.py tests/unit/test_ci_timeout_15_tester.py` -> 503 passed, 22 skipped (EnergyPlus not available, aarch64); `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py` clean (48 packages). Full suite not run locally (memory-killed in the sandbox); it runs in CI.

Criteria: items 1-4 covered above; item 5 (docs) read-only checked in the handoff, no automated test. Handoff: clear and correct.
