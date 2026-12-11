# Cleanup 8 — Test report (tester)

Card t_ccb46fd1, PR #47, branch `chore/cleanup-8`. Developer head under test: d568d4a.
Tester tests: `tests/unit/test_cleanup8_tester.py` (11) and `frontend/src/features/job/cleanup8.tester.test.ts` (3).

## 1. Sandbox results (fresh `uv sync --locked`, `npm ci`)

| # | Case | Result |
|---|------|--------|
| 1 | All-open (code 88) non-US station (ADELAIDE) in station mode → `mode == "reanalysis"`, licensing reason in warnings, station adapter never fetched | PASS |
| 2 | Same, no ERA5 key → `CredentialsMissing`, text has the licensing reason ("outside the US") | PASS |
| 3 | US station (CHICAGO), no key → stays in station mode, no licence switch, station fetched | PASS |
| 4 | Flip the TOML flag (temp copy of the file with `non_us_station_mode = true`) → T32 back: non-US all-open runs in station mode without a key; hint `may_use_reanalysis` | PASS |
| 4b | Flip the real `restrictions.toml` in place (reverted afterwards, nothing committed) → my v1 tests (1, 2, hints) fail as expected, so one TOML edit changes behaviour. (The copy-based flip test also fails in that state because its helper requires the `false` line; not a defect.) | PASS (observed) |
| 5 | Hints: `USW00094846` observed; `ASN…` and `RQ…` reanalysis_only | PASS |
| 6 | API: DDY (station) 2022–2023 → 422; 2021–2023 → 202; `limits.tmy_min_years == 3` (the UI limit) | PASS |
| 7 | API: DDY reanalysis 2020–2021 → 422 | PASS |
| 8 | Direct `run_ddy`, 1 year → `RequestError` "at least 3" | PASS |
| 9 | DDY 5 years → "5 usable" warning; 10 years → no usable-year warning | PASS |
| 10 | DDY from upload (`tmyx_small.epw`) still produces a `.ddy` | PASS |
| 11 | `/api/config` demo: station and solar labelled "synthetic", ERA5 not; real mode: no "synthetic" | PASS |
| 12 | UI (`validate()` in request.ts): DDY 2 years blocked with "A DDY needs at least 3 years of data"; 3 years allowed with warning; 5 years warns; 10 does not | PASS |
| 13 | PR #46 M1 mutant: `if not (core_gap and core_removed):` → `if not core_removed:` in `pipeline/history.py`; `tests/unit/test_cleanup7_round1.py` → `test_removed_values_without_a_core_gap_give_the_plain_message` FAILS (1 failed, 6 passed). File reverted. | PASS |
| 14 | `npm run e2e` | 9 passed |

Also confirmed by reading the diff: `DATA_LICENSING.md` has the requested one-line v1 note; OWNER_GUIDE lists C and D under "Owner decisions"; no edits to README, Dockerfile, `.github/`, pyproject, uv.lock or package*.json.

Commands (TMPDIR under ~/scratch/t_ccb46fd1):
```
uv run ruff check src tests; uv run ruff format --check src tests   # clean (216 files formatted)
uv run python scripts/check_licenses.py                              # OK
uv run pytest -n 3 --dist loadfile -v                                # 2837 passed, 11 skipped
cd frontend && npm run typecheck && npm run lint && npm run check:types && npm run check:licenses
npm test --silent                                                    # 22 files, 196 tests passed
npm run e2e                                                          # 9 passed
```
Full suite = developer's 2826 + my 11 = 2837 passed, 11 skipped.

Sandbox notes (not code defects):
- Two earlier `pytest -n 3/4` runs had xdist workers die ("node down: Not properly terminated") while `/tmp` was 100% full of old pytest dirs and other jobs were running. After freeing `/tmp` (I moved stale `/tmp/old` to my scratch folder) and running the suite alone, it passed fully. I read this as sandbox resource pressure.

## 2. Acceptance criteria coverage
All covered: A (switch, reason, no-key error, US unchanged, TOML flip, hints, no CC BY providers via developer tests), B (422, 5-year warning, upload, UI block), DN1, M1 mutant, m1 singular test (developer's `test_reason_uses_the_singular_for_one_removed_value`, run in the suite). Uncovered: none. The "report lists no CC BY providers" and UI notice text are covered by the developer's tests and not re-tested by me.

## 3. Handoff clarity
Followable as written. Minor: TEST_HANDOFF says run with `-n 4`; fine. Nothing wrong found.

## 4. Exact-head CI
Recorded in the kanban completion summary (so this file does not need a second commit after the push): the `ci` job conclusion on the final head sha.

# Round 1 (fix round, developer head f35e9d8)

Fresh `uv sync --locked` and `npm ci`; TMPDIR under ~/scratch/t_fc7becc2.

| # | Case | Result |
|---|------|--------|
| R1 | Item 1, backend: default (all-open non-US) AMY run: report switched, `restricted == []`; `## Data licensing` slice has the v1 reason, no "does not allow use here", no hours table (`test_default_non_us_run_has_v1_reason_and_no_restricted_hours`) | PASS |
| R2 | Item 1, TOML flag flipped locally (temp copy) with every dry-bulb report code 220: restricted run shows T32 text, hours table, no v1 reason (`test_flipped_toml_restricted_run_keeps_t32_text_and_list`) | PASS |
| R3 | Item 1, UI: switched + `restricted: []` shows the v1 reason, no T32 text, no "Licence restricted hours" list (`licensing.round1.tester.test.tsx`) | PASS |
| R4 | Item 1, UI: switched + non-empty restricted shows the T32 text and the list with hours | PASS |
| R5 | Item 2: mutant `if lic.switched_to_reanalysis and not lic.restricted:` → `if False:` in `report/markdown.py`: developer's `test_switched_report_names_no_cc_by_provider_and_says_why` FAILS and my R1 FAILS (2 failed, 27 passed). Reverted with `git checkout`. | PASS |
| R6 | Item 3: for blocked station ASN00023034 `station_mode_blocked()` is True, but `check_period(...)` returns `non_us=True, station_mode_blocked=False` (`test_check_period_does_not_set_station_mode_blocked_for_a_blocked_station`) | PASS |
| R7 | Item 4: DDY 2015-2023 (9 years) gives exactly one `FEW_YEARS_DDY` and "9 usable" in the markdown; 10 years gives none | PASS |
| R8 | Item 5, by reading: `ddy.py` `_min_years_error` now says a year is unusable when one of its months is excluded; `DDY_MIN_YEARS = TMY_MIN_YEARS`; OWNER_GUIDE and the `LicensingSection.restricted` comment match the code | PASS |

Tests added: `tests/unit/test_cleanup8_round1_tester.py` (5), `frontend/src/features/job/licensing.round1.tester.test.tsx` (2). No history or source-text assertions.

Commands:
```
uv run ruff check src tests; uv run ruff format --check src tests   # clean
uv run python scripts/check_licenses.py                              # OK
uv run pytest -n 3 --dist loadfile -q                                # 2843 passed, 11 skipped (2838 + my 5)
cd frontend && npm run typecheck && npm run lint && npm run check:types && npm run check:licenses   # clean
npm test --silent                                                    # see kanban summary for count
npm run e2e                                                          # 9 passed
```
Acceptance coverage: items 1-4 each covered by at least one test; item 5 by reading. Uncovered: none.
Handoff: followable as written; the Round 1 section's step 22 mutant works as described. Exact-head CI result is in the kanban completion summary.
