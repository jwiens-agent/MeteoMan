# T27 test handoff

Branch `feat/t27-frontend` (worktree branch `wt/t_e949a63b`). Node 24 and npm are needed (`frontend/.nvmrc`).
Add tester tests only as `frontend/src/**/*.tester.test.ts(x)`.

## Setup
```bash
uv sync --locked
cd frontend && npm ci
```

## Full suite
```bash
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
cd frontend && npm run check:types && npm run lint && npm run typecheck && npm test && npm run build && npm run check:licenses
```
Expected: Python suite as on main (all pass); `npm test`: 3 files, 7 tests passed. Every npm command exits 0.

## Cases
1. **Shell renders (AC: a vitest test renders the shell).** `cd frontend && npm test`. Expect `src/App.test.tsx` passes: heading "MeteoMan", 7 steps listed in order (Location, Stations, Product, Date range and options, Run, Progress, Download), Next/Back/step-list navigation, Back disabled on step 1, Next disabled on step 7.
2. **Build served at `/` (AC: build output served by serve).**
   ```bash
   cd frontend && npm run build && cd ..
   mkdir -p ~/scratch/t27-data
   METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=~/scratch/t27-data uv run python -m meteoman serve --port 18765 &
   curl -s -H "Host: localhost:18765" http://127.0.0.1:18765/ > /tmp/index.html; grep -c 'id="root"' /tmp/index.html
   curl -s -H "Host: 127.0.0.1:18765" -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18765/
   curl -s -H "Host: evil.example" -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18765/
   ```
   Expect `1`, `200`, `400`. The index references `/assets/index-*.js`, which returns 200. Pick another port if 18765 is busy and check the reply is MeteoMan's, not another server's. Stop the server afterwards.
3. **Stale types fail (AC: CI fails if types.ts is stale).** In `frontend/`: `npm run check:types` exits 0 ("up to date"). Then `echo "// stale" >> src/api/types.ts; npm run check:types; echo $?` prints "src/api/types.ts is stale" and exit 1. Restore with `npm run gen:types` (output identical to the committed file; `git diff --stat src/api/types.ts` empty). Run `gen:types` twice: no diff (deterministic).
4. **Licence check passes and fails (AC).** `npm run check:licenses` exits 0 and prints a summary (MIT, BSD-2-Clause). `npm test` includes `scripts/check-licenses.test.mjs`, which builds a temp project with a fake dependency: `MIT` exits 0, `GPL-3.0` exits non-zero. Manual probe: in a temp dir create `package.json` (`{"name":"p","private":true,"dependencies":{"fake":"1.0.0"}}`) and `node_modules/fake/package.json` (`{"name":"fake","version":"1.0.0","license":"GPL-3.0"}`), then `node frontend/scripts/check-licenses.mjs --start <dir>`: exit non-zero, message names `fake@1.0.0`.
5. **Types only from openapi.json (AC).** `frontend/scripts/gen-types.mjs` reads only `../schemas/openapi.json`; `schemas/report.schema.json` is not referenced anywhere under `frontend/`.
6. **Dev proxy.** Start the API (`serve --port 18765` as above), then in `frontend/`: `METEOMAN_API_URL=http://127.0.0.1:18765 npm run dev -- --port 15173` and `curl -s http://localhost:15173/api/health`. Expect `{"status":"ok","version":"0.1.0"}`.
7. **CI (AC: exactly one job `ci`, at most 10 minutes).** On the exact head, `gh run list --branch feat/t27-frontend` then `gh run view <id> --json jobs`: one job named `ci`, conclusion `success`, completed minus started at most 10 minutes (quote it). Keep sandbox and CI results separate in the report. The developer's measured duration is in the card handoff.

## Edge cases
- Without `frontend/dist`, `serve` still starts and `/api/health` works (`/` returns 404).
- README: the host rule now reads "`0.0.0.0` or `::` allows any and warns".
