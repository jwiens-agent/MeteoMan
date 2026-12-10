# T29 test handoff (card t_727b6249, branch feat/t29-job)

## Setup
```
cd frontend && npm ci && cd ..
uv sync --locked
mkdir -p ~/scratch/t_727b6249/tmp && export TMPDIR=~/scratch/t_727b6249/tmp   # /tmp is a small tmpfs
```

## Full suite
- `cd frontend && npm run lint && npm run typecheck && npm run check:types && npm test --silent && npm run build && npm run check:licenses`
  Expected: all pass; vitest 13 files, 112 tests (before tester additions).
- `uv run pytest -n auto --dist loadfile -q` (from repo root). Expected: all pass (no Python changed). Needs TMPDIR as above or you get "database or disk is full".

## Acceptance criteria and where they are covered
Inputs and expected values are in the tests named; re-check them with your own cases.

1. Each product builds the expected JobRequest
   - AMY/station: `{product:"amy", mode:"station", location:{station_id}, period:{start,end}}`.
   - TMY/point: `{product:"tmy", mode:"reanalysis", location:{lat,lon}, period:{start_year,end_year}}`, defaults 2011–2025 when "now" is 2026-12-10.
   - DDY: as TMY plus `options` containing only values that differ from `/api/config` defaults (e.g. `heating_percentiles:[99.6]`).
   - ddy_upload: exactly `{product:"ddy_upload", upload_id}` (no location, period or mode).
   - (`request.test.ts`, `JobFlow.test.tsx`)
2. < 3 years blocks submit (Run disabled, message "at least 3 years"); 3–9 years shows "Only N years" warning and Run works; 10 years no warning. TMY and DDY.
3. Polling: GET /api/jobs/{id} every 1.5 s; stops at succeeded, failed, expired and on unmount; a failed job shows `Job failed: <error>` verbatim; a network error is shown and polling continues.
4. Typical-year upload (`typical.is_typical` true) shows a bordered alert "Warning: typical-year file … understate extremes" with the reasons, repeated on the Run step. A non-typical upload shows no alert.
5. Downloads: each file links to `/api/jobs/{id}/files/{name}`; zip links to `/api/jobs/{id}/bundle.zip`.

## Edge cases / failure paths
- 422 on POST /api/jobs (period inside the latency, unknown station, expired upload_id): server text shown in an alert on the Run step; no navigation.
- Upload > 10 MB: rejected in the browser without a request; 413/422 from the server: text shown.
- No location chosen: Run disabled with "Choose a location first".
- report.json missing: summary falls back to the job's warnings.
- Bad option text (percentiles outside 0–100, clearness > 1.2, negative weights) blocks Run with a message.

## Built-app check (Playwright, from ~/scratch/t_727b6249/, do not commit)
`cd frontend && npm run build`, then `METEOMAN_FAKE_SOURCES=1 python -m meteoman serve` (use a temp data dir if the app supports it; see README). Stub OSM tiles. Pick a station, run AMY (period at least 120 days old), download the zip; upload a small EPW for a DDY and download the result; start an AMY ending today and see the 422 message.
Follow OWNER_GUIDE.md for the click path.

## Not changed
`src/meteoman/`, `schemas/`, `.github/`, `README.md`, `package.json`, lockfile, the location feature. App.tsx is the only shared file touched.
