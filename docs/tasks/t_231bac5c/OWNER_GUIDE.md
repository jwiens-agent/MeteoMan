# T25 — Job store and runner (owner guide)

Kanban card: t_231bac5c

## What changed and why

MeteoMan needs to run long products (AMY/TMY/DDY) in the background and show progress (W2).
This adds the plumbing, with no HTTP yet (that is T26):

* **Job store** — a small SQLite file `jobs.sqlite` in the jobs directory. One row per job with
  state (`queued`, `running`, `succeeded`, `failed`, `expired`), stage, progress 0–1, error,
  warnings and UTC timestamps.
* **Runner** — runs each job in a separate worker process (so the server stays responsive).
  The worker reports progress back and the parent saves it. If a job raises, the job becomes
  `failed` with the plain message only; the traceback goes to the server log. If a worker
  process dies, the job fails with "worker process terminated unexpectedly". On start-up,
  jobs still marked `running` from the previous run become `failed: interrupted`.
* **Retention** — after `METEOMAN_RETENTION_DAYS` (default 7) a finished job's folder is deleted
  and the job marked `expired`. Runs at start-up and every hour. It will only ever delete a
  folder named exactly like a job id, directly inside the jobs directory.

Product functions are `fn(ctx)` taking a context with `request`, `job_dir` and
`ctx.progress(stage, fraction)`, and returning an optional list of `{code, message}` warnings.
They must be defined at module level (Windows/macOS "spawn" start method).

## Run it

```
uv sync --locked
uv run pytest tests/unit/jobs -v
```

Tests only use temporary directories, never your real jobs directory.

## Manual checks

1. `uv run pytest tests/unit/jobs -v` — everything passes in a few seconds.
2. Optional hands-on, in `uv run python`:
   ```python
   import tempfile, pathlib
   from meteoman.jobs import JobRunner, JobStore
   def demo(ctx):
       ctx.progress("working", 0.5)
       return None
   if __name__ == "__main__":
       d = pathlib.Path(tempfile.mkdtemp())
       r = JobRunner(JobStore(d), {"demo": demo}); r.start()
       jid = r.submit("demo", {}); import time; time.sleep(3)
       print(r.store.get(jid)); r.shutdown()
   ```
   (Save as a file and run it with `uv run python file.py` — spawn needs a real module.)
   Expected: `state=<JobState.SUCCEEDED...>`, `progress=1.0`.
3. Failure message: make `demo` raise `ValueError("bad")`: job is `failed`, `error='bad'`.

## Files to read, in order

1. `src/meteoman/jobs/store.py` — schema and guarded state transitions.
2. `src/meteoman/jobs/runner.py` — pool, progress queue, crash handling, restart recovery.
3. `src/meteoman/jobs/retention.py` — the deletion safety checks.
4. `tests/unit/jobs/test_jobs_runner.py`, `test_jobs_retention.py`, `test_jobs_store.py`.

## Known limits

* If one worker process crashes, jobs waiting in the same pool also fail (then the pool restarts).
* Queued jobs left by a previous process are run again on start-up (small addition to the plan).
* `expires` counts from when the job finishes.
* No setting was missing in `core/config.py`.
* Not tested: Windows itself (the code uses only the portable `spawn` start method); the real
  external drive (SQLite on ExFAT).

## Round 1 changes

* The worker process itself now marks a job `running` (committed to the database) before the product code starts, so a finished result is always written after a real `running` state. The old "started" message through the queue is gone; progress still uses the queue.
* If one job's folder cannot be created (or it cannot be handed to the pool), only that job fails, with the message "could not prepare job directory"; the rest carry on. A `start()` that fails halfway undoes itself so it can be called again: if a product had already begun by then, the undo waits for that product to finish (and a second `start()` waits too), so an aborted start never leaves a job running behind it. (Narrowed in T26, follow-up (c); before T26 this sentence did not cover work already begun.)
* (T26 follow-ups) (a) An aborted `start()` waits for any product that had already begun before it returns; the next `start()` waits as well. (b) A job whose row was inserted just before the runner was stopped is marked `failed` ("the server stopped before the job could start") instead of staying `queued`; jobs the stop cancels get the same message. (c) The sentence about `start()` above was narrowed to match (a). The `error` a client sees is the exception message with any stack dump replaced by "<ExcType>: internal error (details are in the server log)"; tracebacks are only logged.
* Check: `uv run pytest -q tests/unit/jobs` → 50 passed. Changed files: `src/meteoman/jobs/runner.py`, `retention.py`, and the new tests in `tests/unit/jobs/test_jobs_runner.py`.
