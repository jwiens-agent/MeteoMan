# Cleanup 6 – T28/T29 front-end follow-ups (owner guide)

Kanban card: t_a649889c

## What changed and why
The reviewers of the location step (PR #40) and the job/upload flow (PR #42) accepted both with a list of small, non-blocking follow-ups. This card does them. No new npm dependencies, no server change.

## Items implemented
| Source | Item | What |
|---|---|---|
| PR #40 m1 | OWNER_GUIDE step 7 | Says a station click moves lat/lon and the point to the station's coordinates. |
| PR #40 m2 | TEST_REPORT | Duplicate "Round 1" section removed; empty CI placeholders replaced by a pointer to PR #40. |
| PR #40 m3 | Picked-point circle covered stations | Drawn first (under the stations) and not interactive. |
| PR #40 n1 | Re-wrapping | No formatter config exists, so I stopped re-wrapping: only changed lines are touched. |
| PR #40 n2 | Test mock wrap | Mock keeps +180 like Leaflet (new test). |
| PR #40 d1 | Stations across the date line | Each station is drawn in the world copy nearest the point (`components/worldLon.ts`). |
| PR #40 d2 | Nits | Map clicks round to 4 decimals; the map re-centres when the point changes, not when stations load; hex/exponent lat/lon (`0x1A`, `1e1`) are rejected. D3: `m.stop()` before `m.remove()` for the `_leaflet_pos` page error (see limits). |
| PR #42 1 | submitError | Cleared on any form or upload change. |
| PR #42 2 | Upload kept | `UploadPanel` is controlled by JobFlow; going back to Product still shows the file and the typical-year warning; "Remove file" clears it. |
| PR #42 3 | Weight sum | Client check with the server's 1e-9 tolerance over the configured names; the Options step shows "Sum: x (OK / must be 1)". |
| PR #42 4 | Fixtures | Real 10-name weights summing to 1. |
| PR #42 5 | report.json fails | "Summary unavailable, see report.md." |
| PR #42 6 | Stale polls | A status whose `job_id` is not the current job is ignored. |
| PR #42 7 | Year bounds | Inputs have min 1900 / max 2100; the form refuses others ("Years must be between 1900 and 2100."); years must be plain digits. |
| PR #42 8 | siteName/mode | Shown on the download step ("Site: …, data mode: …"). |
| PR #42 9 | Shared parsing | `upload/api.ts` and `location/api.ts` use `readResponse`/`request` from `api/client.ts`. |

## Skipped
- T29 D1 (DDY < 3 years) – owner question, per the card.
- T29 D2 (`/api/config` newest date) – needs an API change.

## Run it
```
cd frontend && npm ci && npm run dev
```
(with `METEOMAN_FAKE_SOURCES=1 meteoman serve` for the API, as in the T28/T29 guides.)

## Manual checks
1. Pick a point on the map, then click a station circle right next to it. Expect the station to be selected.
2. Type latitude `0x1A` or `1e1`. Expect a validation message.
3. Click the map. Expect the lat/lon fields to have at most 4 decimals.
4. Product step: choose "DDY from an uploaded EPW", upload an EPW. Go to Options/Run and back to Product. Expect the file and the warning (if typical) to still show. Click "Remove file": it disappears and Run is disabled.
5. Choose TMY, Options: set weight `ghi` to 0.5. Expect "Sum: 1.25 (must be 1)" and Run disabled. Set `dni` to 0: sum 1, Run enabled.
6. Set first year 1800. Expect "Years must be between 1900 and 2100."

## Files worth reading
1. `frontend/src/components/MapView.tsx`, `worldLon.ts` – draw order, world copies, re-centring.
2. `frontend/src/features/location/{validate.ts,LocationStep.tsx}` – strict numbers, rounding.
3. `frontend/src/features/job/{request.ts,JobFlow.tsx}` – weights, years, polling, report note.
4. `frontend/src/features/upload/{UploadPanel.tsx,api.ts}`, `api/client.ts` – controlled upload, shared parsing.
5. Tests: `JobFlow.followups.test.tsx`, `request.test.ts`, `LocationStep.test.tsx`, `UploadPanel.test.tsx`.

## Known limits
- The `_leaflet_pos` page error (D3) was fixed by stopping the map before removing it; I could not reproduce it in jsdom, so it is untested in a browser.
- "Display or drop siteName/mode": displayed.
- The weights sum is shown rounded to 9 decimals.
