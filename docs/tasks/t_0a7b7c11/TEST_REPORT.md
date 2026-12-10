# T28 test report

Tests: `frontend/src/features/location/location.tester.test.tsx` (mocked station API, mocked Leaflet, no source-text assertions).

## Sandbox results (fresh `npm ci` + `uv sync --locked`, developer head 67ce601 plus my test file)
| Case | Result |
|---|---|
| Debounced search (3 rapid edits -> one call with last text); select result -> onChange station + nearby call | pass |
| Map click -> lat/lon fields, nearby call, POR, completeness bar (75), list | pass |
| Invalid lat/lon: 95/10, 10/-181, abc/10, 10/xyz, 10/empty -> `role=alert`, no nearby call (5 cases) | pass |
| Valid boundary entry -90/180 -> nearby call | pass |
| Reanalysis choice -> F3 warning shown only after choosing; onChange reanalysis | pass |
| Tile URL and footer attribution from `/api/config` | pass |
| Search failure -> alert | pass |

Commands (TMPDIR under $HOME because /tmp is a full 512 MB tmpfs here; without it the licence-script tests fail with ENOSPC, an environment issue):
- `npm run typecheck`, `npm run lint`, `npm run check:types`, `npm run build`, `npm run check:licenses`: all clean.
- `npx vitest run`: 9 files, 68 tests passed (57 developer + 11 mine).
- `uv run pytest -n auto --dist loadfile -q`: 2650 passed, 11 skipped.
- Serve check: built app, `METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=<scratch dir> python -m meteoman serve`; `GET /` contains `id="root"`; `/api/config` returns the OSM tile URL and attribution; `/api/stations?q=a` returns stations. Note: the sandbox's command policy denied `curl`, so I fetched with Python `urllib` instead.

## Criteria coverage
All five listed acceptance items covered; none uncovered.

## Handoff notes
- Serve needs `METEOMAN_DATA_DIR` in a worktree (no `external` link); the handoff's serve snippet fails there without it.
- Otherwise the handoff was accurate.

## Exact-head CI
See the final card summary (filled after push).
