# T32 — Test handoff

> Cleanup 8 (2026-12-11): v1 sets `non_us_station_mode = false` in `restrictions.toml`, so non-US stations no longer reach the per-value rules below. The T32 tests run with the `t32_rules` fixture (`tests/conftest.py`), which flips only that line. Everything below describes the T32 behaviour that this flag restores.

## Setup
```
cd <worktree>
export TMPDIR=$HOME/scratch/t_a5a98b89/tmp; mkdir -p $TMPDIR
uv sync --locked
(cd frontend && npm ci)
```
`/tmp` is only 512 MB, so keep TMPDIR under ~/scratch and pass `--basetemp=$TMPDIR/bt`.

## Full suite
```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py
uv run pytest -n 8 --dist loadfile -q --basetemp=$TMPDIR/bt
cd frontend && npm run lint && npm run typecheck && npm run check:types && npm test && npm run build
```
Expected: ruff clean, 0 pytest failures (the count is the old suite plus the new `tests/unit/stations/test_restrictions.py` file), vitest 17 files / 175 tests.

## Cases (all in `tests/unit/stations/test_restrictions.py` unless noted)
| # | Test | Input | Expected | Criterion |
|---|------|-------|----------|-----------|
| 1 | `test_us_station_is_unchanged`, `test_history_us_station_unchanged` | US id, codes 220, 999 and blank | frame is identical; `licence_replaced == {}` | US unchanged |
| 2 | `test_non_us_mixed_codes_only_restricted_values_replaced` | non-US id; codes open, CC BY, 220, 249, 999, blank | only those 4 values become NaN; `restricted == 4`; wind is untouched | only restricted values replaced |
| 3 | `test_history_non_us_replaces_exactly_the_restricted_values` | Adelaide fake, a restricted code on every fifth report | `LICENCE_VALUES_REPLACED` warning; observed count drops; other variables keep their counts | the counts are right |
| 4 | `test_source_357_excluded_on_a_us_station`, `test_history_357_on_us_station_is_replaced`, `test_report_357_on_us_station` | US id with code 357 | the value is dropped and counted as `excluded` | 357 excluded everywhere |
| 5 | `test_report_and_epw_comments_for_non_us_station` | non-US AMY run | `report.licensing` is filled; all 7 CC BY provider names appear in the report attribution, the markdown and the EPW | attribution |
| 6 | `test_toml_edit_changes_behaviour_without_code`, `test_option_a_allows_everything_except_357` | a modified TOML | behaviour changes with no code edit | rules in TOML |
| 7 | `test_history_non_us_without_key_follows_the_t18_rules` | all values restricted and no ERA5 key | `CredentialsMissing`; with only CC BY values, no key is needed | no new failure mode |
| 8 | `test_api_station_licence_hint` | `/api/stations*` | US gives `observed`; non-US gives `may_use_reanalysis` | API hint |
| 9 | vitest: `LocationStep.test.tsx` (T32 block), `JobFlow.test.tsx`, `report.test.ts` | a station with `licence_hint` or a report with `licensing` | the notice and report section render; no notice for a US station | UI |

## Edge cases to try by hand
- A value with no code at a non-US station: replaced (unknown is restricted).
- A NaN value whose code is restricted: not counted.
- `non_us_filter = false` in the TOML (option a): no non-US filtering, 357 still dropped.
- A malformed TOML (for example a `cc_by` code with no provider): raises `ValueError` at load.
- Report schema snapshots: `schemas/report.schema.json` and `schemas/openapi.json` are regenerated. `npm run check:types` must pass.


# Round 1 — whole-station switch (owner decision 2026-12-10)
The Cases table above describes round 0 (per-value filtering) and is superseded. Setup and the full-suite commands are unchanged; the expected vitest count is 18 files / 183 tests, and `tests/unit/stations/test_restrictions.py` has 36 tests.
`tests/unit/test_restrictions_tester.py` was removed (it tested the per-value behaviour); write new tester cases in that path.

| # | What | Input | Expected |
|---|------|-------|----------|
| 1 | US station unchanged (`test_history_us_station_is_unchanged`) | Chicago, codes 220/88/999 | station mode, no licence warning, values identical to an all-open run |
| 2 | Non-US, all open/CC BY (`test_history_non_us_open_or_cc_by_stays_in_station_mode`) | Adelaide, code 88, no ERA5 key | station mode, no key needed, all values observed |
| 3 | One restricted hour (`test_history_one_restricted_hour_switches_the_whole_station`) | one dry-bulb report with code 220 | mode `reanalysis`, `licence_restricted == {dry_bulb_c: 1}`, warning `LICENCE_SWITCHED_TO_REANALYSIS`, values equal a direct reanalysis run |
| 4 | Provenance (`test_history_switched_run_provenance_is_all_reanalysis`) | as 3 | no OBSERVED / FILLED_REANALYSIS / INTERPOLATED flags; no station source |
| 5 | Margin year only (`..._margin_year_does_not_switch`) | restricted code before the grid start, no key | station mode, no error |
| 6 | No key (`test_history_switch_without_key_raises_...`) | all 220, no key | `CredentialsMissing`; text contains "data licensing" and "switched to reanalysis" |
| 7 | Missing code column (`test_a_variable_without_a_code_column_is_restricted`) | no `dry_bulb_c_source_code` | restricted at non-US; ignored at US |
| 8 | February counts (`test_february_amy_counts_...`) | AMY 2022-02-01..28, all 220 | `restricted == [dry_bulb_c: 672]`, report mode `reanalysis` |
| 9 | CC BY notices (`test_station_mode_report_names_every_cc_by_provider_...`) | code 88 everywhere | every provider has name, "CC BY 4.0", the URI and "were modified" in attribution, Markdown and EPW |
| 10 | 357 at a US station (`test_history_357_...`, `test_report_357_on_a_us_station`) | 5 / 10 hours of 357 | station mode; `excluded` 5 / 10; warning `LICENCE_SOURCE_357_DROPPED`; no switch |
| 11 | M1 (`test_tmy_2018_2022_all_restricted_runs_in_reanalysis_mode`) | TMY 2018–2022, all 220 | reanalysis TMY with the warning; without key `CredentialsMissing` |
| 12 | Notice names providers | `/api/config` and the LocationStep notice | the 7 providers; vitest `LocationStep.test.tsx` |
| 13 | Report UI | `JobFlow.test.tsx`, `licensing.tester.test.tsx` | "switched to reanalysis mode", hours list, no "replaced from ERA5" text |

Edge cases: a restricted value only in January with a February AMY (`test_january_restriction_...`); two reports in one hour count once; a NaN value with a restricted code is not counted.
