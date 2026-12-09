# T25 — Test report

PR #20, branch `feat/t25-jobs`, developer commit b0384ab. Tester tests: `tests/unit/jobs/test_jobs_tester.py` (11 cases).
Spawn harness: `docs/tasks/t_231bac5c/tester/run_spawn.py`.

## Sandbox results (fresh `uv sync --locked`)

Commands:
```
uv sync --locked
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest
uv run python docs/tasks/t_231bac5c/tester/run_spawn.py     # default start method forced to spawn
uv run pytest tests/unit/jobs -q                            # repeated 3x
```
* Lint, format, licence check: clean.
* Full suite with my tests: 1175 passed (developer's 1164 + 11).
* Jobs tests under forced `spawn` default: 46 passed. 3 further plain runs: 46 passed each, no flakes.
* No stray `multiprocessing.spawn` processes left afterwards.

| Case (test_jobs_tester.py) | Criterion | Result |
|---|---|---|
| test_spawn_start_method_is_used_and_available | spawn | PASS |
| test_full_lifecycle_progress_never_decreases (incl. repeated value, warnings, expires = finish + 7d, output file) | queued→running→succeeded, monotonic | PASS |
| test_exception_message_only_and_traceback_logged (also scans every DB cell) | failed, no traceback leak, traceback logged | PASS |
| test_empty_exception_message_still_gives_error | failed with non-empty error | PASS |
| test_crash_then_recovery_of_pool | crash → failed, next job runs | PASS |
| test_unknown_product_rejected | submit validation | PASS |
| test_restart_recovery_new_process_instance | running → failed: interrupted; succeeded untouched | PASS |
| test_store_persists_across_instances_and_uses_named_file | SQLite at jobs_dir/jobs.sqlite, uuid4 id | PASS |
| test_from_settings_uses_jobs_dir_env | Settings integration, retention days | PASS |
| test_startup_retention_leaves_everything_outside_jobs_dir | retention at startup; only expired job dir deleted; `._*` files, sibling cache dir, unknown dir, unexpired job survive | PASS |
| test_purge_is_idempotent_and_tolerates_missing_dir | retention robustness | PASS |

The developer's own tests cover the hourly repeat (`test_retention_thread_runs_at_start_and_repeats`), unsafe ids and symlinks; they passed.

## Acceptance criteria coverage
All four criteria (lifecycle with monotonic progress, failure without traceback leak, restart recovery, retention guard) are covered. Uncovered: none.

## Handoff notes
* Handoff was accurate and followable. It says `_CTX` is hard-coded to spawn, so a "forced spawn" run is the same as a normal run; the harness confirms it anyway.
* `JobStore` does not create `jobs_dir` itself (it raised on a missing directory); `JobRunner.from_settings` does via `ensure_dirs()`. Not a defect, but callers constructing `JobStore` directly must create the directory.
* Not tested: Windows, ExFAT.

## Exact-head CI
See the pull request checks (`ci` job) for the pushed head; the tester records the exact sha and conclusion in the Round 1 section.
