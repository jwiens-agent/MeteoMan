# T18 test handoff: history pipeline, source registry and fakes

Branch `feat/t18-history` (worktree branch `wt/t_5a0cdc0d`). Everything runs offline.

## Setup

    cd <worktree>
    uv sync --locked

## Full suite

    uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q

Expected: ruff clean, licence check OK, `2038 passed, 8 skipped, 7 deselected` (developer run).
T18 adds 32 tests: `uv run pytest tests/unit/pipeline -q` -> `32 passed` (about 15 s).

## API under test

    build_history(site, years: range, mode: "station"|"reanalysis", registry, options=None, progress=None) -> History
    History(site, data: HourlyData, stats: HistoryStats)

Build a registry with `SourceRegistry.fakes(station=..., reanalysis=..., solar=...)`, or use
`tests/support/synth.py: make_registry(gaps=, has_key=, solar_error=, solar_fail_years=)`.
Each fake has `.calls`, a list of `(site name, utc year)`, so you can assert which source was hit.
Sites: `CHICAGO` (tz -6), `ADELAIDE` (9.5), `GREENWICH` (0), `AUCKLAND` (12) in `support.synth`.

## Acceptance cases (PLAN T18)

| # | Case | Input | Expected | Test |
|---|------|-------|----------|------|
| 1 | 3-day fixture history | `FakeStationAdapter.from_psv()` (committed GHCNh PSV, 2023-01-01..03), Chicago, `range(2023, 2024)`, fakes for the rest | OBSERVED dry-bulb values equal `regularise()` of the same reports on the same grid; `stats.fill_counts` holds FILLED_REANALYSIS counts (> 8000); `MONTH_EXCLUDED` warning | `test_fixture_station_three_days_end_to_end` |
| 2 | Reanalysis mode | mode `"reanalysis"` | station adapter never called; zero OBSERVED flags; dry bulb all SOURCE_GRIDDED; warning `REANALYSIS_SMOOTHS_EXTREMES`; no FILLED_REANALYSIS | `test_reanalysis_mode_is_all_gridded` |
| 3 | POWER fails | fake POWER raising `SourceUnavailable` or `PowerFormatError` | warning `SOLAR_FALLBACK_ERA5`; `stats.solar_by_year` all `fake-era5`; GHI present | `test_power_failure_falls_back_to_era5_solar` |
| 4 | Pre-2001 | `range(2000, 2001)` | UTC year 2000 solar from ERA5 (warning), 2001 tail from POWER; POWER called for 2001 only | `test_pre_2001_year_uses_era5_solar_without_power` |
| 5 | Long gap, no key | `make_registry(has_key=False, gaps=[("2022-03-01","2022-03-03")])` | `CredentialsMissing`; `station.calls` non-empty, `solar.calls == []`, `reanalysis.calls == []` | `test_long_gap_without_key_fails_right_after_station_fetch` |
| 6 | Gap-free, no key | `make_registry(has_key=False)` | succeeds, `reanalysis.calls == []`, no FILLED_REANALYSIS | `test_gap_free_station_history_needs_no_key_and_no_era5` |
| 7 | Progress | callback list | fractions non-decreasing, first 0.0, last `("derive", 1.0)`, stages fetch/regularise/qc/fill/derive all seen (both modes) | `test_progress_is_monotonic_*` |
| 8 | Source-code columns | spy on `regularise` | no `*_source_code` column reaches it; `obs_time_utc`, `report_type` do | `test_reports_lose_source_code_columns_before_regularise` |
| 9 | D10a years | Chicago, Adelaide, Greenwich, Auckland | station years == `utc_years_needed(valid_time, margin_h=0.5)`; POWER years == `utc_years_needed(interval_start)` | `test_utc_years_follow_d10a_per_source` |

## Extra cases and failure paths to try yourself

- Short gap (4 h) with no key: interpolated, no ERA5 call (`test_short_gap_is_interpolated_and_needs_no_key`).
- POWER down and no key: `CredentialsMissing` (the ERA5 fallback needs the key).
- Pre-2001 and no key: `CredentialsMissing` right after the station fetch, no POWER call.
- Reanalysis mode and no key: fails before any fetch.
- POWER fails in one UTC year only: that year uses ERA5, `sources[ghi] == "fake-power+fake-era5"`.
- Adapter `available_years` not covering a needed year: the year is not fetched (no call).
- Bad arguments: mode `"tmy"`, empty `years`, `max_fill_share=2.0` raise `ValueError`.
- Registry: `from_settings` with `METEOMAN_FAKE_SOURCES=1` gives fakes; without it the real adapters
  (built without network); real registry without CDS key raises `CredentialsMissing` from
  `require_reanalysis()` without a network call. `test_registry_fakes.py` blocks `socket.connect`.
- Confirm the default test run makes no network calls: run `uv run pytest -q -p no:cacheprovider`
  with the network down.

## Design notes the tester may probe

- ERA5 is needed when a core variable (dry bulb, dew point, wind speed, pressure) has a NaN run
  longer than `short_gap_hours` (6) or touching either end of the grid, or when a solar UTC year is
  outside POWER's `available_years`. A pressure column that is entirely absent does not count
  (`derive` models it from elevation).
- Progress stage names can repeat (`fetch` is reported for every source called).

## Round 1

Setup: `uv sync --locked`. Run `uv run pytest tests/unit/pipeline/test_history_r1.py -q` (6 tests), then the full suite (`uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest`; expect 2121 passed, 8 skipped, 7 deselected).

| # | Check | Expected |
|---|-------|----------|
| 1a | 48 h wind-direction-only station gap, ERA5 key present | one fetch per UTC year, gap hours flagged `FILLED_REANALYSIS`, no `GAPS_UNFILLED` |
| 1b | same gap, no key | run succeeds, no ERA5 fetch, `GAPS_UNFILLED` naming `wind_dir`, hours stay `MISSING` |
| 1c | core (all variables) long gap, no key | `CredentialsMissing`, POWER and ERA5 never called |
| 2 | reanalysis mode, fake `strd` = 300 | IR is not 300, flagged `DERIVED`, equals `horizontal_ir(db, dp, opaque)` |
| 3 | POWER year with 3 NaN GHI hours | `GAPS_UNFILLED` message names GHI and "3 hour(s)" |
| 4 | `utc_years_needed([2022], 0.5, keyed_by="valid_time", margin_h=0.5)` | `[2021, 2022, 2023]` |
| 5 | docstring of `pipeline/history.py` | says QC-created long gaps raise `CredentialsMissing` only after POWER was fetched |

Edge: a pressure column absent altogether never wants ERA5; sky cover warning says hours were set to the default.
