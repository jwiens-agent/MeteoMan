# Cleanup 7: test handoff (card t_86779d0c)

Branch `chore/cleanup-7` (worktree branch `wt/t_86779d0c`). Push with `git push origin HEAD:chore/cleanup-7`.

## Setup
```bash
export TMPDIR=~/scratch/<your-card>; mkdir -p $TMPDIR
uv sync --locked
(cd frontend && npm ci && npm run build)
```

## Items: implemented (PR / id)
| # | Item | Where |
|---|---|---|
| 1 | PR43 M1: e2e temp dir removed after a passing run, kept after a failing one; never deleted if `E2E_DATA_DIR` is set by the caller | `frontend/e2e/cleanup-reporter.ts`, `playwright.config.ts` |
| 2 | PR43 m1: README "source names start with `fake-`" replaced, and the mislabelling itself fixed (see 5) | README, `products/common.py` |
| 3 | PR43 m2: "random port (set `E2E_PORT` to pin one)" | README |
| 4 | PR43 m3: "4 passed" and "script missing" text corrected | `docs/tasks/t_08af0a60/OWNER_GUIDE.md` |
| 5 | PR43 m4: DDY and upload e2e assert `SizingPeriod:DesignDay` | `e2e/flow.spec.ts` |
| 6 | PR43 nits: e2e files in `tsconfig.node.json`; `E2E_UV` documented; "sandbox" wording removed | tsconfig, README |
| 7 | PR43 design note 1: demo banner (`DemoBanner`), marker "SYNTHETIC DEMO DATA, not real weather" in EPW COMMENTS 1, DDY first comment line, `report.json` (warning `SYNTHETIC_DEMO_DATA`, source entries) and `report.md` (top line); no NOAA/NASA/Copernicus in demo files | `components/DemoBanner.tsx`, `products/*`, `ddy/writer.py`, `report/markdown.py`, `report/codes.py` |
| 8 | PR44 architect m1: stale-poll guard now compares to a ref (`currentJob`); test #6 replaced by a deferred-promise test that fails on the old code | `JobFlow.tsx`, `JobFlow.followups.test.tsx` |
| 9 | PR45 m1: AMY partial year, station mode, no key: `CredentialsMissing` carries a licensing reason | `pipeline/history.py` |
| 10 | PR45 m2: 357 text says precipitation is set to 0 | `report/codes.py`, T32 OWNER_GUIDE |
| 11 | PR45 m3: wording and message agree ("added after the standard message"; the message is the standard text followed by `Reason: ...`) | T32 OWNER_GUIDE, `history.py` |

## Skipped (reason)
- PR43 nits: two loose tester assertions and the TEST_REPORT title naming df780d6: tester-owned files/reports.
- PR44 n1 (late upload after unmount), n2, n3, n4 (`aria-label` on `<p>`), n5 (CI run quotes), n6, n7, DN1, DN2: not in this card's list; no behaviour change wanted. Tell the architect if wanted.
- Excluded by the card: DDY < 3-year UI rule, `/api/config` newest-date clamp, station-mode POWER lag, `check_period` strictness, T29 D1/D2.
- Uploaded-EPW DDY (`run_ddy_upload`) is not marked: the data are the user's own file, not generated.

## Test cases
1. **Full suite.** `uv run pytest -p no:cacheprovider -rw -n auto --dist loadfile -q` → `2783 passed, 11 skipped` on the author's run (before the last small edits; expect no failures). Warnings: none in a full run. A single-file run of `test_restrictions.py` shows 1 third-party `StarletteDeprecationWarning` (httpx in `starlette.testclient`); not our code.
2. **Frontend.** `cd frontend && npm run check:types && npm run lint && npm run typecheck && npm test && npm run build && npm run check:licenses` → 190 tests pass (20 files).
3. **Python checks.** `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py` → clean.
4. **Demo marking (unit).** `uv run pytest tests/unit/products/test_demo_marking.py -q` → 9 passed. Covers: AMY/TMY/DDY with `fake_sources=True` carry the marker in every text file and name no real provider; EPW line `COMMENTS 1,SYNTHETIC DEMO DATA; not real weather...` (the EPW writer turns the comma into `;`); DDY first line `! SYNTHETIC DEMO DATA, not real weather`; `report.md` top; with `fake_sources=False` no "synthetic" text anywhere.
5. **Banner.** `npx vitest run src/components/DemoBanner.test.tsx` → 4 passed. Real sources: no banner; config error: no banner and no alert.
6. **Poll guard.** `npx vitest run src/features/job/JobFlow.followups.test.tsx` → 9 passed. In a local checkout revert only `JobFlow.tsx` (`git checkout 8eea290 -- frontend/src/features/job/JobFlow.tsx`): `#6` must fail ("Waiting for the first status…" not found). Restore with `git checkout HEAD -- ...`.
7. **AMY no key.** `uv run pytest tests/unit/stations/test_restrictions.py -k licensing_reason -q` → 1 passed. The message is the standard CDS text, then `Reason: N observation values ... removed for data licensing ...`; with a key the run stays in station mode; with no removal there is no licensing text.
8. **e2e.** `cd frontend && npm run e2e` → `9 passed` (4 flow + 5 tester). The flow tests check the banner, marker in EPW/report.json/DDY and `SizingPeriod:DesignDay`. Afterwards `ls $TMPDIR | grep meteoman-e2e` shows no new directory. Force a failure: `E2E_PORT=1 npx playwright test e2e/flow.tester.spec.ts` (port 1 is unsafe, goto fails) → the run prints `e2e data kept for inspection: <dir>` and the directory exists. With `E2E_DATA_DIR=<dir> npm run e2e` the directory is never deleted.
9. **Edge.** The e2e config throws on a missing `frontend/dist` before it creates any directory.

Chromium may crash in a memory-limited sandbox; that is environmental. Report sandbox results and the exact-head `ci` result separately.

## Round 1 (architect CHANGES on 4d1579f)
Setup as above (`uv sync --locked`, `cd frontend && npm ci`).

| # | Change | Where |
|---|---|---|
| 1 | M1: no-key message has the CDS sentence once: `CredentialsMissing("Reason: ...") from exc` | `pipeline/history.py` |
| 2 | m1: licensing reason only with a core gap AND at least one removed value in a `CORE_VARIABLES` column (`reports[c].notna() & cleaned[c].isna()`); singular for 1 | `pipeline/history.py` |
| 3 | m2: `licensing_section(history, synthetic=True)` returns `None`; `build_report` passes `synthetic` | `products/common.py` |
| 4 | m4: stale counts (`7 passed`, `4 passed`) now 9 | T32 and Cleanup 7 docs |
| 5 | m3: e2e cleanup deviation documented | `frontend/playwright.config.ts`, OWNER_GUIDE |

Test cases (new file `tests/unit/test_cleanup7_round1.py`, 6 tests):
1. `uv run pytest tests/unit/test_cleanup7_round1.py -q` → `6 passed`.
2. No-key AMY with removed core values: `str(exc).count("ERA5 needs Copernicus CDS credentials") == 1`, then exactly one `Reason: data licensing removed N values of core variables ...`.
3. (Corrected in Cleanup 8, M1.) A US station (CHICAGO) with one code-357 dry-bulb value, a solar fake whose `available_years` excludes the year (`FakeSolarAdapter(years=range(2030, 2031))`) and no core gap: `CredentialsMissing` from the D11 check with the plain message (no "Reason", no "licensing"), at least one value really removed, and `solar.calls == []`. Mutant check: changing `if not (core_gap and core_removed):` to `if not core_removed:` in `pipeline/history.py` must make this test fail. Cleanup 8 adds a 7th test for the singular wording ("removed 1 value of core variables"): `uv run pytest tests/unit/test_cleanup7_round1.py -q` → `7 passed`.
4. Demo (`fake_sources=True`) AMY, station mode, Madrid (`SP000003195`) and Adelaide (`ASN00023034`): `report.json` `licensing` is null and neither report file contains "CC BY", "GHCNh" or any `cc_by_providers` name.
5. Real mode (`fake_sources=False`), Madrid, station mode: licensing section lists the providers, report.md has "CC BY" (unchanged).
6. Docs: `grep -rn "7 passed\|4 passed" docs/tasks/t_08af0a60 docs/tasks/t_86779d0c` shows no e2e count other than 9. Read the `playwright.config.ts` comment and the OWNER_GUIDE "Known deviation" line (item 5).
7. `cd frontend && npm run e2e` → `9 passed`.
8. Full suite: `uv run pytest -n auto --dist loadfile -q` → `2796 passed, 11 skipped` (developer run, `-n 2` because of a small sandbox; frontend `npm test`: 192 tests, 21 files). Test case 7 above now reads: message = standard CDS text once, then `Reason: data licensing removed N values of core variables ...`.
