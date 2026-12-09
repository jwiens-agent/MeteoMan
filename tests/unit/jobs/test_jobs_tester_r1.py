"""Round 1 tester checks for T25: running recorded before the product, contained dispatch."""

import json
import multiprocessing
import time

import pytest

from meteoman.jobs.runner import DISPATCH_MESSAGE, JobRunner, _run_job
from meteoman.jobs.store import JobState, JobStore


def observe(ctx):
    """Fast no-op product: record what the store says about this job from inside the worker."""
    job = JobStore(ctx.job_dir.parent).get(ctx.job_id)
    (ctx.job_dir / "seen.json").write_text(
        json.dumps({"state": job.state.value, "started": job.started is not None})
    )


def observe_then_crash(ctx):
    import os

    job = JobStore(ctx.job_dir.parent).get(ctx.job_id)
    (ctx.job_dir / "seen.txt").write_text(job.state.value)
    os._exit(5)


def raises(ctx):
    raise ValueError("nope")


def noop(ctx):
    return None


PRODUCTS = {"observe": observe, "crash": observe_then_crash, "raise": raises, "noop": noop}


def wait_for(pred, timeout=60.0):
    end = time.monotonic() + timeout
    while True:
        v = pred()
        if v:
            return v
        assert time.monotonic() < end, "timed out"
        time.sleep(0.02)


def settled(store, jid):
    return wait_for(
        lambda: (j := store.get(jid)).state not in (JobState.QUEUED, JobState.RUNNING) and j
    )


@pytest.fixture
def jobs_dir(tmp_path):
    d = tmp_path / "jobs"
    d.mkdir()
    return d


def test_spawn_context_in_use():
    from meteoman.jobs import runner as mod

    assert mod._CTX.get_start_method() == "spawn"
    assert "spawn" in multiprocessing.get_all_start_methods()


@pytest.mark.parametrize("n", [24, 40])
def test_batch_every_job_is_running_before_product(jobs_dir, n):
    r = JobRunner(JobStore(jobs_dir), PRODUCTS, max_workers=4)
    r.start()
    try:
        ids = [r.submit("observe", {}) for _ in range(n)]
        for jid in ids:
            j = settled(r.store, jid)
            assert j.state is JobState.SUCCEEDED, j
            seen = json.loads((jobs_dir / jid / "seen.json").read_text())
            assert seen == {"state": "running", "started": True}
            assert j.started is not None and j.finished is not None
            assert j.started < j.finished
    finally:
        r.shutdown()


def test_crashing_product_was_running_and_ends_failed(jobs_dir):
    r = JobRunner(JobStore(jobs_dir), PRODUCTS, max_workers=1)
    r.start()
    try:
        jid = r.submit("crash", {})
        j = settled(r.store, jid)
        assert j.state is JobState.FAILED and j.error
        assert (jobs_dir / jid / "seen.txt").read_text() == "running"
        assert j.started is not None
        assert settled(r.store, r.submit("noop", {})).state is JobState.SUCCEEDED
    finally:
        r.shutdown()


def test_raising_product_failed_after_running(jobs_dir):
    r = JobRunner(JobStore(jobs_dir), PRODUCTS, max_workers=1)
    r.start()
    try:
        j = settled(r.store, r.submit("raise", {}))
        assert j.state is JobState.FAILED and j.error == "nope"
        assert j.started is not None
    finally:
        r.shutdown()


def test_run_job_skips_when_not_queued(jobs_dir):
    store = JobStore(jobs_dir)
    job = store.create("noop", {})
    store.mark_failed(job.id, "cancelled elsewhere")
    marker = jobs_dir / "ran.txt"

    def fn(ctx):
        marker.write_text("x")

    out = _run_job(fn, job.id, {}, str(jobs_dir / job.id), str(jobs_dir))
    assert out == ("skipped",)
    assert not marker.exists()
    assert store.get(job.id).state is JobState.FAILED


def test_run_job_marks_running_before_calling_fn(jobs_dir):
    store = JobStore(jobs_dir)
    job = store.create("noop", {})
    seen = []

    def fn(ctx):
        seen.append(store.get(ctx.job_id).state)

    out = _run_job(fn, job.id, {}, str(jobs_dir / job.id), str(jobs_dir))
    assert out[0] == "ok" and seen == [JobState.RUNNING]


def test_start_contains_bad_job_dir_and_continues(jobs_dir):
    store = JobStore(jobs_dir)
    j1 = store.create("noop", {})
    j2 = store.create("noop", {})
    (jobs_dir / j1.id).write_text("i am a file, not a directory")
    r = JobRunner(store, PRODUCTS, max_workers=1)
    r.start()  # must not raise
    try:
        a = store.get(j1.id)
        assert a.state is JobState.FAILED and a.error == DISPATCH_MESSAGE
        assert DISPATCH_MESSAGE == "could not prepare job directory"
        assert settled(store, j2.id).state is JobState.SUCCEEDED
    finally:
        r.shutdown()


def test_submit_does_not_strand_queued_row(jobs_dir, monkeypatch):
    store = JobStore(jobs_dir)
    r = JobRunner(store, PRODUCTS, max_workers=1)
    r.start()
    try:
        orig_create = store.create

        def create(*a, **k):
            job = orig_create(*a, **k)
            (jobs_dir / job.id).write_text("blocker")
            return job

        monkeypatch.setattr(store, "create", create)
        j = store.get(r.submit("noop", {}))
        assert j.state is JobState.FAILED and j.error == DISPATCH_MESSAGE
        assert store.list(JobState.QUEUED) == []
        monkeypatch.undo()
        assert settled(store, r.submit("noop", {})).state is JobState.SUCCEEDED
    finally:
        r.shutdown()


def test_failed_start_unwinds_and_retry_works(jobs_dir, monkeypatch):
    store = JobStore(jobs_dir)
    job = store.create("noop", {})
    r = JobRunner(store, PRODUCTS, max_workers=1)

    def boom(_jid):
        raise RuntimeError("fatal")

    monkeypatch.setattr(r, "_dispatch", boom)
    with pytest.raises(RuntimeError):
        r.start()
    assert r._gen is None and r._retention is None
    monkeypatch.undo()
    r.start()
    try:
        assert r._gen is not None
        assert settled(store, job.id).state is JobState.SUCCEEDED
    finally:
        r.shutdown()
