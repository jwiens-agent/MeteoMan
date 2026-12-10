# Cleanup 6 – test handoff (card t_a649889c)

## Setup
```
cd frontend && npm ci
cd .. && uv sync --locked
export TMPDIR=$HOME/scratch/t_a649889c/tmp && mkdir -p $TMPDIR   # /tmp may be full
```

## Full suite
- `cd frontend && npm run typecheck && npm run lint && npm run check:types && npm run check:licenses && npm run build && npx vitest run` → all exit 0; vitest: 14 files + new `JobFlow.followups.test.tsx` = 15 files, about 170 tests, all pass (149 before the new follow-up tests; run to see the exact count).
- `uv run pytest -n auto --dist loadfile -q` → 2718 passed, 11 skipped, no warnings summary (checked in a fresh `uv sync --locked`; the 6 warnings seen once on main did not reproduce).

## Items and cases (item → expected)
| Item | Test it | Expected |
|---|---|---|
| T28 m3 | Pick a point; click a station circle right next to / at it (built app) | The station is selected; the red circle has no pointer events. Unit: `LocationStep.test.tsx` "draws the picked point before the stations". |
| T28 d1 | Point at lon 179.9, station at lon -179.9 | Station circle drawn at 180.1. Unit: "world copy nearest the point", `nearestWorldLon`. |
| T28 d2 | Click map; type `0x1A`, `1e1` as lat/lon | Click fills ≤4 decimals; hex/exponent rejected; setView called once per point change, not on station load. |
| T28 n2 | Mock click at lon 180 | Field shows `180` (not -180). |
| T28 m1/m2 | Read `docs/tasks/t_0a7b7c11/OWNER_GUIDE.md` step 7 and TEST_REPORT | Step 7 says the fields/point move to the station; one "Round 1" section. |
| T29 1 | Run refused (422) then edit any field | "The job was not started" message disappears. |
| T29 2 | Product → DDY upload → upload EPW → go to Run → back to Product | File + typical-year warning still shown; "Remove file" clears both; Run disabled with "Upload an EPW file first." |
| T29 3 | TMY → Options → weight ghi = 0.5 | "Sum: 1.25 (must be 1)", error text, Run disabled; set dni=0 → "Sum: 1 (OK)", Run enabled. Tolerance 1e-9. |
| T29 4 | Read `features/job/fixtures.ts` | 10 index names summing to 1. |
| T29 5 | report.json 404 or not an object | "Summary unavailable, see report.md." |
| T29 6 | A tick of the previous job resolves after the next job was created | Ignored (guard: the ref `currentJob`); job2 keeps "Waiting for the first status…". |
| T29 7 | First year 1800 / 2200; also `2e3` | "Years must be between 1900 and 2100." / "Enter a first and a last year."; inputs have min 1900 max 2100. |
| T29 8 | Report with site.name and mode | "Site: X, data mode: Y." |
| T29 9 | `upload/api.ts`, `location/api.ts` | Use `readResponse`/`request` from `api/client.ts`; existing error tests still pass. |

## Edge / failure paths
- A weight left empty: error "must be a number" and no sum shown ("Sum: ?").
- Year bounds apply to DDY too; DDY < 3 years rule is unchanged (excluded).
- Built-app probe (Playwright, not committed): `METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=<scratch> python -m meteoman serve`, tiles stubbed.

## Skipped (with reason)
T29 D1 (owner question), T29 D2 (API change), n1 (nothing to do: no re-wrapping; no formatter added).
