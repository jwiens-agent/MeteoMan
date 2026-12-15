# MeteoMan

## Development

Requires [uv](https://docs.astral.sh/uv/); it installs the pinned Python (3.12) itself.

```
uv sync --locked                                       # create .venv from uv.lock
uv run pytest                                          # unit tests, offline (live and external are deselected)
uv run pytest -m live                                  # live-service tests (none yet; never run in CI)
uv run ruff check . && uv run ruff format --check .    # lint
uv run python scripts/check_licenses.py                # licence allow-list check
```

CI (`.github/workflows/ci.yml`, one job `ci`) runs the same steps on every pull request
that changes more than Markdown or `docs/`.

Dependency licences are checked against an allow-list (MIT, BSD, Apache-2.0, ISC and
similar). A package outside it needs an entry with a one-line reason in
`licenses-overrides.toml`, approved by the architect.

Environment variables (see docs/PLAN.md section 4):

| Variable | Default | Meaning |
|---|---|---|
| `METEOMAN_DATA_DIR` | `./external` if present | Root for `cache/` and `jobs/`; must already exist |
| `METEOMAN_CACHE_DIR`, `METEOMAN_JOBS_DIR` | under the data dir | Raw-data cache, job outputs |
| `METEOMAN_RETENTION_DAYS`, `METEOMAN_MAX_WORKERS` | 7, 1 | Job retention, worker processes |
| `METEOMAN_FAKE_SOURCES` | unset | `1` uses fixture-backed fake sources (demo, no network) |
| `METEOMAN_EXTERNAL_DIR` | drive path | Large test data for `external` tests |
| `CDSAPI_URL`, `CDSAPI_KEY` | default / unset | ERA5 credentials; never commit them |
| `ENERGYPLUS_DIR` | unset | EnergyPlus install for `eplus` tests |

Most of these are read by code that later tasks add.

## Web tool server (HTTP API)

```
METEOMAN_DATA_DIR=/path/to/data uv run python -m meteoman serve                  # http://127.0.0.1:8000
METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=/path uv run python -m meteoman serve   # no network
uv run python -m meteoman openapi                                                 # rewrite schemas/openapi.json
```

Interactive docs are at `/docs`. Routes: `/api/health`, `/api/config`, `/api/stations`,
`/api/stations/nearby`, `/api/stations/{id}`, `POST /api/uploads` (EPW, at most 10 MB),
`POST /api/jobs` (202), `/api/jobs/{id}`, `/api/jobs/{id}/files/{name}`,
`/api/jobs/{id}/bundle.zip`. `frontend/dist` is served at `/` when it exists. One server
process owns a jobs database. `JobStatus.error` holds only messages written for the user
(`RequestError`, `MeteoManError` subclasses, the runner's fixed messages); any other failure is
`<ExcType>: internal error (details are in the server log)`. Only `localhost` and `127.0.0.1` are
accepted as `Host` (`serve --host X` adds X; `0.0.0.0` or `::` allows any and warns). Periods must end
120 days or more ago (NASA POWER lag) in both modes. `schemas/openapi.json` is committed and
compared in a test;
the front end generates its types from it.

## Front end

`frontend/` is a Vite + React + TypeScript (strict) app. It needs Node 24 (`frontend/.nvmrc`).

```bash
cd frontend
npm ci
npm run build            # writes frontend/dist; `python -m meteoman serve` serves it at /
npm run dev              # dev server on http://localhost:5173, proxies /api to the API
npm run lint && npm run typecheck && npm test
npm run gen:types        # regenerate src/api/types.ts from ../schemas/openapi.json
npm run check:types      # fails if types.ts is stale (CI runs this)
npm run check:licenses   # production dependencies against the allow-list (CI runs this)
```

`npm run typecheck` checks `src/` against browser types only (`tsconfig.json`) and the Vite
config against Node types (`tsconfig.node.json`); ESLint gives Node globals only to
`scripts/**` and config files, and applies the React hooks rules to `src/**/*.tsx`. The Python
suite runs in parallel in CI (`pytest -n auto --dist loadfile`, pytest-xdist).

`src/api/types.ts` is generated from `schemas/openapi.json` only. After `python -m meteoman
openapi` changes the schema, run `npm run gen:types` and commit both files.

The dev proxy forwards `/api` to `http://127.0.0.1:8000` (override with `METEOMAN_API_URL`) and
rewrites `Host` to `127.0.0.1:<port>`. The server only accepts `localhost` and `127.0.0.1` as
`Host`, so do not point the proxy at another name unless you start the server with
`serve --host <name>`. Start the API first (`python -m meteoman serve`), then `npm run dev`.

## EnergyPlus check (AC4)

Generated EPW and DDY files must be accepted by EnergyPlus 26.2 without severe errors.
`tests/eplus/minimal.idf` is a one-zone model with ideal loads, zone and system sizing, and a
Jan 1 to Dec 31 run period. The check appends the DDY to it and runs a sizing run (`-D`), then an
annual run with the EPW.

CI runs this on every pull request that changes more than docs (`paths-ignore` excludes `**/*.md` and `docs/**`) (`uv run pytest -m eplus`). The EnergyPlus 26.2.0 Linux x86_64
tarball is downloaded once and cached under the key `energyplus-26.2.0-linux-x86_64`.

Locally, download the tarball for your machine from the
[EnergyPlus 26.2.0 release](https://github.com/NREL/EnergyPlus/releases/tag/v26.2.0), unpack it
and set `ENERGYPLUS_DIR` to the folder that holds the `energyplus` executable:

```
# Linux arm64 (the agent sandbox); on a Mac use the Darwin macOS14.0-arm64 tarball instead
curl -L -O https://github.com/NREL/EnergyPlus/releases/download/v26.2.0/EnergyPlus-26.2.0-4bd7a1f26f-Linux-Ubuntu24.04-arm64.tar.gz
mkdir -p ~/energyplus && tar -xzf EnergyPlus-26.2.0-4bd7a1f26f-Linux-Ubuntu24.04-arm64.tar.gz -C ~/energyplus --strip-components=1
export ENERGYPLUS_DIR=~/energyplus
uv run pytest -m eplus -rA                             # the eplus tests (skipped, not failed, without ENERGYPLUS_DIR)
uv run python scripts/eplus_check.py my.epw my.ddy     # the same check on any two files
```

`scripts/eplus_check.py` prints a summary of severe errors, fatal errors and warnings from
`eplusout.err` for both runs. Exit status: 0 clean, 1 severe or fatal error or incomplete run,
2 bad usage or no EnergyPlus install. `--work-dir DIR` keeps the EnergyPlus output folders.

**AC11 references (design-day profiles).** `tests/fixtures/ddy/eplus_reference/` holds hourly
EnergyPlus results for the synthetic case files in `tests/fixtures/ddy/ac11/` (11 design days,
timesteps 1 and 4), with `manifest.json` (EnergyPlus version, sha256 of each input). They are
captured in CI, since EnergyPlus ships x86-64 builds only. When a case file or the EnergyPlus
version changes, the eplus test fails and the CI artifact `eplus-references` holds the fresh files
to commit. On an x86-64 machine: `uv run python scripts/ddy_profile_check.py --capture-refs DIR`.

## Run

### Locally

```bash
(cd frontend && npm ci && npm run build)      # once; the server serves frontend/dist at /
export METEOMAN_DATA_DIR=/path/to/existing/folder   # the folder must exist; cache/ and jobs/ are created inside it
export CDSAPI_KEY=...                         # ERA5 (reanalysis); never put it in the repo
uv run python -m meteoman serve               # http://127.0.0.1:8000
METEOMAN_FAKE_SOURCES=1 uv run python -m meteoman serve   # demo mode: fixtures, no network, no key
```

### In a container

`Dockerfile` builds the front end (Node 24) and then a `python:3.12-slim` runtime that installs the
locked dependencies (`uv sync --locked --no-dev`). The server runs as a non-root user (uid 10001).
The image holds no credentials, no `.env` and no `external/` (see `.dockerignore`).

```bash
docker build -t meteoman .

# Demo: fixture data, no network, no key. Output goes to the mounted folder.
mkdir -p ~/meteoman-data
docker run --rm -p 127.0.0.1:8000:8000 -v ~/meteoman-data:/data \
  -e METEOMAN_FAKE_SOURCES=1 meteoman

# Real data: pass the ERA5 key from your shell. `-e CDSAPI_KEY` (no value) copies it from the
# host environment, so it is not written in the command line, the image or `docker history`.
# It is still visible through `docker inspect <container>` and to anyone with access to the
# Docker socket.
docker run --rm -p 127.0.0.1:8000:8000 -v ~/meteoman-data:/data -e CDSAPI_KEY meteoman
```

Then open <http://127.0.0.1:8000> (`/api/health` and `/docs` also work).

- **Publish on the loopback only (`-p 127.0.0.1:8000:8000`).** Inside the container the server
  binds `0.0.0.0` (otherwise the published port could not reach it). The server then logs a warning
  and accepts any `Host` header and any `Origin`, so its protection against DNS rebinding and
  cross-site requests is off. Binding the published port to `127.0.0.1` keeps other machines out, but it
  does not protect against DNS rebinding or cross-site requests from pages open in your own
  browser, because the Host and Origin checks are off in the container. `-p 8000:8000` would expose it to your whole network, with no login.
  Put a reverse proxy with authentication in front of it before any wider use.
- **Licence condition:** the image contains the timezonefinder ODbL database, so do not push it to
  a public registry without a licence review (`docs/DATA_LICENSING.md`).
- **`/data` is the volume** (`METEOMAN_DATA_DIR=/data`): `cache/` (raw source data), `jobs/`
  (job database and outputs) and `uploads/` (uploaded EPW files) are stored there. With a bind mount the folder
  must be writable by uid 10001 (Docker Desktop on a Mac handles this; on Linux use
  `--user "$(id -u):$(id -g)"` or a named volume such as `-v meteoman-data:/data`).
- One container is one server process and owns its jobs database: do not run two containers on the
  same `/data`.

### ERA5 requests and timing

The history fetch sends **one CDS request per run of consecutive years that are not yet in the
cache** (before: one per year, each waiting in the CDS queue on its own). The reply is split into the
usual per-year cache entries, so a later job for other years reuses them. If the CDS refuses a
request as too large or over a cost or limit, it is split in half and retried (logged as
`splitting`); a connection failure is not split and fails as before.

A job without an elevation first sends one separate one-year request (the elevation estimate), so a
cold job is then two requests; give `elevation_m` and it is one (the counts hold for an empty cache and
no too-large rejection). The `ERA5 request: ...` line is an INFO log that `meteoman serve` does not print,
and `python -c` logging does not reach the spawned job workers. Start the server through the launcher
file, which sets up logging at the top level so the workers get it too:

```bash
uv run python docs/tasks/t_0aa5ed75/serve_with_era5_log.py     # ERA5_OFFLINE_FAKE=1 answers from a fake, no key
curl -s -X POST localhost:8000/api/jobs -H 'Content-Type: application/json' \
  -d '{"product":"tmy","mode":"reanalysis","location":{"lat":50.03,"lon":8.54,"elevation_m":112},"period":{"start_year":2019,"end_year":2021}}'
```

The job's progress text reads `fetch: waiting for the CDS to deliver ERA5 2011-2025` while a
request is open.

### Environment variables

| Variable | Default (image) | Meaning |
|---|---|---|
| `METEOMAN_DATA_DIR` | `/data` | Root for `cache/`, `jobs/` and `uploads/`. It must exist. |
| `METEOMAN_CACHE_DIR`, `METEOMAN_JOBS_DIR` | `$METEOMAN_DATA_DIR/cache`, `…/jobs` | Override the two sub-folders. |
| `METEOMAN_RETENTION_DAYS` | `7` | Days a finished job's output is kept. |
| `METEOMAN_UPLOAD_RETENTION_HOURS` | `24` | Hours an uploaded EPW is kept before it is deleted (at least 1; a queued or running job keeps its upload). |
| `METEOMAN_MAX_WORKERS` | `1` | Job worker processes. |
| `METEOMAN_FAKE_SOURCES` | unset | `1` uses fixture-backed fake sources and a fake station list (demo, no network). |
| `METEOMAN_TILE_URL`, `METEOMAN_TILE_ATTRIBUTION` | OpenStreetMap standard tiles | Map tile source. The OSM tile policy limits heavy use; use your own provider for more than light use. |
| `CDSAPI_KEY`, `CDSAPI_URL` | unset, CDS default | ERA5 credentials. Pass at run time (`-e CDSAPI_KEY`); never build them into an image or commit them. Accept the ERA5 licence on your CDS account first. |

### Data attribution

Output files and the app carry the notices of their data sources: NOAA NCEI GHCNh (station
observations), the Copernicus Climate Change Service ERA5 reanalysis ("Contains modified
Copernicus Climate Change Service information"), NASA POWER (solar), and OpenStreetMap
contributors (map tiles and data, ODbL). Keep these notices when you share the files. The licence
review is in `docs/DATA_LICENSING.md`.

## Demo mode

Demo mode runs the whole tool with no network and no credentials. `METEOMAN_FAKE_SOURCES=1`
replaces the weather sources and the station catalog with fakes (three stations: Chicago O'Hare,
Madrid Retiro, Adelaide Airport). The data is synthetic or cut from test fixtures, so it is
plausible but **not real weather**. Every output says so: the web page shows a banner, and
the EPW (COMMENTS 1), the DDY (first comment line), `report.json` and `report.md` carry the
text "SYNTHETIC DEMO DATA, not real weather". Demo files name no real provider (NOAA, NASA,
Copernicus) as their source.

```bash
(cd frontend && npm ci && npm run build)
METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=/tmp/meteoman-demo uv run python -m meteoman serve
# open http://127.0.0.1:8000, search "chicago", pick a product, run it, download the files
```

The end-to-end browser test (`frontend/e2e/flow.spec.ts`, Playwright) drives exactly this: it starts
the server in demo mode on a random port (set `E2E_PORT` to pin one) with a temporary data directory, searches a station,
runs AMY, TMY and DDY, downloads the files, and uploads `tests/fixtures/epw/tmyx_small.epw` for a
DDY from an upload. Downloaded EPW files are parsed with `read_epw`; the test also checks the demo banner and the
marker in the downloads. It is not part of CI.

```bash
cd frontend
npm ci && npm run build          # the server serves frontend/dist
npx playwright install chromium  # once; skip it if the browsers are installed
npm run e2e
```

`E2E_PORT` pins the port; `E2E_DATA_DIR` the data directory (it is then yours and never deleted);
`E2E_UV` names the `uv` executable if it is not on the PATH; `PWDEBUG=1` or `--headed` shows the
browser. A temporary data directory made by the run is removed after a passing run and kept
after a failing one (it holds the traces; its path is printed).
