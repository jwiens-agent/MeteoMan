# T30: End-to-end UI test and demo mode (owner guide)

## What changed
A Playwright test now clicks through the real web tool in a real browser: it searches for a
station, runs AMY, TMY and DDY, downloads the files, and uploads an EPW to get a DDY. The server
it uses runs in **demo mode** (fake weather sources, no network, throwaway data folder). Each
downloaded EPW is checked with the project's own `read_epw`. It is not part of CI.
No application code changed.

## Run it on the Mac
```
cd MeteoMan && uv sync --locked
cd frontend && npm ci && npm run build
npx playwright install chromium      # once
npx playwright test                  # add --headed to watch
```
Expect `4 passed` in about 20 seconds. (`npm run e2e` is the intended name, but that needs a
one-line `scripts` entry in `package.json`, which this card was not allowed to touch; see below.)

## Try demo mode by hand
```
METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=/tmp/meteoman-demo uv run python -m meteoman serve
```
Open http://127.0.0.1:8000, search "chicago", pick the station, choose AMY, set 2023-01-01 to
2023-01-07, Run, then Go to downloads. You get an EPW, a report and a zip. The data is synthetic.

## Files to read, in order
1. `frontend/playwright.config.ts`: starts the server on a random port with a temp data dir.
2. `frontend/e2e/flow.spec.ts`: the four tests.
3. `frontend/e2e/check_epw.py`: the small Python step that runs `read_epw` on a download.
4. `README.md`: new "Demo mode" section at the end.

## Known limits
- `npm run e2e` is missing until `"e2e": "playwright test"` is added to `frontend/package.json`
  (needs your approval). `npx playwright test` is the same thing.
- Only Chromium is configured. Firefox was not tried.
- Needs `npm run build` first (the server serves `frontend/dist`); the test says so if it is missing.
- The test finds things by their visible labels; if Cleanup 6 renames a label, update the test.
