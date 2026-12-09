import logging
import time

import _jobs_dummy_products as dummy
import pytest

from meteoman.core.config import Settings
from meteoman.jobs.runner import CRASH_MESSAGE, JobRunner
from meteoman.jobs.store import JobState, JobStore

PRODUCTS = {
    "instant": dummy.instant,
    "gated": dummy.gated,
    "raises": dummy.raises,
    "hard_exit": dummy.hard_exit,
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


@pytest.fixture
def runner(tmp_path):
    store = JobStore(tmp_path / "jobs", retention_days=7)
    r = JobRunner(store, PRODUCTS, max_workers=1)
    r.start()
    yield r
    r.shutdown()


def test_queued_running_succeeded_with_monotonic_progress(runner, tmp_path):
    store = runner.store
    gate = tmp_path / "gate"
    gate.mkdir()
    first = runner.submit("gated", {"gate_dir": str(gate)})
    second = runner.submit("gated", {"gate_dir": str(gate)})

    wait_state(store, first, JobState.RUNNING)
    assert store.get(second).state is JobState.QUEUED  # one worker: still waiting
    seen = []
    for i, expected in enumerate((0.25, 0.5, 0.75)):
        (gate / f"go{i}").write_text("")
        job = wait_for(lambda e=expected: (j := store.get(first)).progress >= e and j)
        assert job.state is JobState.RUNNING
        seen.append(job.progress)
    assert seen == sorted(seen) and seen == [0.25, 0.5, 0.75]
    assert store.get(first).stage == "step3"

    (gate / "go3").write_text("")
    done = wait_state(store, first, JobState.SUCCEEDED)
    assert done.progress == 1.0 and done.error is None
    assert done.started and done.finished and done.expires

    # the second job now gets the worker (gates are already open) and finishes
    wait_state(store, second, JobState.SUCCEEDED)


def test_output_and_warnings_from_the_worker(runner):
    jid = runner.submit("instant", {})
    job = wait_state(runner.store, jid, JobState.SUCCEEDED)
    assert (runner.store.job_dir(jid) / "out.txt").read_text() == "hello"
    assert job.warnings == [{"code": "DUMMY", "message": "a warning"}]


def test_exception_fails_with_message_and_no_traceback_leak(runner, caplog):
    with caplog.at_level(logging.ERROR, logger="meteoman.jobs.runner"):
        jid = runner.submit("raises", {})
        job = wait_state(runner.store, jid, JobState.FAILED)
        wait_for(lambda: "Traceback" in caplog.text)
    assert job.error == "bad input: lat out of range"
    for leak in ("Traceback", "File ", "raise ", ".py", "ValueError"):
        assert leak not in job.error
    # the traceback is logged server-side
    assert "ValueError: bad input: lat out of range" in caplog.text
    assert jid in caplog.text


def test_worker_crash_fails_job_and_pool_recovers(runner):
    jid = runner.submit("hard_exit", {})
    job = wait_state(runner.store, jid, JobState.FAILED)
    assert job.error == CRASH_MESSAGE
    # the pool was rebuilt: later jobs still run
    ok = runner.submit("instant", {})
    wait_state(runner.store, ok, JobState.SUCCEEDED)


def test_unknown_product_rejected_before_storing(runner):
    with pytest.raises(KeyError):
        runner.submit("nope", {})
    assert runner.store.list() == []


def test_submit_requires_start(tmp_path):
    r = JobRunner(JobStore(tmp_path / "jobs"), PRODUCTS)
    with pytest.raises(RuntimeError):
        r.submit("instant", {})


def test_restart_recovery_marks_running_failed_interrupted(tmp_path):
    jobs = tmp_path / "jobs"
    old = JobStore(jobs)  # "previous process"
    running = old.create("instant", {})
    old.mark_running(running.id)
    finished = old.create("instant", {})
    old.mark_running(finished.id)
    old.mark_succeeded(finished.id)

    r = JobRunner(JobStore(jobs), PRODUCTS)
    r.start()
    try:
        job = r.store.get(running.id)
        assert job.state is JobState.FAILED and job.error == "interrupted"
        assert r.store.get(finished.id).state is JobState.SUCCEEDED
    finally:
        r.shutdown()


def test_restart_runs_jobs_left_queued(tmp_path):
    jobs = tmp_path / "jobs"
    queued = JobStore(jobs).create("instant", {})
    r = JobRunner(JobStore(jobs), PRODUCTS)
    r.start()
    try:
        wait_state(r.store, queued.id, JobState.SUCCEEDED)
    finally:
        r.shutdown()


def test_startup_runs_retention(tmp_path):
    from datetime import UTC, datetime, timedelta

    jobs = tmp_path / "jobs"
    store = JobStore(jobs)
    job = store.create("instant", {})
    store.mark_running(job.id)
    store.mark_succeeded(job.id, now=datetime.now(UTC) - timedelta(days=30))
    store.job_dir(job.id).mkdir()
    r = JobRunner(JobStore(jobs), PRODUCTS)
    r.start()
    try:
        wait_state(r.store, job.id, JobState.EXPIRED)
        assert not store.job_dir(job.id).exists()
    finally:
        r.shutdown()


def test_from_settings_uses_jobs_dir_and_retention(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    s = Settings.from_env({"METEOMAN_DATA_DIR": str(data), "METEOMAN_RETENTION_DAYS": "3"})
    r = JobRunner.from_settings(s, PRODUCTS)
    assert r.store.jobs_dir == data / "jobs"
    assert r.store.retention_days == 3
    assert (data / "jobs" / "jobs.sqlite").is_file()


def test_running_is_committed_before_the_product_starts(tmp_path):
    store = JobStore(tmp_path / "jobs", retention_days=7)
    r = JobRunner(store, {"observe": dummy.observe_state}, max_workers=4)
    r.start()
    try:
        ids = [r.submit("observe", {}) for _ in range(24)]
        for jid in ids:
            wait_state(store, jid, JobState.SUCCEEDED, JobState.FAILED)
        for jid in ids:
            job = store.get(jid)
            assert job.state is JobState.SUCCEEDED
            assert (store.job_dir(jid) / "seen.txt").read_text() == "running|True"
            assert job.started < job.finished
    finally:
        r.shutdown()


def test_dispatch_failure_fails_only_that_job(tmp_path):
    store = JobStore(tmp_path / "jobs", retention_days=7)
    bad = store.create("instant", {})
    good = store.create("instant", {})
    store.job_dir(bad.id).write_text("not a directory")  # mkdir will fail
    r = JobRunner(store, PRODUCTS, max_workers=1)
    r.start()  # must not raise
    try:
        failed = wait_state(store, bad.id, JobState.FAILED)
        assert failed.error == "could not prepare job directory"
        assert wait_state(store, good.id, JobState.SUCCEEDED, JobState.FAILED).state is (
            JobState.SUCCEEDED
        )
    finally:
        r.shutdown()


def test_submit_does_not_strand_a_queued_row(tmp_path, monkeypatch):
    store = JobStore(tmp_path / "jobs", retention_days=7)
    r = JobRunner(store, PRODUCTS, max_workers=1)
    r.start()
    try:
        monkeypatch.setattr(r.store, "job_dir", lambda jid: tmp_path / "missing" / jid)
        jid = r.submit("instant", {})
        job = store.get(jid)
        assert job.state is JobState.FAILED
        assert job.error == "could not prepare job directory"
        assert not store.list(JobState.QUEUED)
    finally:
        r.shutdown()


def test_failed_start_unwinds_so_start_can_retry(tmp_path, monkeypatch):
    store = JobStore(tmp_path / "jobs", retention_days=7)
    r = JobRunner(store, PRODUCTS, max_workers=1)
    monkeypatch.setattr(store, "list", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        r.start()
    assert r._gen is None and r._retention is None
    monkeypatch.undo()
    r.start()
    try:
        jid = r.submit("instant", {})
        assert wait_state(store, jid, JobState.SUCCEEDED, JobState.FAILED).state is (
            JobState.SUCCEEDED
        )
    finally:
        r.shutdown()
