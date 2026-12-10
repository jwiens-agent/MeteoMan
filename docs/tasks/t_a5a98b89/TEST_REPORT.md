# T32 — Test report

Tester run on developer head `8561eab`. Tests added: `tests/unit/test_restrictions_tester.py` (23 cases) and `frontend/src/features/job/licensing.tester.test.tsx` (7 cases). No application code was changed.

## 1. Sandbox results (not CI)

Setup: fresh `uv sync --locked`, `npm ci`, `TMPDIR=~/scratch/t_a5a98b89/tmp`.

| Check | Result |
|---|---|
| `ruff check .`, `ruff format --check .`, `scripts/check_licenses.py` | clean |
| pytest, whole suite (run in 4 chunks because of the 10-minute tool limit) | 795 + 1188 + 692 + 84 = **2759 passed**, 11 skipped, 0 failed (2736 developer + 23 mine) |
| `npm run lint`, `typecheck`, `check:types`, `build` | clean |
| `npm test` (vitest) | **182 passed**, 18 files (175 developer + 7 mine) |
| Playwright probe of the built app (not committed; `~/scratch`) | see case P1–P3 |

Environment note: `/tmp` (512 MB tmpfs) was full of stale pytest folders. Without `TMPDIR` set, vitest failed 31 tests with ENOSPC, and one `pytest -x` run hit 3 spurious file errors. Both passed once `TMPDIR` was under `~/scratch`. This is a sandbox matter, not a code defect.

## 2. Cases

### Python — `tests/unit/test_restrictions_tester.py` (command: `uv run pytest -q tests/unit/test_restrictions_tester.py`, 23 passed)

| # | Case | Result |
|---|---|---|
| 1 | `test_us_station_frame_is_unchanged_whatever_the_codes` — US id, codes 220/343/88/blank/999/249: frame identical, nothing replaced | pass |
| 2 | `test_non_us_exactly_the_restricted_values_go` — 10 mixed codes; exactly the 5 restricted ones become NaN, kept values bit-identical, other variable untouched, counts = 5 | pass |
| 3 | `test_357_is_excluded_everywhere_and_counted_as_excluded[US, non-US]` | pass |
| 4 | `test_every_cc_by_code_is_kept_at_a_non_us_station[88,158,253,272,297,331,332]` | pass (7) |
| 5 | `test_input_frame_is_not_mutated` | pass |
| 6 | `test_editing_toml_changes_the_pipeline_without_code` — edited copy of the TOML (220 moved to open access) swapped in through `DEFAULT_PATH`; end-to-end `build_history` goes from >1000 replaced values to none and more observed hours | pass |
| 7 | `test_toml_option_a_keeps_non_us_values_but_still_drops_357` | pass |
| 8 | `test_toml_can_make_a_us_prefix_non_us` | pass |
| 9 | `test_non_us_pipeline_counts_match_the_values_that_were_replaced` — only dry bulb listed; wind observed count unchanged; warning `LICENCE_VALUES_REPLACED` present only for the mixed run | pass |
| 10 | `test_us_pipeline_output_is_identical_for_any_non_357_code` | pass |
| 11 | `test_us_357_pipeline_counts_excluded_and_reports_it` | pass |
| 12 | `test_missing_key_follows_existing_rules` — all restricted and no key: `CredentialsMissing` (the T18 rule); all CC BY and no key: runs | pass |
| 13 | `test_every_cc_by_provider_is_named_in_epw_report_and_markdown` — full `run_amy` on a non-US station: all 7 provider names in the EPW, the report attribution and the markdown; counts in `report.licensing` > 0, `LICENCE_VALUES_REPLACED` in warnings | pass |
| 14 | `test_report_json_licensing_is_consistent_with_a_357_us_run` | pass |
| 15 | `test_us_unrestricted_run_has_no_licensing_section_or_warning` | pass |
| 16 | `test_api_stations_carry_the_licence_hint` — US `observed`; non-US `may_use_reanalysis`, also via `/nearby` | pass |

### Vitest — `licensing.tester.test.tsx` (`npx vitest run src/features/job/licensing.tester.test.tsx`, 7 passed)

| # | Case | Result |
|---|---|---|
| 17 | `parseReport` keeps counts and 7 providers; null without a block; tolerates junk | pass (2) |
| 18 | Download step for a non-US run: heading, "outside the US", per-variable counts, all 7 providers by name and code | pass |
| 19 | Download step for a US run with source 357: exclusion shown, no "outside the US", no provider list | pass |
| 20 | No licensing block: no licensing heading | pass |
| 21 | Location step: non-US station shows the notice; US station shows none | pass (2) |

### Playwright probe and live server (not committed; `~/scratch/t_a5a98b89/probe*.mjs`, built app, `METEOMAN_FAKE_SOURCES=1`)

| # | Case | Result |
|---|---|---|
| P1 | Pick fake station ADELAIDE in the real UI: "Data licensing notice" shown with the ERA5 text | pass |
| P2 | Pick CHICAGO: no notice | pass |
| P3 | `POST /api/jobs` for `ASN00023034` and `USW00094846`: both succeed. Non-US `report.json.licensing` has `non_us_rule: true` and all 7 providers (332 is SMHI). US has `licensing: null`. The fake source gives no restricted codes, so `replaced` is empty here; the counts are covered by case 13. | pass |

## 3. Acceptance criteria coverage

| Criterion | Covered by |
|---|---|
| US station unchanged | 1, 10, 15, P3 |
| Non-US mixed: only restricted values replaced, counts match | 2, 9, 13 |
| 357 excluded on a US station (and elsewhere) | 3, 11, 14, 19 |
| Every CC BY provider in COMMENTS, report and UI | 4, 13 (EPW, report, markdown); 18 and P3 (UI report panel) |
| Editing `restrictions.toml` changes behaviour with no code change | 6, 7, 8 |
| No new failure mode without a key | 12 |
| API hint and UI notice | 16, 21, P1, P2 |

Uncovered: none.

## 4. Observations on the handoff and design (not failures)

- The pre-run notice in the location step (`LICENCE_NOTICE`) does not name the CC BY providers. The providers are named in the UI only after the run, in the report panel. The API does not send the list before a run. The card text says "the UI notice names each CC BY provider". I read the report panel as the UI notice and passed it. If the owner wants the names at station-selection time too, that is a small follow-up.
- The handoff says "17 files / 175 tests" for vitest; the count is correct for the developer's head (mine adds one file and 7 tests).
- The TOML is read from the repository path (`DEFAULT_PATH`). The developer did not check that `restrictions.toml` ships in the wheel (`pyproject.toml` is off limits); this was not tested here.
- `/tmp` was full in the sandbox (see section 1).

## 5. Exact-head CI

Round 0 head da7eab8: CI `ci` run 48570667874 passed. Round 1 changes the design; its exact-head CI is recorded in the Round 1 section.
