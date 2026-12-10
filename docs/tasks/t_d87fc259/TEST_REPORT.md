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
See the section appended below after the run.

## Criteria coverage
Every criterion in the card (traversal, 10 MB upload, lat 95, TMY 2 years, period after data, config without key, three RequestError failures, T25 (a)/(b), openapi) has at least one case. None are uncovered.

## Notes on the handoff
- The three RequestError tests use stand-in products that raise the real exception classes with the real message texts (also my tests, via the developer's `_api_products.py`). Fake data cannot trigger these, so the real product code paths to the API's error rendering are checked, but not the real raise sites. These are covered in the product cards.
- The handoff's "about 6 minutes" for the full suite was longer here (about 5 minutes of tests in total, but the original unchunked run exceeded 15 minutes with `/tmp` full). Not a code defect.
- Environment: my sandbox `/tmp` (512 MB tmpfs) was full of leftovers, so I pointed `TMPDIR` at ~/scratch for the suite.
- API validation errors from pydantic (e.g. lat 95) return a list `detail`; upload and data-latency errors return a string `detail`. The handoff only promised a string for uploads, so this matches.
