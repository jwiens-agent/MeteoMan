# T29 – Front end: product, options, run, downloads, upload (owner guide)

Kanban card: t_727b6249

## What changed and why
The web tool now has steps 3–7 of the workflow. After you choose a location you pick a product (AMY, TMY, DDY, or DDY from an uploaded EPW), set the dates and options, press Run, watch the progress, and download the files and the zip. The download step also shows a summary of `report.json` (warnings, data sources and attribution, TMY source years, months left out). Uploading an EPW shows what the server found in it, and a prominent warning if it looks like a typical year (SPEC D1).

No new npm packages, no API changes. The only edit outside the new folders is the app shell `frontend/src/App.tsx`, which now keeps the location choice and mounts the new component.

## Run it on the Mac
```
cd frontend && npm ci && npm run build && cd ..
uv sync --locked
METEOMAN_FAKE_SOURCES=1 python -m meteoman serve
```
Open the address it prints (http://127.0.0.1:8000 by default). Fake sources give synthetic weather for fake stations, so no internet or keys are needed (map tiles still need internet).

## Manual checks
**1. AMY**
1. Step 1: type a letter or two in the search box (a fake station should show), click a station. The "Selected station" line appears.
2. Step 3 Product: leave AMY chosen. Step 4: the dates are the last full calendar year. Pick a shorter range, for example 2024-03-15 to 2024-04-15 (must be at least 120 days in the past).
3. Step 5 Run: the summary shows station, product and period. Press Run.
   Expected: the Progress step opens, the bar and stage text change about every 1.5 s, then "State: succeeded" and a "Go to downloads" button.
4. Download: you see the EPW file(s), `report.json`, `report.md`, and "Download everything (zip)". Click the zip; it downloads.

**2. TMY**
1. Back to step 3, choose TMY. Step 4: first/last year default to the last 15 complete years.
2. Set the first year equal to the last year minus 1 (2 years). Expected: a red message "needs at least 3 years" and Run is disabled.
3. Set 5 years. Expected: a warning "Only 5 years …" and Run still works.
4. Restore 15 years, Run. Expected: success; the Download step lists "TMY months (source year)" and the attribution list.

**3. DDY from an upload**
1. Step 3: choose "DDY from an uploaded EPW". Use "EPW file" to pick an EPW (for example one downloaded in check 1, or any `.epw`).
2. Expected: "File accepted: <site>, years …". If the file is a TMY (for example the TMY from check 2), an orange box "Warning: typical-year file" with the reasons appears, here and again on the Run step.
3. Step 4: change a percentile list if you like. Run; on success download the `.ddy`.

**4. Failures**
- In AMY, set the end date to today. Press Run. Expected: a red message with the server's text ("… after the newest available data … lag about 120 days"); you stay on the Run step.
- Upload a text file renamed `x.epw`. Expected: "Upload failed:" with the server's message.

## Files worth reading, in order
1. `frontend/src/features/job/request.ts` – the form values, the checks (3-year block, 10-year warning) and how the `JobRequest` is built.
2. `frontend/src/features/job/JobFlow.tsx` – the five steps, the 1.5 s polling and the downloads.
3. `frontend/src/features/job/api.ts`, `report.ts` – the calls, error text, and the `report.json` reader.
4. `frontend/src/features/upload/UploadPanel.tsx`, `api.ts` – the upload and typical-year warning.
5. `frontend/src/App.tsx` – the small mount.
6. `*.test.ts(x)` beside each file.

## Limits and notes
- Going back to the Location/Stations steps clears the old choice (that step starts blank); the job state is kept.
- The default AMY year and TMY/DDY range end at the last complete calendar year. In January–April that can fall inside the 120-day data lag; the server then answers 422 and the message is shown. Change the end date or year.
- Not tested by me: the built app in a real browser (the sandbox /tmp was full, so I could not start the server). The unit tests use mocked API calls; the tester drives the built app. The click path above was written from the code, so adjust the station search text and dates to what the fake data holds.
- The report summary reads `report.json` defensively; if it cannot be read, the job's own warnings are shown instead.
- Uploads are limited to 10 MB (checked in the browser and by the server) and unused uploads are deleted after 24 hours.

## Cleanup 6 additions (see docs/tasks/t_a649889c)
- TMY weights must sum to 1 (same 1e-9 tolerance as the server, counting only the configured index names); the Options step shows the running sum and Run is blocked otherwise.
- The uploaded EPW is kept when you go back to Product; "Remove file" clears it.
- Years must be 1900-2100.
