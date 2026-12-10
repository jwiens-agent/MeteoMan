# T24 DDY products: TEST_REPORT (card t_74e8553d), round 2

Verdict (sandbox): **PASS**. Reviewed head: developer's `5610056`, plus this report. Both round-1
defects are fixed and the developer removed the two `xfail` markers from
`tests/unit/products/test_ddy_tester.py`; the tests now pass as plain tests. The exact-head CI result
is recorded on the card (it exists only after this commit is pushed).

## Sandbox results (linux aarch64, fresh `uv sync --locked`)

```
uv sync --locked
uv run ruff check .; uv run ruff format --check .                 # clean (191 files formatted)
uv run pytest -q                                                  # 2261 passed, 11 skipped, 1 failed (ENOSPC, below)
ENERGYPLUS_DIR=<arm64 EnergyPlus 26.2.0> uv run pytest -q -m eplus tests/eplus/test_ddy_eplus.py -rs
                                                                  # 3 passed, 1 deselected, 0 skipped
uv run python scripts/eplus_check.py <AMY epw> <ddy>              # 4 generated DDYs, all exit 0
```
* The one failure, `test_ci_skeleton_tester.py::test_live_marker_collects_zero_and_exits_zero`, is
  `OSError: [Errno 28] No space left on device` (the sandbox `/tmp` is a full 512 MB tmpfs). It is not a
  T24 test. With `TMPDIR` on the scratch drive, `tests/unit/test_ci_skeleton_tester.py tests/unit/products`
  gives 113 passed. The exact-head CI run is the authoritative full-suite result.
* Round-1 defects re-verified: `test_very_cold_site_heating_db_humidity_ratio` and
  `test_very_humid_site_does_not_crash_with_a_bare_value_error` pass without xfail.
* `eplus_check.py` (paired with an AMY EPW from `run_amy`) on DDYs from fake reanalysis `bias_k` = +11,
  +12 (formerly crashing humid sites), -40 and -45 (very cold, h < 0 days): all exit 0, sizing run OK,
  0 severe, 0 fatal (only the minimal model's zero-cooling-load warning on the cold sites).
  `bias_k` = +7, -18, -27, -35 and the uploads were checked in round 1 and are in the unit tests.
* EnergyPlus came from another card's scratch folder (read only); I installed nothing.

The 12 cases of round 1 (120 days; heating DB T_p/W; cooling enthalpy within 100 J/kg; h<0 option A with
name, CSV h_p and comment; typical-year warning; AMY no warning; `?9` equals A7 and is never relabelled;
mode None; RequestError on unreadable upload) all pass. Every acceptance criterion is covered.

## Observations (not blocking)
* Fake reanalysis `bias_k` = +13 (a ~40 C mean site, not physical) raises
  `ValueError: month 7 cooling DB 0.4: no usable daily range` from the design-day builder. It is a
  different, pre-existing path from the enthalpy limit and outside the acceptance criteria.
* The handoff's "4 passed" for the eplus file is 3 passed + 1 deselected with `-m eplus`.

## Round 1 (architect decision: no clamp, typed errors) — tester

Reviewed head: 9403113. New tests: `tests/unit/products/test_ddy_tester_r1.py` (15 test items, own synthetic sites; behaviour only, no xfail, no source-text or history assertions).

### Sandbox results (separate from CI)
```
uv sync --locked                                              # clean
uv run ruff check . / ruff format --check . / scripts/check_licenses.py   # all clean (192 files formatted)
uv run pytest -q tests/unit/products/test_ddy_tester_r1.py    # 15 passed (7 s)
uv run pytest -q                                              # 2279 passed, 11 skipped, 7 deselected, 0 warnings
ENERGYPLUS_DIR=<arm64 EnergyPlus 26.2.0> uv run pytest -q -m eplus tests/eplus/test_ddy_eplus.py -rs   # 3 passed, 1 deselected
ENERGYPLUS_DIR=... uv run python scripts/eplus_check.py chicago.epw hr.ddy   # exit 0
```
(`TMPDIR` pointed at scratch: the sandbox `/tmp` is a full 512 MB tmpfs.)

| # | Case | Result |
|---|------|--------|
| 1a | Fake reanalysis bias +9.5 (one run, two tests): `run_ddy` raises `RequestError`; message has month, cooling, Enthalpy, 0.4, `h_p`, `Max DB`, the W needed (> 0.03) and `0.03`; no file at all left in the job dir | pass |
| 1b | The h_p and Max DB quoted in the message give W > 0.03 (self-consistent) | pass |
| 2a | Days level h = 131000 (MCDB 60) and 135000 (MCDB 58): HumidityRatio day with W = W(T,h) in 0..0.03, name keeps "Enthalpy", comment "Original enthalpy: <h>", report has h_p and no `enthalpy_written_j_kg` | pass x2 |
| 2b | W just over 0.03 (140000 at 50 C) raises `ValueError` naming 0.03; just under (140000 at 65 C) is written with h unchanged | pass |
| 2c | Heating enthalpy h_p = -30000 at -25 C: HumidityRatio day, W = 0 (floor kept), h_p reported | pass |
| 3 | Normal sites (bias -22 and 6): 120 unique days; every cooling Enthalpy day equals CSV h_p, every HR-encoded cooling day reproduces h_p (within 100 J/kg) with the "Original enthalpy" comment; 60 enthalpy rows; report JSON has `enthalpy_h_p_j_kg` and no `enthalpy_written_j_kg`; all HR values in 0..0.03 | pass x2 sites x3 tests |
| 4 | Sparse-month upload (TMYx with Feb, then Oct, cut to one dry-bulb hour a day): `RequestError` "month 2"/"month 10", no `.ddy`; unmodified upload still gives 120 days | pass |
| 5 | EnergyPlus 26.2.0 (arm64): generated DDY with HumidityRatio days from h = 131000, h = 135000, h = -16096 plus a DB day: sizing run and annual run OK, 0 severe, 0 fatal, 0 warnings | pass |

Items 1-4 of the architect's decision are verified: the clamp and `enthalpy_written_j_kg` are gone (no test or output refers to them), humidity ratio outside 0..0.03 and sparse months both raise `RequestError`, and normal output is unchanged.

### Notes
* EnergyPlus came from another card's scratch folder (read only); I installed nothing.
* Through the fake-reanalysis runner no site reaches h > 130000 with W <= 0.03: at ~38 C the first h above 130000 already needs W > 0.03 (+8: max h_p 129404 passes as plain Enthalpy; +8.3 raises). The HR-over-130000 path is therefore covered at days level and in EnergyPlus, not end to end through `run_ddy`. That is consistent with the developer's note on the architect's MCDB 55 example (W = 0.0306, raises).
* `origin/main` has moved on (T22 merged, f5f9344) and is not merged into this branch; the changed files do not overlap, so the PR should merge cleanly.

### Exact-head CI
Head 5db2a1f (the architect's ACCEPT record): CI run 48479239058 passed, and its EnergyPlus step ran `test_ddy_eplus.py`. (Placeholder "see below, filled in after the push" replaced in cleanup 4.)
Head 43babed (developer's 9403113 plus my tests and this report): CI run 48475884647, job `ci` **cancelled by the 10-minute job timeout** during the `Tests` step (Lint, Licence check passed; EnergyPlus steps skipped). The developer's run on 9403113 (48473390173) took 7m28s, so the suite is already close to the cap and my ~15 s of added tests plus runner variance tipped it over. The re-run was refused (`Resource not accessible by personal access token`), so the result for the next head is recorded in the card, not here.
