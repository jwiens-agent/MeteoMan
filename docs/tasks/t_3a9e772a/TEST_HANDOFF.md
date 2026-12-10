# Test handoff: Cleanup 5 (T26 follow-ups)

Branch `chore/cleanup-5` (from main c6af36b). Add your tests only as `tests/unit/api/test_cleanup5_tester.py`.

## Setup
```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/t_3a9e772a
uv sync --locked
export TMPDIR=~/scratch/t_3a9e772a/tmp; mkdir -p $TMPDIR
```
Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`. Expected: ruff and licenses clean, 0 failures, 0 warnings. The new file alone: `uv run pytest -q tests/unit/api/test_cleanup5.py` gives 37 passed. (Full suite pass count: see the developer's hand-off summary.)

Real server for the cases below: `METEOMAN_FAKE_SOURCES=1 METEOMAN_DATA_DIR=$(mktemp -d) uv run python -m meteoman serve --port 8765 [--host H]`.

## Cases
1. **m1 wrappers.** `uv run pytest -q tests/unit/api/test_cleanup5.py -k "wrapper"` passes 4 (amy, tmy, ddy, ddy_upload). Each asserts error `KeyError: internal error (details are in the server log)`. Own check: patch another exception type and see `<Type>: internal error ...`.
2. **m2 hosts (real server).**
   - `--host ::1`: `curl -g http://[::1]:8765/api/health` is 200; `curl -H 'Host: evil.example' http://localhost:8765/api/health` is 400.
   - `--host 127.0.0.2`: `curl http://127.0.0.2:8765/api/health` is 200; `curl -H 'Host: 127.0.0.3' http://127.0.0.2:8765/api/health` is 400.
   - `--host ::`: log has the "DNS rebinding" warning; any Host (e.g. `evil.example`) is 200 (if the sandbox has no IPv6, say so and rely on `allowed_hosts_for("::") == ["*"]`).
   - Default (no `--host`): `[::1]` Host header is 200.
3. **m3.** `docs/tasks/t_d87fc259/TEST_REPORT.md`, both "Exact-head CI" sections name run 48501455571, ad78df9, success. Verify with `gh run view 48501455571 --json conclusion,headSha`.
4. **D2 Origin (real server).** With `-H 'Origin: http://evil.example'`: `POST /api/uploads` (with `-F file=@tests/fixtures/epw/tmyx_small.epw`) is 403 and nothing lands in `<data dir>/uploads`; `POST /api/jobs` is 403. With `Origin: http://localhost:8765` the upload is 200 and `/api/jobs` with `{"product":"x"}` is 422. Without Origin: upload 200, jobs 422. `Origin: null` and `Origin: http://localhost.evil.example` are 403. GET with a foreign Origin is 200.
5. **D2 retention (real server).** In `<data dir>/uploads/` create `a*32.epw` (age it: `touch -d '2 days ago'`) with no job; start the server: it is deleted. Create `b*32.epw` aged 2 days and a queued `ddy_upload` job naming it (use `JobStore` from `meteoman.jobs.store` on `<data dir>/jobs` with the server stopped, `create("ddy_upload", {"product":"ddy_upload","upload_id":"b"*32})`; note the server marks interrupted jobs failed at start, so for the kept-case also use the unit test `test_purge_removes_old_unreferenced_and_keeps_young_and_referenced`, or hold a running job). A 1-hour-old upload stays. `METEOMAN_UPLOAD_RETENTION_HOURS=0` fails with `SettingsError` naming the variable.
6. **Nit.** `docs/tasks/t_d87fc259/OWNER_GUIDE.md` Host rule line names `--host ::` next to `0.0.0.0`. `git diff main -- README.md schemas frontend .github pyproject.toml uv.lock` is empty.

## Edge cases
- Host check runs before Origin check (bad Host with bad Origin is 400).
- `Origin` host in different case (`http://LOCALHOST:1`) is accepted.
- PUT/DELETE/PATCH with a foreign Origin: 403; without Origin: 405 (route absent).
- `--host "[::1]"` (bracketed) adds nothing.

## Acceptance criteria covered
m1: case 1. m2: case 2. m3: case 3. D2: cases 4 and 5. Nit and file restrictions: case 6.
