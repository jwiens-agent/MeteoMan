"""T25 follow-ups (a)-(b) and the public error policy (PLAN T26)."""

import logging
import threading
import time

import _jobs_dummy_products as dummy
import pytest

from meteoman.jobs.runner import STOPPED_MESSAGE, JobRunner, public_error
from meteoman.jobs.store import JobState, JobStore

PRODUCTS = {
    "instant": dummy.instant,
    "gated": dummy.gated,
    "wrapped": dummy.wrapped_diagnostic,
}


def wait_for(predicate, timeout=30.0):
    deadline = time.monotonic() + timeout
    while True:
        value = predicate()
        if value:
            return value
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.02)


def wait_state(store, job_id, *states):
    return wait_for(lambda: (j := store.get(job_id)).state in states and j)


# --- public error policy --------------------------------------------------------------------


def test_public_error_passes_a_plain_message_and_caps_it():
    assert public_error("  period end 2020-01-01 is before start  ") == (
        "period end 2020-01-01 is before start"
    )
    assert len(public_error("x" * 5000)) == 500
    assert public_error("", "KeyError") == "KeyError"
    assert public_error(None) == "Error"


@pytest.mark.parametrize(
    "message",
    [
        'Traceback (most recent call last):\n  File "/a/b.py", line 1, in <module>\nKeyError: 1',
        'wrapped: boom\n  File "/srv/x.py", line 12, in run\n    raise X',
    ],
)
def test_public_error_replaces_a_stack_dump_with_a_short_summary(message):
    out = public_error(message, "RuntimeError")
    assert out == "RuntimeError: internal error (details are in the server log)"


def test_wrapped_diagnostic_never_reaches_the_public_error(tmp_path, caplog):
    store = JobStore(tmp_path / "jobs", retention_days=7)
    r = JobRunner(store, PRODUCTS, max_workers=1)
    r.start()
    try:
        with caplog.at_level(logging.ERROR, logger="meteoman.jobs.runner"):
            jid = r.submit("wrapped", {})
            job = wait_state(store, jid, JobState.FAILED)
            wait_for(lambda: "secret_module.py" in caplog.text)
    finally:
        r.shutdown()
    assert job.error == "RuntimeError: internal error (details are in the server log)"
    for leak in ("Traceback", "File ", "secret_module", ".py", "boom", "inner"):
        assert leak not in job.error
    assert "secret_module.py" in caplog.text  # the raw diagnostic is logged server-side


# --- follow-up (a): an aborted start waits for work that already began -------------------------


def test_aborted_start_waits_for_a_product_that_already_began(tmp_path):
    gate = tmp_path / "gate"
    gate.mkdir()
    store = JobStore(tmp_path / "jobs", retention_days=7)
    first = store.create("gated", {"gate_dir": str(gate)})
    second = store.create("instant", {})
    r = JobRunner(store, PRODUCTS, max_workers=1)
    real = r._dispatch

    def open_gates():
        for name in ("go0", "go1", "go2", "go3"):
            (gate / name).write_text("")

    def dispatch(job_id):
        if job_id == first.id:
            real(job_id)
            wait_state(store, first.id, JobState.RUNNING)  # the product has begun
            threading.Timer(0.5, open_gates).start()
            return
        raise RuntimeError("replay aborted")

    r._dispatch = dispatch
    with pytest.raises(RuntimeError, match="replay aborted"):
        r.start()
    # start() returned (raised) only after the running product finished: it is not left
    # `running` and nothing marks it interrupted.
    job = store.get(first.id)
    assert job.state is JobState.SUCCEEDED and job.error is None
    assert r._gen is None and r._retention is None

    r._dispatch = real
    r.start()  # a later start works and replays the job that never ran
    try:
        assert wait_state(store, second.id, JobState.SUCCEEDED, JobState.FAILED).state is (
            JobState.SUCCEEDED
        )
        assert store.get(first.id).state is JobState.SUCCEEDED
    finally:
        r.shutdown()


def test_next_start_waits_for_a_detached_generation_that_is_still_closing(tmp_path):
    store = JobStore(tmp_path / "jobs", retention_days=7)
    r = JobRunner(store, PRODUCTS, max_workers=1)
    r.start()
    with r._lock:
        gen = r._unwind()
    assert gen is not None
    gen.dispatched = True  # pretend work was handed to it
    with r._lock:
        r._detached.append(gen)
    done = threading.Event()
    threading.Thread(target=lambda: (r.start(), done.set()), daemon=True).start()
    assert not done.wait(0.5)  # blocked: the detached generation has not finished closing
    gen.close(True)
    assert done.wait(30)
    r.shutdown()


# --- follow-up (b): shutdown between the insert and the handoff --------------------------------


def test_job_inserted_just_before_shutdown_is_failed_not_stranded(tmp_path):
    store = JobStore(tmp_path / "jobs", retention_days=7)
    r = JobRunner(store, PRODUCTS, max_workers=1)
    r.start()
    inserted, resume = threading.Event(), threading.Event()
    real_create = store.create

    def create(*args, **kwargs):
        job = real_create(*args, **kwargs)
        inserted.set()  # the row exists; submit() is paused before it hands the job over
        assert resume.wait(30)
        return job

    store.create = create
    result: list[str] = []
    t = threading.Thread(target=lambda: result.append(r.submit("instant", {})))
    t.start()
    assert inserted.wait(30)
    r.shutdown()
    resume.set()
    t.join(30)
    assert not t.is_alive()
    job = store.get(result[0])
    assert job.state is JobState.FAILED
    assert job.error == STOPPED_MESSAGE
    assert not store.list(JobState.QUEUED)
