# Cleanup 6 – TEST_REPORT (card t_a649889c)

Tested developer head ffa7df1 (PR #44). The tester commit adds `frontend/src/features/job/cleanup6.tester.test.ts` and this report only.

## Sandbox results (not CI)
Fresh `npm ci` and `uv sync --locked`, TMPDIR under ~/scratch (/tmp was full).
- `npm run typecheck`, `lint`, `check:types`, `check:licenses`, `build`: all exit 0.
- `npx vitest run`: 16 files, 171 tests, all pass (160 developer + 11 mine). One earlier run had `scripts/check-licenses.test.mjs` time out at 5000 ms (machine under load); two reruns were clean. Not related to this change.
- `uv run pytest -n auto --dist loadfile -q`: 2718 passed, 11 skipped, no warnings summary. The 6 warnings do not reproduce.

## Automated cases (`cleanup6.tester.test.ts`), all pass
| Case | Item |
|---|---|
| nearestWorldLon picks the nearest copy (±180, far reference) | T28 d1 |
| parseLatLon rejects hex, exponent, empty, Infinity, out-of-range; accepts `.5`, `-12.5` | T28 d2 |
| fixture weights: 10 names, sum 1 | T29 4 |
| weightsSum running sum, empty/non-number → null, extra keys ignored; roundSum | T29 3 |
| bad sum blocks the request and reports 1.25 | T29 3 |
| sum off by 1e-10 passes; 1e-6 fails | T29 3 (server tolerance) |
| empty weight blocks with "must be a number" | T29 3 |
| weights moved but sum 1 are sent | T29 3 |
| years 1800/2200/1899, `2e3`, `0x7E0` rejected; yearCount null for `2e3` | T29 7 |
| 1900 and 2100 boundaries not rejected (TMY and DDY) | T29 7 |
| parseReport keeps site name and mode; non-objects → null | T29 8, 5 |

Developer's own tests cover m3 ordering, n2, T29 1, 2, 6, 9, and I did not duplicate them. They are checked in the built app below where behaviour matters.

## Built-app checks (Playwright Chromium, fake sources, tiles stubbed; scripts in ~/scratch, not committed)
Server: `METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=~/scratch/t_a649889c/data uv run python -m meteoman serve`.
- m3: point 0.01° from ADELAIDE AIRPORT; the station circle is interactive and the picked-point circle is not. Clicking the circle selected the station (lat/lon moved to -34.9524, 138.5204). PASS.
- d1: point lon 179.9, nearby API stubbed with stations at -179.9 and -179.5. Circles are drawn 10 px and 28 px from the map centre (not a world away). Clicking the far-copy station set lon to -179.9. PASS.
- T29 2: DDY upload → file accepted and typical-year warning shown; Run step stays enabled; back to Product the file, "Remove file" and the D1 warning are still there; Remove clears both; Run disabled with "Upload an EPW file first." PASS.
- T29 3: TMY, ghi=0.5 → "Sum: 1.25 (must be 1)"; Run disabled with "TMY weights must sum to 1; they sum to 1.25."; dni=0 → "Sum: 1 (OK)", Run enabled. PASS.
- T29 7: first year 1800 → Run disabled, "Years must be between 1900 and 2100."; last year 2200 same; inputs have min 1900 max 2100. PASS.

## Criteria coverage
All listed items covered by the developer's tests plus mine plus the built-app checks, except: m1/m2 (docs, read only, text matches the handoff), n1 (nothing to do), T29 6 stale polls (developer test only), T29 9 (developer tests only; no behaviour change to probe), T28 D3 `_leaflet_pos` (no error seen in the built app during the pan/click flows; not otherwise exercised). Excluded by the card: T29 D1 and D2.

## Handoff notes
Accurate. Weight inputs use `aria-label="Weight <name>"`, which made the browser probe easy. Probes need the data dir to exist before `serve`.

## Exact-head CI
See the final comment on the card (filled in after the push).
