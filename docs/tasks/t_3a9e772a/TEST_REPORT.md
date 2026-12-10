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
(filled in after the push)
