# Cleanup 7: owner guide (card t_86779d0c)

## What changed and why
Review follow-ups from the e2e test (PR 43), the job flow (PR 44) and the licence checks (PR 45), plus one visible change: **demo data now says it is demo data.** With `METEOMAN_FAKE_SOURCES=1` the web page shows a yellow banner, and every file carries "SYNTHETIC DEMO DATA, not real weather". Before, downloads from demo mode named NOAA and NASA as the source, which was wrong.

Other fixes:
- The e2e temp folder is removed after a passing run (kept after a failure, so you can look at it). Known deviation: the folder is created when Playwright loads its config (the web-server settings are read before any setup step runs), and it is removed by the config's reporter. If you pass `--reporter` or `--list` on the command line, the reporter is replaced and the folder `$TMPDIR/meteoman-e2e-*` stays behind without any message; delete it by hand, or set `E2E_DATA_DIR` to use your own folder.
- A late answer for the previous job can no longer show up under the next job.
- With no ERA5 key, a station run that lost licensed values and now has gaps in core variables says so in the error (the standard credentials sentence once, then the reason). Demo reports no longer carry a data-licensing section or name real CC BY providers.
- The source-357 text says precipitation gaps are set to 0.

## Run it
```bash
(cd frontend && npm ci && npm run build)
METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=~/scratch/demo uv run python -m meteoman serve
```
Open http://127.0.0.1:8000.

## Manual checks
1. The yellow banner "SYNTHETIC DEMO DATA, not real weather…" is at the top. Start the server without `METEOMAN_FAKE_SOURCES` (needs real catalog data): no banner.
2. Search "chicago", run AMY for a week, download. Open the `.epw`: line `COMMENTS 1` starts with the marker (comma shown as `;`). Open `report.md`: the marker is the first line under the title; the sources list says "Synthetic demo data", no NOAA/NASA.
3. Run DDY: the `.ddy` file's first line is `! SYNTHETIC DEMO DATA, not real weather`.
4. `cd frontend && npm run e2e`: `9 passed`, and no `meteoman-e2e-*` folder is left in your temp dir.

## Files worth reading, in order
1. `src/meteoman/report/codes.py`: the marker text and the new warning code.
2. `src/meteoman/products/common.py`: demo source entries, marker in COMMENTS 1 and in the report.
3. `src/meteoman/products/{amy,tmy,ddy}.py`, `ddy/writer.py`, `report/markdown.py`: pass the flag through.
4. `frontend/src/components/DemoBanner.tsx`, `App.tsx`: the banner.
5. `frontend/src/features/job/JobFlow.tsx` and its test: the `currentJob` ref.
6. `src/meteoman/pipeline/history.py`: the licensing reason in `CredentialsMissing`.
7. `frontend/playwright.config.ts`, `e2e/cleanup-reporter.ts`, `e2e/flow.spec.ts`: e2e cleanup and new assertions.

## Known limits
- A DDY made from an uploaded EPW is not marked (the data are the user's).
- Not done (not in the card's list): PR 44 nits n1, n4–n7, DN1, DN2; two PR 43 nits in tester files. See `TEST_HANDOFF.md`.
- Open owner questions are untouched: DDY < 3-year rule, `/api/config` date clamp, station-mode POWER lag, `check_period` strictness, T29 D1/D2.
- Opening the Playwright config without running tests (`show-report`) can still create an empty temp folder.
- Python suite: no warnings in a full run; `test_restrictions.py` alone shows one third-party `httpx`/Starlette deprecation warning.
