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
