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
8. **e2e.** `cd frontend && npm run e2e` → `7 passed` (4 flow + 3 tester). The flow tests check the banner, marker in EPW/report.json/DDY and `SizingPeriod:DesignDay`. Afterwards `ls $TMPDIR | grep meteoman-e2e` shows no new directory. Force a failure: `E2E_PORT=1 npx playwright test e2e/flow.tester.spec.ts` (port 1 is unsafe, goto fails) → the run prints `e2e data kept for inspection: <dir>` and the directory exists. With `E2E_DATA_DIR=<dir> npm run e2e` the directory is never deleted.
9. **Edge.** The e2e config throws on a missing `frontend/dist` before it creates any directory.

Chromium may crash in a memory-limited sandbox; that is environmental. Report sandbox results and the exact-head `ci` result separately.
