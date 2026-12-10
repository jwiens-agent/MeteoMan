# T32 — Test handoff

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
