# T30 test handoff

Branch `feat/t30-e2e` (worktree branch `wt/t_08af0a60`). Covers AC9.

## Open issue for the tester/architect: `npm run e2e` does not exist yet
`@playwright/test` is already a devDependency, but `frontend/package.json` has no `e2e` script and
the card forbids editing `package*.json`. Everything works with **`npx playwright test`**
(identical to what `npm run e2e` would run). Adding `"e2e": "playwright test"` to `scripts` is a
one-line change that needs approval. Please decide; do not treat the missing script as a defect of
the test code.

## Setup (exactly as typed)
```
export TMPDIR=~/scratch/<your-card-id>/tmp && mkdir -p $TMPDIR   # sandbox: /tmp is tiny
uv sync --locked
cd frontend
npm ci
npm run build
```
Browsers: the sandbox has Chromium at /opt/playwright (PLAYWRIGHT_BROWSERS_PATH). Elsewhere run
`npx playwright install chromium`. The config has one default project (Chromium). To try Firefox
(under `xvfb-run`), add `browserName: "firefox"` to `use` in `playwright.config.ts` locally and do
not commit it.

## Run
```
cd frontend && npx playwright test
```
Expected: `4 passed` in about 20 s (developer run: Chromium from Playwright 1.65.2, build 1255).
Record the browser and version in TEST_REPORT.md.

## Test cases (all in `frontend/e2e/flow.spec.ts`)
1. **AMY**: search "chicago", pick CHICAGO OHARE INTL AP, Product = AMY, dates 2023-01-01 to
   2023-01-07, Run, wait for "Go to downloads". Every link in Download is saved. Expected: an `.epw`
   among them starting with `LOCATION,`, parsed by `e2e/check_epw.py` (`read_epw`) with rows > 0;
   the bundle zip contains the EPW and `report.json`. (AC9)
2. **TMY**: same station, TMY, years 2018–2022. Expected: EPW parses with `read_epw`, 8760 rows.
3. **DDY**: same station, DDY, years 2018–2022. Expected: a `.ddy` file downloads.
4. **Upload → DDY**: Product = "DDY from an uploaded EPW", upload `tests/fixtures/epw/tmyx_small.epw`,
   "File accepted" appears, Run, a `.ddy` downloads.

## Failure paths to check
- Set `E2E_PORT` to a port already in use: Playwright stops with "... is already used".
- `rm frontend/dist` (or rename): config throws "frontend/dist is missing: run `npm run build` first".
- Rename `tests/fixtures/epw/tmyx_small.epw` locally (do not commit): test 4 fails with a clear
  file-not-found error from `setInputFiles`; tests 1–3 still pass.
- Break `frontend/e2e/check_epw.py` locally (e.g. `read_epw(b"x")`): tests 1 and 2 fail with
  "read_epw failed".

## Not in CI
`grep -rn "e2e\|playwright" .github/` must show nothing.

## Full suites
- `cd frontend && npm run lint && npm run typecheck && npm test && npm run check:types && npm run check:licenses && npm run build` : 14 files, 135 tests pass.
- `uv run pytest -n auto --dist loadfile -q` : 2718 passed, 11 skipped.
- e2e files are not picked up by vitest (include is `src/**` and `scripts/**`).
