# T24 DDY products: TEST_REPORT (card t_74e8553d)

Verdict: **CHANGES REQUESTED** (two defects found with the tester's own synthetic sites; every
other criterion passes). Reviewed head: developer's `c6c8284`, plus this report and
`tests/unit/products/test_ddy_tester.py`. The CI result of the pushed head is recorded on the card,
not here (it exists only after this commit is pushed).

## Sandbox results (linux aarch64, fresh `uv sync --locked`)

Commands:
```
uv sync --locked
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py
uv run pytest -q                                  # baseline on c6c8284: 2246 passed, 11 skipped, 7 deselected
uv run pytest -q                                  # with tester tests: 2258 passed, 11 skipped, 7 deselected, 2 xfailed
ENERGYPLUS_DIR=<arm64 EnergyPlus 26.2.0> uv run pytest -q -m eplus tests/eplus/test_ddy_eplus.py -rs
                                                  # 3 passed, 1 deselected (the non-eplus test), 0 skipped
ENERGYPLUS_DIR=... uv run python scripts/eplus_check.py <epw> <ddy>   # see below
```
Lint, format and licence checks clean. 0 warnings (plain `pytest -q` shows none).

Tester sites: fake reanalysis with `bias_k` (the synthetic Chicago weather shifted by that many K):
-18 K "cold", -35 K "very cold", +7 K "hot-humid" (peak h about 125 kJ/kg), and uploads of
`tmyx_small.epw` (typical year), of an AMY product made by `run_amy`, and of `tmyx_small.epw` with all
flags `?9` (and, for comparison, all `A7`).

| # | Test (`test_ddy_tester.py`) | Result | Criterion |
|---|---|---|---|
| 1 | `test_120_days_with_the_right_split[cold,hot]` | pass | 120 days; 36/36/24/24 split; 120 CSV rows |
| 2 | `test_heating_db_days_hit_t_p_and_w[cold,hot]` | pass | heating DB: min of default profile = T_p (0.05 K), W = W(T_p, MCWB) (1e-5) |
| 3 | `test_very_cold_site_heating_db_humidity_ratio` | **xfail (defect 1)** | same criterion, T_p about -33 C |
| 4 | `test_cooling_enthalpy_peak_hour_matches_h_p` | pass | cooling enthalpy day peak = h_p within 100 J/kg (both sites) |
| 5 | `test_cold_site_negative_enthalpy_days_are_written_as_humidity_ratio` | pass | h < 0: HumidityRatio, comment, name and CSV h_p kept; in-range days stay Enthalpy |
| 6 | `test_humid_site_enthalpy_days_in_range_stay_enthalpy_type` | pass | in-range enthalpy kept as Enthalpy |
| 7 | `test_very_humid_site_does_not_crash_with_a_bare_value_error` | **xfail (defect 2)** | h above range |
| 8 | `test_report_carries_enthalpy_of_every_enthalpy_day` | pass | h_p in report (negative values included) |
| 9 | `test_typical_year_upload_warns_and_has_no_mode` | pass | DDY + `TYPICAL_YEAR_INPUT`, mode `null`, rule in report.md |
| 10 | `test_amy_upload_has_no_warning` | pass | AMY upload: no warning, 120 days |
| 11 | `test_q9_upload_equals_a7_upload_and_is_not_relabelled` | pass | `?9` upload gives the same days as `A7`; rule stated |
| 12 | `test_unreadable_upload_is_a_request_error_and_leaves_no_files` | pass | RequestError, no partial output |

The two xfail tests are `strict=True`: when the defects are fixed they XPASS and fail CI, so the
developer must delete the marker.

EnergyPlus (arm64 26.2.0, reused read-only from another card's scratch folder; I did not install or
delete it): `scripts/eplus_check.py` paired with an AMY EPW of the same site: DDY from the normal
fake history, the very cold (-35 K) history (has `HumidityRatio` days from h < 0), the hot-humid
history and the typical-year upload DDY: all four exit 0, 0 severe, 0 fatal (only the zone-load
warning of the minimal model, plus a location-difference warning for the upload paired with a
different site's EPW).

## Defects (reproduce with the two xfail tests)

1. **Heating DB humidity ratio misses AC at cold sites.** For T_p below about -33 C, `Wd`
   (W from the written Max DB and wet bulb) differs from W(T_p, MCWB) by more than 1e-5.
   Example (bias -27 K, Jan 99.6 %): T_p -33, written W 1.694e-4 vs target 1.865e-4 (diff
   1.7e-5). At bias -35 K the January day gives 7.0e-5 vs 1.26e-4 (diff 5.6e-5), and four more
   months (Feb, Mar, Dec) are over 1e-5. Months warmer than about -30 C are exact (diff < 1e-7).
   Cause seen in `design/days.py` heating DB branch: `wet_bulb_from_w(max_db, w_p, p)` followed by
   `w_from_wet_bulb`; the pair is not an inverse at very low temperatures (ice-bulb branch), so the
   round trip loses moisture. The acceptance criterion names no minimum temperature.
2. **Out-of-range-high enthalpy crashes.** A cooling enthalpy day with h above about 125-130 kJ/kg
   needs W above 0.03 kg/kg (E+ limit, also the `DesignDay` limit), so `design_day_for_row` raises
   `ValueError: humidity ratio from enthalpy must be within 0.0..0.03, got 0.0365...` out of
   `run_ddy`. Reproduced with fake reanalysis `bias_k=9` (and 8.5, 10, 12, 14); `bias_k=8` passes. The AC says
   such days are written as `HumidityRatio` = W(Max DB, h) with the DDY comment; here the run dies,
   and with a bare `ValueError` rather than `RequestError` or a warning. Hot-humid Gulf sites hit this.
   Expected: either clamp W to 0.03 with a warning, or drop the day with a warning.

## Coverage of the acceptance criteria

All of: 120 days (1), heating DB (2; defect 1 at very cold sites), cooling enthalpy (4), outside range
option A (5; the high side fails, defect 2), uploads: policy, `?9`, mode `None`, typical-year warning,
AMY no warning (9-11), eplus test and script (EnergyPlus section). No criterion is uncovered.

## Handoff notes

* The handoff expects "4 passed" for `tests/eplus/test_ddy_eplus.py`; with `-m eplus` it is 3 passed
  plus 1 deselected non-eplus test (the file has 1 default test + 3 eplus).
* A cold heating enthalpy day with h_p < 0 is often still written as `Enthalpy` because the written
  enthalpy is taken at Max DB = MCDB + range (warmer than the coldest hour), so it can be in range even
  though h_p in the CSV is negative. That matches `days.py`'s docstring (D24), so I treated it as
  correct. The handoff phrase "h < 0 written as HumidityRatio" is true only when the written enthalpy
  is out of range (e.g. -35 K site, January).
* `/tmp` in the sandbox was 100 % full; the first pytest run could not start until I moved my own
  `pytest-of-root` out of `/tmp` (deletes are blocked for single-query runs). Not a project issue.
