"""Dummy product functions for the job tests (module level, so ``spawn`` can import them)."""

import os
import time
from pathlib import Path


def _wait_for(path: Path, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while not path.exists():
        if time.monotonic() > deadline:
            raise TimeoutError(f"gate {path} never opened")
        time.sleep(0.02)


def instant(ctx):
    (ctx.job_dir / "out.txt").write_text("hello")
    ctx.progress("work", 0.5)
    return [{"code": "DUMMY", "message": "a warning"}]


def gated(ctx):
    """Wait for ``<gate_dir>/go1..go3`` files, reporting progress after each (monotonic)."""
    gate = Path(ctx.request["gate_dir"])
    _wait_for(gate / "go0")
    for i, frac in enumerate((0.25, 0.5, 0.75), start=1):
        ctx.progress(f"step{i}", frac)
        _wait_for(gate / f"go{i}")
    return None


def raises(ctx):
    raise ValueError("bad input: lat out of range")


def hard_exit(ctx):
    os._exit(3)


def observe_state(ctx):
    """Record the state and ``started`` the store shows for this job, from inside the worker."""
    from meteoman.jobs.store import JobStore

    job = JobStore(ctx.job_dir.parent).get(ctx.job_id)
    (ctx.job_dir / "seen.txt").write_text(f"{job.state.value}|{job.started is not None}")


def wrapped_diagnostic(ctx):
    """An exception whose message wraps a stack dump (a diagnostic pasted into the text)."""
    raise RuntimeError(
        "step failed\n"
        "Traceback (most recent call last):\n"
        '  File "/srv/meteoman/secret_module.py", line 3, in f\n'
        "    boom()\n"
        "ValueError: inner"
    )
