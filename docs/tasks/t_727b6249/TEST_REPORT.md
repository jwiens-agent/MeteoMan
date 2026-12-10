# T29 test report (card t_727b6249, branch feat/t29-job)

Tested developer head d043b0c. The tester commit adds `frontend/src/features/job/job.tester.test.tsx` and this report only.

## A. Sandbox results (not CI)
Setup: fresh `npm ci`, `uv sync --locked`, `TMPDIR=~/scratch/t_727b6249/tmp`. The sandbox /tmp was full of old pytest dirs and I could not delete them, so everything ran with TMPDIR under scratch.

Commands and results:
- `npm run lint && npm run typecheck && npm run check:types && npm test && npm run build && npm run check:licenses`: all pass. vitest: 14 files, 135 tests (112 developer + 23 mine).
  - One flake: the first, cold full run timed out 9 licence-script tests (5 s limit, spawn-heavy, 222 s run). They passed alone (31 tests) and in a later full run. Not related to T29.
- `uv run pytest -n auto --dist loadfile -q`: 2718 passed, 11 skipped.

### Automated cases (`job.tester.test.tsx`), all pass
| Case | Result |
|---|---|
| AMY station request; AMY point gives reanalysis lat/lon | pass |
| TMY default (no options) and a changed weight gives `tmy_weights` | pass |
| DDY changed cooling percentiles and clearness: options only for changed values | pass |
| ddy_upload is exactly `{product, upload_id}` even with a station chosen; null without an upload | pass |
| TMY and DDY at 1 and 2 years block ("at least 3 years"); 3 and 9 warn; 10 and 15 no warning (12 cases) | pass |
| UI: DDY 2 years disables Run, 3 years enables it with "Only 3 years"; TMY 10 years no warning | pass |
| Upload: typical file shows an alert with both reasons; non-typical shows none | pass |
| Polling uses the job id from createJob; failed job shows the error verbatim (HTML chars not interpreted); no polls afterwards | pass |
| Polling stops after success and after unmount | pass |
| Download links: file hrefs URL-encoded `/api/jobs/{id}/files/{name}`, zip `/api/jobs/{id}/bundle.zip` | pass |

### Built-app drive
Playwright Chromium against `METEOMAN_FAKE_SOURCES=1 python -m meteoman serve` (own data dir via METEOMAN_DATA_DIR/CACHE_DIR/JOBS_DIR), OSM tiles stubbed. Scripts are in ~/scratch, not committed.
- Pick location: searched "chicago", clicked the station; "Selected station" shown. Pass.
- AMY 2024-03-15 to 2024-04-15: succeeded. Downloads list the epw, report.json and report.md. The zip downloaded through the link and is valid (testzip OK, 3 members, epw 135 KB). Pass.
- Failing job: AMY ending today gives a 422. The text is shown verbatim: "The job was not started: the period ends 2026-12-10, after the newest available data (2026-08-12): NASA POWER solar data lag about 120 days". The page stays on Run. Pass.
- TMY: 2 years gives the message and Run disabled; 6 years gives a warning; 15 years ran, with TMY source months and attribution shown. Pass.
- DDY from upload: the AMY epw gave "File accepted", the job ran, and the .ddy downloaded (46 KB). Pass.
- Typical-year warning: uploading the TMY epw showed the orange "Warning: typical-year file" with reasons, repeated on the Run step. Pass.
- A text file renamed to .epw: "Upload failed: line 2: no DATA PERIODS record found". Pass.
- The browser saw only the two expected 422 responses (POST /api/jobs, POST /api/uploads).

### Observation (not blocking, not an acceptance criterion)
After a refused submit (422), the error "The job was not started: ..." stays on the Run step when you change product or dates and come back. I saw it under the TMY summary before running TMY. It clears only on a new submit. Suggest clearing the submit error when the form changes.

## B. Coverage of acceptance criteria
Each product's JobRequest, fewer than 3 years blocks and fewer than 10 warns, polling stops and shows the error, typical-year upload warning, download links: all covered. Uncovered: none.

## C. Handoff notes
The handoff was accurate. The OWNER_GUIDE click path matched the built app (search text "chicago" works with fake data). Chromium downloads need a TMPDIR with free space.

## D. Exact-head CI
See the card's completion summary (the CI result for the final head is recorded there, as it only exists after this push).
