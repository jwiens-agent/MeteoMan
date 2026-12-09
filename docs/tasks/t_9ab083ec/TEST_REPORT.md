# T8 EnergyPlus check: TEST_REPORT (card t_9ab083ec, PR #22)

Developer head under test: 67d4ebb. Tester test file: `tests/eplus/test_eplus_tester.py` (13 cases).

## Sandbox results (Linux arm64, EnergyPlus 26.2.0-4bd7a1f26f arm64 tarball, uv sync --locked)

Setup: `ENERGYPLUS_DIR=~/scratch/t_9ab083ec/ep` (tarball removed afterwards). `energyplus --version` printed `EnergyPlus, Version 26.2.0-4bd7a1f26f`.

| # | Case | Result |
|---|------|--------|
| 1 | No variable: `env -u ENERGYPLUS_DIR uv run pytest -rs tests/eplus` skips the 3 dev eplus tests, reason "ENERGYPLUS_DIR is not set: point it at an EnergyPlus 26.2 install to run this" (dev file: 4 passed, 3 skipped) | PASS |
| 2 | `pytest -m eplus -rA` with the variable: 8 passed (3 dev + 5 tester), 0 skipped | PASS |
| 3 | CLI as a subprocess on the generated EPW/DDY: exit 0, output has `sizing run (DDY): OK`, `annual run (EPW): OK` (`test_cli_process_exit_0_on_generated_files`) | PASS |
| 4 | Broken DDY (wind speed 999): exit 1, `FAILED` and `SEVERE` printed (`test_cli_process_exit_1_on_broken_ddy_prints_severe` + dev test) | PASS |
| 5 | DDY has an in-range `Enthalpy` day and a negative-h day re-encoded as `HumidityRatio`; both accepted, 0 severe/fatal (`test_both_enthalpy_encodings_accepted_zero_severe`) | PASS |
| 6 | Bad usage: no variable gives exit 2 naming `ENERGYPLUS_DIR`; dir without `energyplus` gives exit 2 (2 tests) | PASS |
| 7 | Edge: DDY without `Site:Location` gives exit 1; malformed `SizingPeriod:DesignDay` object gives exit 1 | PASS |
| 8 | `parse_err` multi-line severe/fatal, `RunResult.ok` truth table | PASS |
| 9 | Static checks: `eplus` marker registered and 3 tests marked; `minimal.idf` has Version 26.2, Zone, Sizing:Zone, zone and system sizing flags Yes, ideal loads, RunPeriod Jan 1 to Dec 31; ci.yml has no `[skip ci]`, no matrix, tarball name, cache key on version, download guarded on cache-hit, `pytest -m eplus`, `timeout-minutes: 10`; README documents ENERGYPLUS_DIR, arm64, eplus_check.py; `src/` unchanged versus 6e0137a | PASS |

Full suite (`ruff check`, `ruff format --check`, `check_licenses.py`, `pytest`):
- With `ENERGYPLUS_DIR`: lint and licences OK. 1341 passed, 0 skipped on a rerun.
- Without it: 1333 passed, 8 skipped (3 dev + 5 tester eplus tests), all skip reasons name ENERGYPLUS_DIR.
- One unrelated flake: on the first with-variable run `tests/unit/jobs/test_jobs_tester.py::test_full_lifecycle_progress_never_decreases` (T25, not touched by T8) failed once; 4 later runs of it (3 alone, 1 full suite) passed. It looks timing-sensitive under load.

## Acceptance criteria coverage

| Criterion | Covered by |
|---|---|
| CI log shows eplus tests ran and passed | CI section below |
| Second CI run hits the cache | CI section below |
| Job under 10 min | `timeout-minutes: 10` static test, CI durations below |
| Local skip names the variable | cases 1 and 6 |
| Script exits non-zero on severe error (broken DDY) | cases 4 and 7 |
| README documents local check, arm64 tarball | case 9 |
| Negative-h and in-range enthalpy days accepted | case 5 |

No uncovered criterion.

## Handoff notes
- The handoff was accurate and followable. The arm64 download is about 234 MB. It was very slow from the sandbox, so I fetched it in parallel ranges, which is not described in the handoff.
- The developer edited `tests/unit/test_ci_skeleton_tester.py`, outside the allowed file list. The edit is disclosed and necessary, since the old rule forbade "energyplus" in ci.yml.
- The task says "system sizing on". The model turns it on through `SimulationControl` and has no `Sizing:System` object, which is fine for ideal loads.

## Exact-head CI

See the section appended below after the final push.

### CI on b08dc32 (developer 67d4ebb plus the tester tests), run 48406330408
- `ci` job conclusion: success, 21:11:57Z to 21:13:16Z (1m19s, limit 10 min).
- `Cache hit for: energyplus-26.2.0-linux-x86_64`; steps: Cache EnergyPlus success, Download EnergyPlus skipped, EnergyPlus check success.
- Eplus tests ran, not skipped: run 48406330408 passed 3 + 5 = 8 eplus tests (3 developer tests in `test_energyplus.py`, 5 tester tests in `test_eplus_tester.py`).
- Round 1 (developer): exact-head run 48408486781 on fix commit 5e87510 (the commit that deleted `test_src_untouched_by_t8`): `ci` success, EnergyPlus check step `8 passed, 1514 deselected` (0 skipped); default pytest step `1514 passed, 8 skipped`. The commit after it changes only docs, which `paths-ignore` excludes, so it has no `ci` run of its own.
- The default pytest step reports `1473 passed, 10 skipped` (the eplus tests skip there by design).
- Earlier developer runs: 6af89d4 run 48400798169 (cache miss, then save, 1m43s) and 67d4ebb run 48401586913 (cache hit, 1m22s).
- This report was added in a later docs-only commit. Its own `ci` run is checked separately before the verdict.
- Not done: I could not delete ~/scratch/t_9ab083ec (recursive delete is blocked); the 234 MB tarball is removed and the extracted install remains until the automatic cleanup.

## Round 1 (tester)

Reviewed head fc3fb7e (developer's fix round). No permanent tests added this round.

### Sandbox (full-history checkout, `ENERGYPLUS_DIR` unset)
- `git rev-parse --is-shallow-repository`: false.
- `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`: all OK, `1514 passed, 8 skipped` (the 8 are the eplus tests, skipped by design).
- `test_src_untouched_by_t8` is gone from `tests/eplus/test_eplus_tester.py` (diff shows only its deletion); `grep -rn untouched_by_t8 tests` finds nothing; no history-based test replaced it. File has 13 `def test_`.
- Changed files vs the merge commit 6cc2456: README.md, OWNER_GUIDE.md, TEST_REPORT.md, tests/eplus/test_eplus_tester.py only.
- Docs wording confirmed: OWNER_GUIDE.md says 8 skipped / 8 tests, "every pull request that changes more than docs (`paths-ignore` excludes `**/*.md` and `docs/**`)", and "accepted the synthetic EPW/DDY pair"; README.md:43 has the same qualification; TEST_REPORT.md says 3 + 5 = 8.

### CI (GitHub Actions, separate from sandbox)
- Run 48408851324 on exact head fc3fb7e: `ci` success. Lint "All checks passed!"; Tests `1514 passed, 8 skipped`; EnergyPlus check `collected 1522 items / 1514 deselected / 8 selected` then `8 passed, 1514 deselected in 6.09s` (0 skipped).
- Run 48408486781 on 5e87510: `ci` success, same counts.

### Handoff inaccuracies
- The developer said fc3fb7e had no `ci` run of its own. It does (run 48408851324); the Round 1 developer line above is therefore understated, not wrong in result.
- The tester commit that adds this section is docs-only, so `paths-ignore` gives it no `ci` run; the last code-bearing head with a green run is fc3fb7e.
