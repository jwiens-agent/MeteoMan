# T26 HTTP API: test report (tester, round 1)

Developer head under test: b22f5f7. Tests added: `tests/unit/api/test_api_tester.py` (36 tests).

## Sandbox results (fresh `uv sync --locked`, fake sources, no network)
Separate from CI below.

| Area | Result |
|---|---|
| `/api/config` with `CDSAPI_KEY` set: `cds_configured: true`, key value absent from config, health and openapi.json | PASS |
| Config without key: `cds_configured: false` | PASS |
| Invalid jobs, 422 and no job row: lat 95, TMY 2 years, TMY 41 years, end before start, AMY 40 years, unknown station, unknown product, `ddy_upload` without or with an unknown upload id | PASS (9 cases) |
| Station query lat 95 | PASS (422) |
| Period after available data: reanalysis ending after the POWER limit; station mode ending in the future | PASS (422, readable string) |
| Upload of 10 MB + 1 byte is 413; exactly 10 MB is not 413 (junk content gives 422) | PASS |
| All 8 malformed EPW fixtures: 422 with a string `detail` | PASS |
| AMY job: succeeded, every file downloads, bundle.zip holds report.json, report.md and an .epw | PASS |
| TMY job (2020-2022) and DDY-from-upload job succeed | PASS |
| Three RequestError failures (enthalpy out of range, sparse month, too few TMY years): job `failed`, `error` equals the message, one line, no traceback | PASS (3) |
| Traversal in file name (11 variants: encoded `..`, double-encoded, backslash, absolute `%2fetc%2fpasswd`, NUL, hidden, `a/b`) | PASS, 404 and no file content |
| Traversal in job id (4 variants, 3 sub-routes) | PASS |
| Committed `schemas/openapi.json` equals the app schema | PASS |
| T25 follow-ups (a)/(b) barrier tests `tests/unit/jobs/test_jobs_t26.py` | PASS (7 passed) |

Real `python -m meteoman serve --port 8791` (fake sources, `CDSAPI_KEY` set to a sentinel):
- `/api/config` has `cds_configured: true` and 0 occurrences of the key; the server log has 0 occurrences.
- AMY job for USW00094846 reached `succeeded`; bundle.zip returned 200 (8704 bytes).
- File traversal: `%2e%2e%2fjobs.sqlite` 404, `%2fetc%2fpasswd` 404, `--path-as-is ../../jobs.sqlite` 404, `//etc/passwd` 404.
- 10 MB + 1 byte upload 413 ("larger than the 10 MB limit"). Valid EPW upload 200.
- lat 95: 422. TMY with 2 years: 422. Station period ending in the future: 422. Reanalysis ending 2026-12-05: 422 "NASA POWER solar data lag about 120 days".
- `kill -INT`: log ends "Application shutdown complete".

Full suite (run in three chunks, see the note on /tmp): 819 + 1049 + 610 = **2478 passed, 11 skipped, 0 warnings, 0 failures**. This is the developer's 2442 plus my 36. `ruff check`, `ruff format --check` and `check_licenses.py` are clean.

Commands: `uv sync --locked`; `uv run pytest -q tests/unit/api/test_api_tester.py tests/unit/jobs/test_jobs_t26.py` (43 passed); `uv run pytest -q <dir groups>`; `bash probe.sh` (curl script against the real server).

## Exact-head CI
Round 0 head: the CI run on the final head is in the round 1 section below (ad78df9, run 48501455571, success).

## Criteria coverage
Every criterion in the card (traversal, 10 MB upload, lat 95, TMY 2 years, period after data, config without key, three RequestError failures, T25 (a)/(b), openapi) has at least one case. None are uncovered.

## Notes on the handoff
- The three RequestError tests use stand-in products that raise the real exception classes with the real message texts (also my tests, via the developer's `_api_products.py`). Fake data cannot trigger these, so the real product code paths to the API's error rendering are checked, but not the real raise sites. These are covered in the product cards.
- The handoff's "about 6 minutes" for the full suite was longer here (about 5 minutes of tests in total, but the original unchunked run exceeded 15 minutes with `/tmp` full). Not a code defect.
- Environment: my sandbox `/tmp` (512 MB tmpfs) was full of leftovers, so I pointed `TMPDIR` at ~/scratch for the suite.
- API validation errors from pydantic (e.g. lat 95) return a list `detail`; upload and data-latency errors return a string `detail`. The handoff only promised a string for uploads, so this matches.

# Round 1

Head tested: 67d3c59 (developer's round 1, with main 323888d merged). Fresh `uv sync --locked`.

## Sandbox results (not CI)
Tests: `tests/unit/api/test_api_tester_r1.py`, 31 cases, all pass.

| # | Item | Cases | Result |
|---|---|---|---|
| 1 | Error policy at `_public` | ValueError / PermissionError / ZeroDivisionError / OSError(28) with `/home`, `/Users`, `/var` paths become `<Type>: internal error (...)`, chained `__cause__`; RequestError, SourceUnavailable, DataDirMissing re-raised as the same object; a job failing with a `/Volumes` FileNotFoundError shows only the type in `error`, the path is in caplog | pass |
| 2 | start() abort | two queued jobs, `_dispatch` raises on the first: generation `closed`, progress thread dead, `_gen` None, a later `start()` works | pass |
| 3 | POWER bound | 3 pinned clocks (incl. a UTC-5 clock) x station/point: limit day 202, limit+1 422 naming POWER; bound moves with the clock | pass |
| 4 | decomposition | 422 for `erbs`, `dirint`, null, 1; absent from `/openapi.json`; `python -m meteoman openapi` equals the committed `schemas/openapi.json` | pass |
| 5 | Host | localhost, localhost:8000, LOCALHOST:1, 127.0.0.1:9999 = 200; evil.example(:8000), localhost.evil.example, 127.0.0.1.evil.example, 10.0.0.5 = 400; also 400 on /api/config, /openapi.json, /api/jobs/<id>; `allowed_hosts_for` for a LAN IP, a name, `::` and `0.0.0.0` (2 warnings) | pass |
| 6 | OWNER_GUIDE | host rule present (line 50); read by hand | pass |

Full suite (TMPDIR in ~/scratch because the sandbox /tmp is full): **2650 passed, 11 skipped, 0 warnings** (developer's 2619 + my 31). `ruff check`, `ruff format --check`, `check_licenses.py` clean. A first run with the default /tmp had 118 `OSError: No space left on device` errors: sandbox tmpfs full, not a code defect.

Commands: `uv sync --locked`; `uv run pytest -q tests/unit/api/test_api_tester_r1.py`; `TMPDIR=~/scratch/... uv run pytest -q`.

## Real server (`python -m meteoman serve`, fake sources, localhost)
A sitecustomize (outside the repo) made `SourceRegistry.from_settings` raise inside the worker.
- KeyError job: `error` = `'KeyError: internal error (details are in the server log)'`; server log holds the traceback.
- `FileNotFoundError` on `/Volumes/Samsung USB/secret/x.parquet`: `error` = `'FileNotFoundError: internal error (...)'`; no path; path is in the server log.
- RequestError: `error` = `'verbatim: period has 7 gaps, try again'` (verbatim).
- Hosts on a default server: `localhost:8000` 200, `127.0.0.1` 200, `evil.example` 400, `[::1]:8000` 400, `0.0.0.0:8000` 400. With `--host 127.0.0.1` the same. With `--host 0.0.0.0`: all 200 and the warning "the Host header is not checked, so DNS rebinding is not blocked" in the log.
- Point mode against today's real clock: period end today-120d = 202, today-119d = 422 "...(2026-08-12): NASA POWER solar data lag about 120 days".
- `options.decomposition` = 422 `extra_forbidden`.
- Not exercised on the real server: station mode (the fake server has no station catalog: 503 "the station catalog is not available"). Station mode is covered by the TestClient cases above.

## Exact-head CI
Run 48501455571 (workflow `ci`) at head ad78df9c70be4b4df55af2769834e30aa8ffe486: job `ci` conclusion `success`, status `completed`. Checked later (cleanup 5, card t_3a9e772a) with `gh run view 48501455571`; the head is the one this report tested, and its merge into main is c6af36b.

## Criteria coverage
Items 1-6 each have at least one case; none uncovered.

## Notes on the handoff
- Minor, non-blocking: `serve --host ::1` adds nothing (`allowed_hosts_for("::1") == []`), but `localhost`/`127.0.0.1` are the only defaults, so a browser Host of `[::1]:port` gets 400 (the guide says loopback is accepted). Use `localhost` or `127.0.0.1`.
- No other handoff step was unclear or wrong.
