# T26 HTTP API: test handoff

Branch `feat/t26-api` (PR "T26: HTTP API"). Everything runs on fake sources, no network. Never print `CDSAPI_KEY`.

## Setup (exactly as typed)
```
git fetch origin && git checkout feat/t26-api
uv sync --locked
export METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=$(mktemp -d)
```

## Full suite
`uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`
Expected: 2442 passed, 11 skipped, 7 deselected (about 6 minutes), 0 warnings. New: `tests/unit/api/test_api.py` (88 tests, about 17 s) and `tests/unit/jobs/test_jobs_t26.py` (7 tests). Run them alone with `uv run pytest -q tests/unit/api tests/unit/jobs/test_jobs_t26.py` (expect 95 passed).

## Test cases (TestClient unless a server is named)
| # | What | Input | Expected | Criterion |
|---|---|---|---|---|
| 1 | health, config | GET /api/health; GET /api/config with `CDSAPI_KEY` set | 200; config has `cds_configured: true`, tile URL, defaults, limits; neither the key nor the text `CDSAPI_KEY` is in the body | config never has the key |
| 2 | stations | `/api/stations?q=chicago`, `/api/stations/nearby?lat=42&lon=-88&radius_km=50`, `/api/stations/USW00094846`, `/api/stations/NOPE` | 200 lists and detail (with `completeness_by_year`); unknown id 404 | routes |
| 3 | bad query | `limit=0`, `lat=95`, `lon=181`, empty `q` | 422 | invalid request |
| 4 | upload ok | POST /api/uploads with `tests/fixtures/epw/tmyx_small.epw` | 200 `{upload_id (32 hex), site, years, typical:{is_typical:true, reasons:[...]}}`; `real_year_small.epw` gives `is_typical:false` | W3 |
| 5 | malformed upload | each file in `tests/fixtures/epw/malformed/` | 422; `detail` is a string; `02_non_numeric.epw` names the line ("line N") | line-specific message |
| 6 | big upload | 10 MB + 1 byte | 413 mentioning "10 MB" | 10 MB limit |
| 7 | invalid job | TMY 2020-2021 (2 years); TMY 41 years; `lat 95`; end before start; AMY 34 years; unknown fields; bad options; `ddy_upload` without `upload_id` | 422 each, no job row created | invalid request |
| 8 | unknown station / upload | station `ZZ000000000`; `upload_id` of 32 `a` | 422 | |
| 9 | data latency | reanalysis AMY ending 2026-08-13 with the clock at 2026-12-10 | 422 naming 2026-08-12 and "120 days"; ending 2026-08-12 gives 202. Station mode: end 2026-12-11 gives 422 "future"; end 2026-12-09 gives 202 | architect note D4 |
| 10 | the four products | AMY (station), TMY 2020-2022, DDY reanalysis 2022-2023, DDY from upload | each `succeeded`, progress 1.0, files listed, each file downloads (200, attachment); `bundle.zip` holds the data files plus report.json and report.md; `report.json` `job.request` equals the stored request; `mode` is `station` or `reanalysis` | jobs reach succeeded |
| 11 | RequestError failures | stand-in products raising enthalpy-out-of-range, sparse-month and `RequestRejected` (too few TMY years) | job `failed`; `error` equals the message; one line; no traceback | PR #35 note |
| 12 | error policy | product raising a message that holds a stack dump | `error` is `RuntimeError: internal error (details are in the server log)`; no path or module name in the JSON | error policy |
| 13 | traversal | `/api/jobs/<id>/files/` plus `%2e%2e%2fjobs.sqlite`, `%2fetc%2fpasswd`, `..%5cx`, `a/b`, `.hidden`, `%00`, unknown names; job id `%2e%2e` | 404, never file content | traversal |
| 14 | states | files of a failed job; of an expired job | 404; 410 | |
| 15 | lifespan | count start and stop calls; a failing `start()` | start once, stop after the lifespan; a failing start fails the lifespan after one attempt | runner rules |
| 16 | static | a `dist/` with `index.html` | `/` serves it; `/api/nope` is still 404 | static |
| 17 | OpenAPI | compare `schemas/openapi.json` with the app | equal; regenerate with `uv run python -m meteoman openapi` | OpenAPI |
| 18 | T25 follow-ups | `uv run pytest -q tests/unit/jobs/test_jobs_t26.py` | (a) an aborted start waits for the product that had begun, and the next start waits for a detached generation; (b) submit paused after the insert, runner stopped, resumed: job `failed` with "the server stopped before the job could start"; wrapped-diagnostic regression | follow-ups a to c |

## Real server (fake sources)
```
uv run python -m meteoman serve --port 8791 &
curl -s localhost:8791/api/health
curl -s -X POST localhost:8791/api/jobs -H 'content-type: application/json' \
  -d '{"product":"amy","location":{"station_id":"USW00094846"},"period":{"start":"2023-01-01","end":"2023-01-07"}}'
```
Poll `/api/jobs/<id>` until `succeeded` (a few seconds), download a file and `bundle.zip`; upload with `curl -F file=@tests/fixtures/epw/tmyx_small.epw localhost:8791/api/uploads`. Stop with `kill -INT` on the server: the log ends with "Application shutdown complete". Pick a free port (`curl localhost:PORT` should fail first).

## Edge cases
- Raw `..` in a URL is normalised by most clients; with curl use `--path-as-is`: expect 404.
- A second server on the same data dir is unsupported (one process per jobs database).
- `bundle.zip` of an AMY or TMY job (no product zip) is built on the fly.
- `python -m meteoman` needs `serve` or `openapi`.
- No new dependency was added.

## Round 1

Setup: `git pull`, `uv sync --locked`. New tests: `tests/unit/api/test_api_errors.py`, plus `test_station_mode_has_the_same_power_bound` in `test_api.py`. Full suite: `uv run pytest -q` (expect all pass, 0 warnings).

| # | Item | Input | Expected |
|---|---|---|---|
| 1 | Error policy | job raising `KeyError('internal_column_name')` | `error` == `KeyError: internal error (details are in the server log)`; traceback in log |
| 1 | Path leak | `FileNotFoundError` on a `/Volumes/...` path | no path in `error`; path in log |
| 1 | Pass-through | `RequestError`, `SourceUnavailable` | message verbatim |
| 2 | start() abort | `_dispatch` raises `KeyboardInterrupt` on first call | generation `closed` set, progress thread dead |
| 3 | POWER bound | amy ending today-120 d / today-119 d, station and point | 202 / 422 naming POWER, 120 days |
| 4 | decomposition | `options.decomposition` | 422; absent from `schemas/openapi.json` (`uv run python -m meteoman openapi` leaves no diff) |
| 5 | Host | `Host: localhost:8000`, `127.0.0.1` / `evil.example` | 200 / 400; `allowed_hosts=["*"]` allows all; `serve --host 0.0.0.0` warns |
| 6 | Docs | OWNER_GUIDE | stop-wait and host rule present |

Real server: `METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=<dir> uv run python -m meteoman serve`, then `curl -H 'Host: evil.example' localhost:8000/api/health` gives 400.
