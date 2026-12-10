# T27: Front-end scaffold and CI update

## What changed and why
The `frontend/` folder now holds a Vite + React + TypeScript app. It shows the seven steps of the web tool as an empty shell (Location, Stations, Product, Date range and options, Run, Progress, Download); later cards fill them in. API types are generated from `schemas/openapi.json`, so the front end and server cannot drift unnoticed: CI fails if the generated file is stale. CI keeps its single `ci` job and now also runs the npm checks, including a licence check on production dependencies. The README host rule also names `::` next to `0.0.0.0`.

## Run it on the Mac
Needs Node 24 (`frontend/.nvmrc`).
1. `cd frontend && npm ci && npm run build`. Expect `dist/` to appear.
2. From the repo root: `METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=/path/to/existing/dir uv run python -m meteoman serve`. Open http://localhost:8000. Expect the MeteoMan page with a step list; Next and Back move through the steps.
3. Development: keep the server running, then `cd frontend && npm run dev` and open http://localhost:5173. Edits show instantly. `/api` calls are proxied to `127.0.0.1:8000` (e.g. http://localhost:5173/api/health shows `{"status":"ok",...}`).

## Manual checks
- `npm test` → 29 tests pass (5 files).
- `npm run check:types` → "up to date". Append a line to `src/api/types.ts` and rerun → fails; `npm run gen:types` restores it.
- `npm run check:licenses` → exit 0. The unit test proves a fake `GPL-3.0` dependency fails.

## Files to read, in order
1. `.github/workflows/ci.yml`: the added Node steps in the one `ci` job.
2. `frontend/package.json`: scripts and dependencies (the §5 list; no react-leaflet).
3. `frontend/vite.config.ts`: dev proxy (Host kept acceptable to the server) and vitest setup.
4. `frontend/scripts/gen-types.mjs`: type generation and the stale check.
5. `frontend/scripts/check-licenses.mjs` and its test: allow-list from PLAN §5.
6. `frontend/src/api/client.ts`, `src/steps.ts`, `src/App.tsx` and their tests.
7. `README.md`: new "Front end" section.

## Known limits
- `typescript` is pinned to 5.9 because `openapi-typescript` 7 does not accept TypeScript 6.
- `src/api/types.ts` is generated; ESLint skips it.
- Playwright is installed as a dependency (PLAN §5) but no browser tests exist yet and its browsers are not downloaded.
- The shell has no real step content, no styling, and no Leaflet use yet.
- The proxy only works with a server that accepts the `127.0.0.1` Host (the default).

## Round 1 changes (architect's review)
- `api.createJob` now returns `JobCreated` (`{job_id}`), derived from the generated `paths`.
- `npm run check:licenses` now evaluates SPDX expressions itself: `MIT AND GPL-3.0`, `WITH`, `MIT*` and `UNKNOWN` fail; `(MIT OR GPL-3.0)` passes. Same rules as the Python checker.
- CI runs the front-end steps before the Python tests, and the tests run in parallel (`pytest -n auto --dist loadfile`, new dev dependency `pytest-xdist`, MIT). `timeout-minutes` is unchanged at 10.
- ESLint has the React hooks rules on `src/**/*.tsx` (`eslint-plugin-react-hooks`, MIT). Node types/globals are only for `scripts/**` and config files, so `process` in `src/` fails `npm run typecheck`.
- One line in `tests/unit/test_ci_skeleton_tester.py` (the §5 dev-dependency list) now includes `pytest-xdist`; without it that test fails.
