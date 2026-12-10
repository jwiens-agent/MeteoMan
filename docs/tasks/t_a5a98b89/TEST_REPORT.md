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

---

# Round 1 — whole-station switch (tester, developer head 756ca9f)

Own tests: `tests/unit/test_restrictions_tester.py` (18 tests, new; the old file tested the removed per-value path) and `frontend/src/features/location/licensing_notice.tester.test.tsx` (3 tests). Synthetic GHCNh frames and fake sources; no source-text or history-based assertions. Environment: fresh `uv sync --locked` and `npm ci`, `TMPDIR` under `~/scratch/t_b01154cf`.

## R1.1 Cases (all pass)

| # | Case | Test |
|---|------|------|
| 1 | US station unchanged: values identical for codes 343 and 220, station mode, no switch | `test_us_station_values_do_not_depend_on_codes_and_stay_in_station_mode` |
| 2 | Non-US, all open (343) or CC BY (88): station mode, no key needed, >8000 observed hours | `test_non_us_with_open_or_cc_by_codes_stays_in_station_mode_without_key` (2 params) |
| 3 | Non-US with one restricted hour: mode `reanalysis`, `licence_restricted == {dry_bulb_c: 1}`, warning `LICENCE_SWITCHED_TO_REANALYSIS`, no OBSERVED flag in any variable, values equal a direct reanalysis run | `test_non_us_with_one_restricted_hour_switches_the_whole_station` |
| 4 | Restricted value in the earlier margin year (2021) or outside the delivered period: no switch | `test_restricted_value_in_the_earlier_margin_year_does_not_switch`, `..._outside_the_delivered_period_does_not_switch`, `test_restricted_value_in_the_margin_does_not_switch_a_february_amy` |
| 5 | No key: `CredentialsMissing`, message contains "licens" | `test_no_key_raises_credentials_missing_with_a_licensing_reason` |
| 6 | Missing code column: restricted at non-US (switch, or CredentialsMissing without key), ignored at US | `test_missing_code_column_is_restricted_at_non_us_and_ignored_at_us` |
| 7 | Counts once per hour, not per report (4 reports in 3 hours give 3); period mask respected | `test_check_period_counts_distinct_hours_not_reports`, `test_check_period_ignores_hours_outside_the_period_mask` |
| 8 | February AMY, all restricted: exactly `{dry_bulb_c: 672}` (not more), report mode `reanalysis` | `test_february_amy_restricted_everywhere_counts_672` |
| 9 | Provenance of a switched run: warning present, no `ghcnh` source, no "replaced from ERA5" in the Markdown, text names licensing and reanalysis | `test_provenance_of_a_switched_run_is_reanalysis_only` |
| 10 | CC BY notices in station mode: "CC BY 4.0", the creativecommons URI, "were modified" and every provider name in both the attribution and the Markdown | `test_cc_by_notice_in_station_mode_has_licence_uri_and_modification` |
| 11 | Every open/CC BY code from the rules file is usable at a non-US station | `test_every_cc_by_code_and_open_code_is_usable_at_a_non_us_station` |
| 12 | 357 at a US station: station mode, `excluded_357 == [(dry_bulb_c, 5)]`, warning `LICENCE_SOURCE_357_DROPPED`, no switch; a US station with only 357 stays in station mode; `check_period` reports 357 as excluded, not restricted | three tests |
| 13 | Notice before the run names each CC BY provider with code, states the whole-run switch, no "replaced by ERA5"; no invented providers; no notice for a US station | vitest `licensing_notice.tester.test.tsx` (3) |

The developer's existing `licensing.tester.test.tsx` (7 tests, extended in round 1) covers the download-step UI reason and hours list; it passes.

## R1.2 Commands and results

- `uv run ruff check .` clean; `uv run ruff format --check .` clean; `uv run python scripts/check_licenses.py` OK (48 packages).
- `uv run pytest -q tests/unit/test_restrictions_tester.py`: 18 passed.
- Full suite: `uv run pytest -q -n 3 --dist loadfile`: **2772 passed, 11 skipped** (developer's 2754 plus my 18).
- `npm test`: 19 files, 186 tests passed (183 plus my 3). `npm run lint`, `typecheck`, `check:types` (types up to date) and `build` pass.
- Playwright probe (not committed; `~/scratch/t_b01154cf/probe.mjs`) on the built app with `METEOMAN_FAKE_SOURCES=1`: Adelaide airport shows the notice with the switch sentence and all 7 CC BY providers with codes; Chicago shows no notice. `/api/config` returns the 7 providers.

## R1.3 Acceptance criteria

All round 1 points are covered: M1 (developer's TMY 2018–2022 test, passing), M2 (cases 7, 8), M3/m4 (case 9 and the UI vitest), m1 (case 13), m2 (case 6), m3/m5 (exact counts in cases 3, 7, 8, 12; §5 repaired by the developer), D3 (case 10). Uncovered: none.

## R1.4 Notes on the handoff (not failures)

- `uv run pytest -n auto --dist loadfile` crashed in my sandbox twice ("node down: Not properly terminated", 3 failed, workers killed with 10 workers); with `-n 3` everything passes. This looks like a sandbox worker memory limit, not a code defect. CI is the reference.
- At a non-US station a source-357 value counts as restricted and so switches the run (357 is not open or CC BY). This follows the rules file and the owner decision; 357 is only a gap at US stations.
- Restricted values in the January part of the history while the AMY is for February: the developer notes they leave a gap that ERA5 fills (needs a key) but do not switch the mode. Not tested by me beyond the developer's own test.

## R1.5 CI

Round 0 head da7eab8: CI `ci` run 48570667874 passed. The exact-head CI of the final round 1 head is checked after the push and quoted in the card result (a report cannot contain the CI result of the commit that holds it).
