# Test report: Cleanup 5 (T26 follow-ups), round 0

Developer head a7b8494. Tester file: `tests/unit/api/test_cleanup5_tester.py` (31 tests).

## Sandbox results (not CI)
Fresh `uv sync --locked`, TMPDIR under ~/scratch.

| Case | Result |
|---|---|
| m1 wrappers: amy/tmy with KeyError and ValueError give `<Type>: internal error ...`, no original text | pass (developer's file covers ddy, ddy_upload) |
| m2 `--host ::1` (real server): `[::1]` Host 200, `evil.example` 400 | pass |
| m2 `--host 127.0.0.2` (real): Host 127.0.0.2 200, Host 127.0.0.3 400 | pass |
| m2 `--host ::` (real, IPv6 available): evil Host 200, "DNS rebinding" warning logged | pass |
| m2 default: Host `[::1]:8774` 200, evil 400 | pass |
| m3: TEST_REPORT of t_d87fc259 names run 48501455571, ad78df9, success; `gh run view` confirms conclusion success, headSha ad78df9c70be4b4df55af2769834e30aa8ffe486 | pass |
| D2 Origin (real server): evil Origin POST /api/uploads 403 (0 files stored), POST /api/jobs 403; same-origin upload 200; no Origin upload 200; jobs same-origin and no Origin 422 (request validation, past the check); `Origin: null` and `localhost.evil.example` 403; GET with foreign Origin 200; bad Host + bad Origin 400 | pass |
| D2 Origin with `--host 127.0.0.2`: Origin 127.0.0.2 200, evil 403 | pass |
| D2 retention (real server): aged 2 d upload without job deleted at start; aged 2 d upload named by a queued job kept; 1 h upload kept | pass |
| Retention setting: default 24, `=6` works, `=0` raises SettingsError naming the variable; 7 h old deleted at 6 h | pass |
| Nit: OWNER_GUIDE host line names `::` with `0.0.0.0`; no diff in README, schemas, frontend, .github, pyproject, uv.lock | pass |

Commands: `uv run pytest -q tests/unit/api/test_cleanup5_tester.py` (31 passed); `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`: ruff clean, licenses OK, **2718 passed, 11 skipped, 7 deselected, 0 warnings** (4m34s). The real-server cases ran from a Python script using `http.client` against `python -m meteoman serve` (the sandbox denies shell commands that mention the download tool).

## Uncovered criteria
None. The "at most hourly" re-purge on upload is covered by the developer's `UPLOAD_PURGE_INTERVAL_S` test, not by me.

## Handoff notes
- Handoff case 5 says the kept-case needs a running job. In practice a queued job created in the store before the start was still queued after start, and its upload was kept, so the real-server check worked.
- The retention setting is in `core/config.py`, not `core/settings.py` (the card names a file that does not exist); fine.
- With `--host ::`/`0.0.0.0` the Origin check is also off (any Origin passes); this follows from `*` and is documented only implicitly.
- The hourly purge is triggered by an upload request, not a timer: an idle server purges only at start.

## Exact-head CI
Verdict: **FAIL** (separate from the sandbox results above, which are green).

- Developer head a7b8494, CI run 48506875740, job `ci`: **failure**. `FAILED tests/unit/api/test_cleanup5.py::test_every_product_has_a_wrapper_test - PermissionError: [Errno 13] Permission denied: '/nonexistent'`. The test calls `settings_for(Path("/nonexistent"))`, whose `root.mkdir(parents=True)` works as root in the sandbox (it even creates `/nonexistent`) but fails for the non-root CI user. 1 failed, 2686 passed.
- My head 8dcc73b (a7b8494 plus my test file and this report), CI run 48508792206, job `ci`: **cancelled** after 10m15s ("The job has exceeded the maximum execution time of 10m0s", tests at 73%). The runner was slower than usual (recent green runs took 8 to 9 min); the suite is close to the 10 min limit. `gh run rerun` is refused for this token, so no re-run was possible. The red test above would fail this run anyway.
- Fix needed: make `settings_for` in `test_cleanup5.py` not create the directory for that call (or use `tmp_path`), then re-check CI. Also keep an eye on the 10 min `timeout-minutes` (not mine to change).

## Round 2 (head 3ac66d9)

Sandbox (not CI): ruff, format, licenses clean; full suite 2718 passed, 11 skipped, 7 deselected in 4m44s. The api folder alone showed 3 intermittent multiprocessing ResourceTracker warnings once (the known one in test_api_tester_r1); the full run had 0 warnings.

Exact-head CI on 3ac66d9: run 48512356871, job `ci`: **failure after 10m16s**. No test failed; the job hit the 10 min limit with tests at 78% (the api folder alone took about 3 min of runner time). Third head in a row (48508792206, 48510680630, 48512356871) to time out. `gh run rerun` is refused for this token. Verdict: blocked on CI runner speed / the 10 min `timeout-minutes` (not mine to change).

## Round 3 (after T27 merged, CI uses pytest-xdist)

Sandbox (separate from CI): merged origin/main (799ca55) into chore/cleanup-5 with a merge commit; `uv sync --locked`; ruff check, format --check and check_licenses clean; `uv run pytest -n auto --dist loadfile`: 2718 passed, 11 skipped, 0 warnings in 5m21s. No test fails under xdist. The earlier real-server checks (::1, 127.0.0.2, ::, Origin 403/same-origin/no-Origin, retention) are unchanged.

Exact-head CI: see the card summary (recorded after the run on the final head).
