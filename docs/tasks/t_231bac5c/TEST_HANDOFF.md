# T25 — Test handoff

Branch `feat/t25-jobs`. Code: `src/meteoman/jobs/` (`store.py`, `runner.py`, `retention.py`).
Tests: `tests/unit/jobs/` (`test_jobs_store.py`, `test_jobs_retention.py`, `test_jobs_runner.py`,
helper `_jobs_dummy_products.py` holding the dummy product functions).

## Setup

```
cd <your checkout of feat/t25-jobs>
uv sync --locked
```

## Full gate (do not pin counts; all must pass, nothing skipped by T25 tests)

```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest
uv run pytest tests/unit/jobs -v
```

The runner always uses the `spawn` start method (hard-coded in `runner.py`, `_CTX`), so the
normal run already is a spawn run. To double-check, also run with
`uv run python -X dev -m pytest tests/unit/jobs -q` and, if you like, change `_CTX` locally —
not required. The dummy products are importable by the spawned child because spawn copies the
parent `sys.path`.

## Acceptance criteria → tests

| Criterion | Test(s) | Expected |
|---|---|---|
| queued → running → succeeded, monotonic progress | `test_jobs_runner.py::test_queued_running_succeeded_with_monotonic_progress` | job 2 stays `queued` while job 1 `running` (1 worker); progress observed 0.25, 0.5, 0.75 in order, then `succeeded`, progress 1.0, started/finished/expires set. `test_jobs_store.py::test_progress_is_monotonic_and_clamped` for the store guard. |
| exception → failed with message, no traceback in `error` | `test_exception_fails_with_message_and_no_traceback_leak` | `error == "bad input: lat out of range"`; none of `Traceback`, `File `, `.py`, `ValueError` in it; the traceback text is in the server log (caplog). |
| worker crash → failed | `test_worker_crash_fails_job_and_pool_recovers` | `error == "worker process terminated unexpectedly"`; a next job still succeeds. |
| restart recovery | `test_restart_recovery_marks_running_failed_interrupted`, `test_restart_runs_jobs_left_queued`; store: `test_fail_interrupted_only_touches_running` | previous-process `running` → `failed`, `error == "interrupted"`; `succeeded` untouched; `queued` leftovers are run. |
| retention deletes only expired job dirs under the jobs dir | `test_jobs_retention.py` all | see below |
| retention runs at startup and repeatedly | `test_startup_runs_retention`, `test_retention_thread_runs_at_start_and_repeats` | expired job dir gone and state `expired`. |

Retention guards (`test_only_expired_job_dirs_are_touched`, `test_unsafe_job_ids_never_delete_anything`,
`test_uppercase_uuid_is_refused`, `test_symlinked_job_dir_is_unlinked_not_followed`): an unexpired
job dir, queued/running job dirs, an unknown directory and a file inside the jobs dir, a sibling
`cache/` dir with a `._junk` file outside the jobs dir, and a `._<uuid>` sidecar all survive. A
corrupted row with id `../cache`, `..`, empty, `/`, non-UUID or upper-case UUID deletes nothing.
A symlinked job dir is unlinked, its target untouched.

## Manual probes worth trying

* Make a job fail with a multi-line message: `error` is capped at 1000 chars (store test).
* Run the unit tests twice in a row and with `-p no:randomly`/`-x`: no leaked worker processes
  (`ps` shows no stray `python -c from multiprocessing.spawn` after the run).
* Kill the test run mid-way: only tmp dirs are used; the real jobs dir is never touched.

## Notes / limits

* No setting was missing in `core/config.py`: `jobs_dir`, `retention_days`, `max_workers` are used as is.
* When one worker process dies, every job pending in that pool also fails with the crash message
  (pool is rebuilt, later jobs run). This is `concurrent.futures` behaviour; documented in `runner.py`.
* `expires` is set when a job finishes (finish time + retention days). `METEOMAN_RETENTION_DAYS=0`
  expires finished jobs at the next retention pass.
* Added beyond the plan text: `queued` jobs left by a previous process are re-run at startup.

## Round 1 (architect fixes)

Setup: `uv sync --locked`. Full suite: `uv run pytest -q` (expected: 1179 passed on the developer's run; the jobs folder alone: `uv run pytest -q tests/unit/jobs` = 50 passed).

1. **`running` is durable before the product starts** — `test_running_is_committed_before_the_product_starts`: 24 jobs submitted at once, 4 workers; the dummy product reads the store from inside the worker. Expected: every job saw `running` with `started` set, ends `succeeded`, and `started < finished`. Repeat the jobs folder ≥ 5 times (spawn is always used). Criterion: no product result is written from `queued`.
2. **Dispatch failure is contained** — `test_dispatch_failure_fails_only_that_job`: two queued rows, a plain file at job 1's directory path. Expected: `start()` does not raise, job 1 `failed` with error `could not prepare job directory`, job 2 `succeeded`.
3. **`submit()` strands nothing** — `test_submit_does_not_strand_a_queued_row`: job dir cannot be created; expected id returned, job `failed` with the same message, no `queued` rows.
4. **Failed `start()` unwinds** — `test_failed_start_unwinds_so_start_can_retry`: store listing raises; expected the exception propagates, `_gen`/`_retention` are `None`, and a second `start()` works and runs a job.
5. Re-run the original acceptance cases (`test_jobs_*.py`). Retention no longer has the redundant `parent.resolve()` check; the UUID check and symlink handling are unchanged.
