# T18 test report (tester)

PR: https://github.com/jwiens-agent/MeteoMan/pull/32, branch `feat/t18-history`, developer head 31abee8.

## Sandbox results (not CI)

Setup: `uv sync --locked` (clean). Tests added: `tests/unit/pipeline/test_history_tester.py` (37 tests, all behavioural; a
per-file autouse fixture makes `socket.connect`, `create_connection` and `getaddrinfo` raise, so any network access fails).

Commands:

    uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py   # clean / OK
    uv run pytest -q tests/unit/pipeline/test_history_tester.py                                       # 37 passed
    TMPDIR=~/scratch/... uv run pytest -q --basetemp=~/scratch/...                                    # 2075 passed, 8 skipped, 7 deselected

(2038 developer tests + 37 mine.) Note: the sandbox `/tmp` (512 MB) filled up during one run and caused 12 unrelated
`OSError` failures in other files (catalog, power, ci skeleton); with `--basetemp`/`TMPDIR` on scratch the full suite is green. Environmental, not a code defect.

## Cases (all PASS)

| Criterion | Tests |
|---|---|
| 3-day station history: observed values equal regularised GHCNh, fill counts reported | `test_three_day_fixture_observed_equals_regularised_and_counts_reported` |
| Reanalysis: no OBSERVED, all SOURCE_GRIDDED, REANALYSIS_SMOOTHS_EXTREMES, station not called | `test_reanalysis_mode_no_observed_flags_and_warning` |
| POWER failure -> ERA5 solar + SOLAR_FALLBACK_ERA5, for `SourceUnavailable`, `PowerFormatError`, and a custom subclass; also in reanalysis mode; non-Unavailable errors and `CredentialsMissing` propagate | `test_power_failure_each_subtype_falls_back[3]`, `..._in_reanalysis_mode_also_falls_back`, `test_non_unavailable_solar_error_propagates`, `test_credentials_missing_from_solar_adapter_propagates` |
| Pre-2001 uses ERA5 solar, POWER not called for that year | `test_pre_2001_uses_era5_solar` |
| Long gap + no key: CredentialsMissing after station fetch only (start-of-year gap too); gap-free and 6 h gap succeed without a key; reanalysis mode without key fails before any fetch | `test_long_gap_no_key_fails_after_station_only`, `test_long_gap_at_start_of_year_no_key_fails`, `test_gap_free_no_key_succeeds`, `test_gap_of_exactly_six_hours_is_interpolated_without_key`, `test_missing_key_with_reanalysis_mode_fails_first` |
| Progress monotonic, ends 1.0 (both modes x plain/gap/POWER down/pre-2001); stops short of 1.0 on failure; `None` callback ok | `test_progress_monotonic_ends_at_one[8]`, `test_progress_not_called_after_failure_and_none_callback_ok` |
| `*_source_code` dropped before `regularise` (precondition: raw frame has them) | `test_source_code_columns_dropped_before_regularise` |
| D10a per source, hard-coded expectations at offsets -12, -9.5, -6, -3.5, -0.5, 0, 1, 5.75, 9.5, 14 | `test_d10a_years_per_source[10]`, `test_multi_year_request_fetches_each_year_once` |
| Output grid/flags complete; bad arguments | `test_result_grid_is_complete_and_flags_match_values`, `test_invalid_arguments` |
| Default run offline | autouse socket guard in my file; developer's `test_registry_fakes.py` also blocks `connect`; whole suite passed offline |

Uncovered criteria: none.

## Findings / notes

- Handoff followed without problems; the API and test names match.
- Not a T18 defect, outside its files: `timegrid.utc_years_needed(..., keyed_by="valid_time", margin_h=0.5)` only adds the years of the first and last instants, so for a single LST year at an offset strictly between 0 and +1 h (e.g. +0.5) it returns `[2022, 2024]` and skips 2023. No real time zone has such an offset, so I did not add a failing test. Suggest a follow-up that unions every year in between.
- For offsets like +0.5 `floor(first)` minus margin also over-fetches a year; harmless.

## CI (exact head)

See the card summary; filled in after the run on the final head.

---

# Round 1 (head under test: ba32814)

## Sandbox results (not CI)

Fresh `uv sync --locked` ok. File: `tests/unit/pipeline/test_history_tester_r1.py` (27 cases incl. parametrised), all pass. Scenarios are my own (precipitation and wind-direction holes over two years, 2022-2023; POWER holes of 1 and 4 hours; tz offsets -12..+13).

| Item | Cases | Result |
|---|---|---|
| 1 non-core gap + key: ERA5 fetched once per year, FILLED_REANALYSIS flags, no GAPS_UNFILLED | `test_non_core_gap_with_key_fetches_era5_once_per_year_and_flags_fill[precip, wind_dir]` | pass |
| 1 non-core gap, no key: zero ERA5 calls, POWER reached, `GAPS_UNFILLED` names the column, no fill flags | `test_non_core_gap_without_key_makes_no_era5_fetch_and_warns[...]` | pass |
| 1 core gap, no key: CredentialsMissing, POWER and ERA5 never called | `test_core_gap_without_key_raises_before_power_is_called` | pass |
| 2 reanalysis-mode IR equals Clark-Allen (not strd=300), all DERIVED; station mode DERIVED too | `test_reanalysis_mode_ir_equals_clark_allen_and_is_derived`, `test_station_mode_ir_is_derived_too` | pass |
| 3 POWER hour gaps: exact count in `GAPS_UNFILLED` (1 and 4); clean run has none; code has a human message | `test_power_hour_gaps_reported_with_exact_count[1,4]`, `test_clean_run_has_no_gaps_unfilled`, `test_gaps_unfilled_code_is_registered` | pass |
| 4 `utc_years_needed` contiguous for 5 offsets x 3 year sets x both keyings; [2021, 2022, 2023] for +0.5 | `test_utc_years_needed_is_contiguous`, `test_utc_years_needed_spans_three_years_for_valid_time_with_margin` | pass |
| 5 docstring | read by eye; it matches the new behaviour (not asserted) | ok |

Commands: `uv run ruff check .`, `uv run ruff format --check .` (clean); `uv run python scripts/check_licenses.py`; `TMPDIR=~/scratch/... uv run pytest -q` -> **2148 passed, 8 skipped, 7 deselected**.

Sandbox note (not a defect): with the default /tmp (tmpfs, 500 of 512 MB used by other jobs) the full suite had one failure, `test_ci_skeleton_tester.py::test_live_marker_collects_zero_and_exits_zero`, caused by `OSError: [Errno 28] No space left on device` inside a live test run by that test. With TMPDIR elsewhere it passes. Unrelated to T18.

Previous finding is fixed: `utc_years_needed` no longer skips years in between.
Developer's optional "Not blocking" items were not done (per developer's note); not required.

## CI (exact head)

See the card summary; filled in after the run on the final head.
