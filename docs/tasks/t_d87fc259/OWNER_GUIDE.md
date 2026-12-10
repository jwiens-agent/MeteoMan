# T26: HTTP API (owner guide)

## What changed and why
The server side of the web tool: a FastAPI app (`meteoman.api`) that lets a browser search stations, upload an EPW, start AMY/TMY/DDY jobs, watch progress and download the files. It only wraps what already exists (job runner, products, station catalog). I also did the three T25 runner follow-ups: an aborted `start()` now waits for work that had begun, a job submitted just as the server stops is marked failed instead of stuck `queued`, and the T25 guide sentence was corrected. Failed jobs show a short message; a message that would carry a stack dump is replaced by a one-line summary (the details stay in the server log).

## Run it
```
cd MeteoMan && uv sync --locked
METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=/some/existing/dir uv run python -m meteoman serve
```
Open http://127.0.0.1:8000/docs for the interactive API. Without `METEOMAN_FAKE_SOURCES=1` it uses the real sources (ERA5 needs `CDSAPI_KEY`). `frontend/dist` is served at `/` once the front end exists.

## Manual checks
1. `curl -s localhost:8000/api/health` gives `{"status":"ok",...}`.
2. `curl -s localhost:8000/api/config` shows `cds_configured` true/false and never the key.
3. One AMY job:
   ```
   curl -s -X POST localhost:8000/api/jobs -H 'content-type: application/json' \
     -d '{"product":"amy","location":{"station_id":"USW00094846"},"period":{"start":"2023-01-01","end":"2023-01-07"}}'
   curl -s localhost:8000/api/jobs/<job_id>          # repeat until "state":"succeeded"
   curl -OJ localhost:8000/api/jobs/<job_id>/files/<name from "files">
   curl -OJ localhost:8000/api/jobs/<job_id>/bundle.zip
   ```
   Expect `202` with a `job_id`, then progress up to 1.0, then files (EPW, report.json, report.md) that download.
4. One upload and a DDY from it:
   ```
   curl -s -F file=@tests/fixtures/epw/tmyx_small.epw localhost:8000/api/uploads
   curl -s -X POST localhost:8000/api/jobs -H 'content-type: application/json' \
     -d '{"product":"ddy_upload","upload_id":"<upload_id>"}'
   ```
   Expect `typical.is_typical: true` with reasons, then a DDY job that succeeds.
5. Bad input: a TMY with two years, `lat` 95, or a malformed EPW (`tests/fixtures/epw/malformed/*`) each give `422` with a readable message; a file over 10 MB gives `413`.
6. `curl --path-as-is localhost:8000/api/jobs/<id>/files/../../x` gives 404.

## Files worth reading (in order)
1. `src/meteoman/api/schemas.py`: request and response models; all request limits live here.
2. `src/meteoman/api/app.py`: the routes, the lifespan (runner start and stop), the error policy, the data-latency check.
3. `src/meteoman/api/work.py`: the functions the worker processes run.
4. `src/meteoman/__main__.py`: `serve` and `openapi`.
5. `src/meteoman/jobs/runner.py`: `public_error`, follow-ups (a) and (b).
6. `schemas/openapi.json`: generated; the front end will build its types from it.
7. `tests/unit/api/test_api.py`, `tests/unit/jobs/test_jobs_t26.py`.

## Behaviour worth knowing
- A period that ends after the data exists is a 422. Both modes: the period must end at least 120 days ago (NASA POWER solar lag, one message names it); for a TMY the last year must be over by that date. `ddy_upload` has no bound.
- `bundle.zip` is the product's own zip when it made one (DDY), otherwise it is built on request.
- Uploads are stored under `<data dir>/uploads` and removed when older than 24 hours (setting `METEOMAN_UPLOAD_RETENTION_HOURS`) and not used by a queued or running job; checked at server start and at most hourly.
- The `decomposition` option was removed (no product reads it); sending it is a 422.
- `JobStatus.error` shows only: messages of `RequestError` and of `MeteoManError` subclasses (source unavailable, credentials missing, data dir missing, invalid EPW, TMY and settings errors) and the runner's fixed messages. Any other failure shows `<ExcType>: internal error (details are in the server log)`; the traceback is in the server log.
- Host rule: the server answers only for `Host: localhost`, `127.0.0.1` or `[::1]` (any port); other hosts get 400 (blocks DNS rebinding). `serve --host X` also allows X (an IPv6 address is bracketed; a loopback such as `127.0.0.2` is accepted too); `--host 0.0.0.0` and `--host ::` allow any host and log a warning. Since cleanup 5 a POST/PUT/PATCH/DELETE with an `Origin` header that names another host gets 403, and uploads older than 24 h with no queued or running job are deleted (see `docs/tasks/t_3a9e772a/`).
- Stopping the server with Ctrl-C waits for a running product to finish, which can include a long CDS wait.

## Limits, not tested
- Only fake sources were used; real ERA5, GHCNh and POWER runs through the API are not tested here.
- One server process per jobs database; no authentication; no rate limit.
- The three product error cases (enthalpy range, sparse month, too few TMY years) are tested with stand-in products that raise the real exception classes, because the fake data cannot produce them.
