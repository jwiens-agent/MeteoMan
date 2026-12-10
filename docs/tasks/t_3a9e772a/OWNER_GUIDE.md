# Cleanup 5: T26 follow-ups (owner guide)

## What changed and why
Four small follow-ups from the T26 review, all in the web server:

1. **Tests for every product wrapper**: each of `amy`, `tmy`, `ddy`, `ddy_upload` is checked to turn an unexpected `KeyError` into the fixed message `KeyError: internal error (details are in the server log)`.
2. **More hosts**: `[::1]` is now allowed by default. `serve --host ::1` works, `--host 127.0.0.2` (any other loopback) is added to the allowed hosts, `--host fd00::5`-style IPv6 values are written in brackets, and `--host ::` behaves like `0.0.0.0` (any Host allowed, plus a warning).
3. **Origin check**: a POST/PUT/PATCH/DELETE whose `Origin` header names a host that is not allowed gets `403`. This stops a web page in your browser from posting to your local server. No `Origin` (curl, scripts) is fine. Any scheme and port on an allowed host is fine.
4. **Upload retention**: uploaded EPW files older than 24 hours that no queued or running job uses are deleted, at server start and at most once an hour after that (checked when an upload arrives). Setting: `METEOMAN_UPLOAD_RETENTION_HOURS` (default 24, minimum 1). This replaces the old rule that tied uploads to the 7-day job retention.

Docs: the T26 report and guide were corrected (CI run 48501455571 at ad78df9: success; the `::` and `0.0.0.0` line). README.md is untouched on purpose (T27 edits it); the new setting is described in the code docstring of `src/meteoman/api/app.py` and here.

Note: the card names `core/settings.py`, but the settings class is in `src/meteoman/core/config.py`; that is where the one new field went.

## Run it
```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/t_3a9e772a
uv sync --locked
METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=$(mktemp -d) uv run python -m meteoman serve --port 8765
```

## Manual checks
- Cross-origin refused: `curl -i -X POST http://localhost:8765/api/jobs -H 'Origin: http://evil.example' -H 'Content-Type: application/json' -d '{}'` gives `403`.
- Same origin: the same with `-H 'Origin: http://localhost:5173'` gives `422` (it got past the Origin check, the body is invalid).
- No Origin: the same without the header gives `422`.
- IPv6: restart with `--host ::1`, then `curl -g http://[::1]:8765/api/health` gives `200`. With `--host ::`, the log shows the DNS-rebinding warning and `curl -H 'Host: anything.example' http://127.0.0.1:8765/api/health` gives `200`.
- Secondary loopback: `--host 127.0.0.2`, then `curl http://127.0.0.2:8765/api/health` gives `200`.
- Retention: with the server stopped, put a file `<data dir>/uploads/<32 hex digits>.epw` and set its age with `touch -d '2 days ago'`; start the server; the file is gone.

## Files worth reading, in order
1. `src/meteoman/__main__.py`: `allowed_hosts_for` (host rules).
2. `src/meteoman/api/app.py`: `OriginCheckMiddleware`, `purge_stale_uploads`, `maybe_purge` and the module docstring.
3. `src/meteoman/core/config.py`: `upload_retention_hours`.
4. `tests/unit/api/test_cleanup5.py`: all new tests.
5. `docs/tasks/t_d87fc259/`: the two small doc corrections.

## Known limits
- The hourly purge is checked on upload requests and at start; a server that gets no uploads does not purge in between (nothing new is created then either).
- The Origin check protects against browsers; it is not authentication. Anyone who can reach the port without an `Origin` header can still use the API.
- `schemas/openapi.json` did not change.
- Not tested: a real browser; `--host` on a machine with a real second network address.
