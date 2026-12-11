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
