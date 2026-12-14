# T33 test report (tester)

Branch `feat/t33-validation`, developer head cc377f4, PR #48 (draft). Tester file: `tests/external/test_validation_tester.py`.

## A. Sandbox results (not CI)

Stored run `validation/2026-12-11/` on the drive was readable from the sandbox. No ERA5 re-download.

| # | Case | Result |
|---|---|---|
| 1 | `pytest -m external tests/external` (developer's test) | PASS, 16 passed |
| 2 | Same with `METEOMAN_EXTERNAL_DIR=/nonexistent` | PASS, 16 skipped (tester file: 11 skipped, 2 passed that need no drive) |
| 3 | `pytest tests/external` (default run) | PASS, deselected |
| 4 | Recompute Chicago monthly DB, dew point, GHI vs TMYx (mean/max abs delta, March -3.66 K, annual GHI -5.0 %, March GHI -10.1 %) | PASS, matches VALIDATION.md (DB 0.84/3.66, dew 0.71/1.69) |
| 4b | Frankfurt dew point (1.29 / 2.82), Frankfurt DB (1.12 / 2.66), Singapore dew point (0.37 / 0.70) | PASS, match |
| 5 | AC7 Chicago: `validate_reference.py check --stations chicago` | PASS as a reproduction: 45 days tested, 39 at offset 0 = 86.7 % (documented AC7 FAIL, < 90 %) |
| 6 | AC1: 20 random observed hours per variable, regularised vs EPW within 0.05 | PASS, max diff 0.0 (34 874 rows in file). Note: the "regularised" column is the pipeline's own `regularise()` run a second time on the raw reports, so this shows that QC, fill and the EPW writer keep the values, not that the regulariser is right |
| 7 | AC5 CSV: header + 12 months | PASS |
| 8 | Hygiene: no tracked TMYx/comparison files added by the diff, no key pattern in VALIDATION.md, script or tests; no UUID-like key in any stored output | PASS |
| 8b | Exact key value search in stored files and docs | NOT RUN: no `.env` in the sandbox (test skips). Pattern search used instead |
| 9 | ruff check, ruff format --check, licences | PASS |
| 10 | Full suite `pytest -n 4 --dist loadfile` | PASS, 2843 passed, 11 skipped (the external tests are deselected) |

Notes on the sandbox runs:
- One earlier full run with `-n auto` ended with `INTERNALERROR KeyError: <WorkerController gw12>` and "3 failed, 2459 passed" (xdist crash under load, not a test assertion). A rerun with `-n 4` passed in full. I treat it as an xdist worker crash, not a code defect, but it is worth watching in CI.
- EnergyPlus: not run by me (no `ENERGYPLUS_DIR` in this sandbox). I rely on the stored eplus results from the developer (6 EPW, 3 DDY pass).

## B. Findings the owner must decide (documented in VALIDATION.md, tolerances unchanged)

These are product-level validation failures found by the run. They are explained in VALIDATION.md and I reproduced the numbers. They are not test failures.
- AC2 Chicago dry bulb: March -3.66 K, 12-month mean 0.84 K (limit 0.8 K).
- AC2 Frankfurt (reanalysis): DB, dew point, and December GHI -15.4 %.
- AC7 Chicago 86.7 % (< 90 %); AC7 Singapore not evaluable (0 clear days).
- AC2 Singapore and AC1 all stations pass.

## C. Defect and handoff notes

- `validate_reference.py check` overwrites `results.json` and drops the stored EnergyPlus results ("not run: ENERGYPLUS_DIR is not set") when EnergyPlus is not set. TEST_HANDOFF case 5 says "back up first"; I did, and restored the original afterwards. Minor: `check` should preserve existing eplus entries.
- `results.json` has the layout `stations.<name>.ac7`; the handoff does not say so.

## D. Acceptance criteria coverage

AC1 (case 6, plus developer's test), AC2 (cases 4, 4b), AC5 (case 7), AC7 (case 5). All covered. No uncovered criteria.

## E. CI on the exact head

Run 48910937389 on head 932e5be (the commit that added my tests and this report): job `ci` passed (6m0s). Round 1 exact head: `ci` run 48926668775 on 9e4bf5c passed. The later commits are report-only edits or have their own run; check the PR for the final head.

## Round 1 (developer head 06a6f0e; owner decision A2 / B2)

Tests: `tests/external/test_validation_round1_tester.py` (15 external tests, skip without the drive).
The same-year AC2 deltas and the AC7 centroid are computed with my own code from the pipeline's
2008-2022 history (`build_history`, cache hits only) and the TMYx EPW rows (source year of a month =
most frequent `year` value in that month's rows). The script's CSVs are not used.

| Case | Result |
|---|---|
| R1 `git check-ignore -v .env` matches (`.gitignore:20:.env`) | pass |
| R2 Same-year AC2, Chicago: Apr DB +0.09, DP -0.36, GHI -5.2 %; Feb 2011 GHI -26.3 %; May DB +0.38 | pass (within 0.06 K / 0.1 %) |
| R2 Same-year AC2, Frankfurt: Jan 2016 DB -0.14, Mar 2020 DB -0.62, Jul 2014 DB -1.00 | pass (source years match too) |
| R3 Chicago Mar (2024) and Aug (2023): source year outside 2008-2022, no history, "not comparable" | pass |
| R3 Chicago: 10 of 12 months comparable, GHI beyond 15 % only in Feb; 8 of 36 station-months not comparable in total | pass |
| R4 AC7 centroid: Chicago -2.0 min (1332 clear days), Frankfurt +1.6 (438), Singapore +3.5 (27); all within 10 min, at least 20 days | pass |
| R5 AC1 spot-check: 20 random observed Chicago hours (2022) for each of the 11 compared variables, raw GHCNh cache -> `regularise` -> compared with the AMY EPW (wind direction on the circle, ceiling 77777 for 22000 m or more) | pass, 0 mismatches |
| Re-run with drive (`tests/external`, `-m external`) | 49 passed, 1 skipped (key-leak test, no `.env`); the tester's shell had `CDSAPI_KEY` exported. Without the key the round-1 tests failed with CredentialsMissing (14 failures); fixed in round 2 |
| Re-run with `METEOMAN_EXTERNAL_DIR=/nonexistent` | 3 passed, 47 skipped (the 3 do not need the drive: `.env` ignore check and two others) |

Caveat for R5, stated plainly: this is the pipeline's own `regularise()` run a second time on the raw
reports. It shows that QC, fill and the EPW writer keep the regularised observed values; it does not
validate the regulariser itself. I used the history's observed flag so QC-dropped hours are not compared.

Not run by me: R6 (`check` without `ENERGYPLUS_DIR`) and R7/R8 beyond reading: R6 would rewrite the
stored `results.json` on the drive, so I left it to the developer's run; R8 (attribution) and R9 (docs) I
read in VALIDATION.md only. These are not automated by me.

Full suite: `ruff check`, `ruff format --check`, `check_licenses.py` clean. Serial
`uv run pytest -q`: 2852 passed, 11 skipped, 57 deselected (the external tests). In this sandbox
`pytest -n auto` / `-n 4` died with an xdist INTERNALERROR (`KeyError: <WorkerController>`), a
runner problem, not a test failure; CI runs it with xdist.

Criteria: AC1 (R5), AC2 (R2, R3), AC5 (round 0), AC7 (R4) covered. Handoff notes: R2 says "monthly
mean ... of that source year" without saying hour-24 rows or the month in LST; the calendar from
`timegrid.epw_fields` reproduced every expected number, so it was enough. The handoff states the
stored CSV is under `chicago/`, but the TMYx files are in `<external>/comparison`, not the run folder.
