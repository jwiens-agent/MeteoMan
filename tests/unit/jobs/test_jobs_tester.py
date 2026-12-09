"""Independent tester checks for T25 (job store, runner, retention)."""

import logging
import multiprocessing
import sqlite3
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from meteoman.core.config import Settings
from meteoman.jobs.retention import purge_expired
from meteoman.jobs.runner import CRASH_MESSAGE, JobRunner
from meteoman.jobs.store import JobState, JobStore


def p_ok(ctx):
    for i, f in enumerate((0.1, 0.4, 0.4, 0.9)):  # repeated value on purpose
        ctx.progress(f"s{i}", f)
        time.sleep(0.05)
    (ctx.job_dir / "x.bin").write_bytes(b"1")
    return [{"code": "W1", "message": "careful"}]


def p_boom(ctx):
    raise RuntimeError("no weather data for 12,34")


def p_empty_msg(ctx):
    raise KeyError()


def p_exit(ctx):
    import os

    os._exit(9)


def p_slow(ctx):
    time.sleep(1.0)


PRODUCTS = {"ok": p_ok, "boom": p_boom, "empty": p_empty_msg, "exit": p_exit, "slow": p_slow}


def wait_for(pred, timeout=40.0):
    end = time.monotonic() + timeout
    while True:
        v = pred()
        if v:
            return v
        assert time.monotonic() < end, "timed out"
        time.sleep(0.02)


def done(store, jid):
    return wait_for(
        lambda: (j := store.get(jid)).state not in (JobState.QUEUED, JobState.RUNNING) and j
    )


@pytest.fixture
def runner(tmp_path):
    (tmp_path / "jobs").mkdir()
    r = JobRunner(JobStore(tmp_path / "jobs", 7), PRODUCTS, max_workers=1)
    r.start()
    yield r
    r.shutdown()


def test_spawn_start_method_is_used_and_available():
    assert "spawn" in multiprocessing.get_all_start_methods()
    from meteoman.jobs import runner as mod

    assert mod._CTX.get_start_method() == "spawn"


def test_full_lifecycle_progress_never_decreases(runner):
    store = runner.store
    seen = []
    jid = runner.submit("ok", {"a": 1})
    assert store.get(jid).state in (JobState.QUEUED, JobState.RUNNING)
    wait_for(
        lambda: (
            seen.append(store.get(jid).progress)
            or store.get(jid).state != JobState.RUNNING
            and store.get(jid).state != JobState.QUEUED
        )
    )
    job = store.get(jid)
    seen.append(job.progress)
    assert job.state is JobState.SUCCEEDED
    assert seen == sorted(seen)
    assert job.progress == 1.0
    assert job.warnings == [{"code": "W1", "message": "careful"}]
    assert job.request == {"a": 1}
    assert job.started and job.finished and job.created <= job.started <= job.finished
    assert job.expires == pytest.approx(job.finished + timedelta(days=7), abs=timedelta(seconds=2))
    assert (store.job_dir(jid) / "x.bin").exists()


def test_exception_message_only_and_traceback_logged(runner, caplog):
    with caplog.at_level(logging.ERROR):
        jid = runner.submit("boom", {})
        job = done(runner.store, jid)
    assert job.state is JobState.FAILED
    assert job.error == "no weather data for 12,34"
    for bad in ("Traceback", 'File "', "p_boom", "RuntimeError", "\n"):
        assert bad not in job.error
    assert any("Traceback" in r.getMessage() for r in caplog.records)
    # the DB row itself holds no traceback either
    con = sqlite3.connect(runner.store.jobs_dir / "jobs.sqlite")
    try:
        text = " ".join(str(c) for row in con.execute("select * from jobs") for c in row)
    finally:
        con.close()
    assert "Traceback" not in text


def test_empty_exception_message_still_gives_error(runner):
    job = done(runner.store, runner.submit("empty", {}))
    assert job.state is JobState.FAILED and job.error


def test_crash_then_recovery_of_pool(runner):
    job = done(runner.store, runner.submit("exit", {}))
    assert job.state is JobState.FAILED and job.error == CRASH_MESSAGE
    assert done(runner.store, runner.submit("ok", {})).state is JobState.SUCCEEDED


def test_unknown_product_rejected(runner):
    with pytest.raises(KeyError):
        runner.submit("nope", {})


def test_restart_recovery_new_process_instance(tmp_path):
    jobs = tmp_path / "jobs"
    store = JobStore(jobs, 7)
    run, ok = store.create("ok", {}), store.create("ok", {})
    store.mark_running(run.id)
    store.mark_running(ok.id)
    store.mark_succeeded(ok.id, [])
    fresh = JobRunner(JobStore(jobs, 7), PRODUCTS)
    fresh.start()
    try:
        j = fresh.store.get(run.id)
        assert j.state is JobState.FAILED and j.error == "interrupted"
        assert j.finished is not None
        assert fresh.store.get(ok.id).state is JobState.SUCCEEDED
    finally:
        fresh.shutdown()


def test_store_persists_across_instances_and_uses_named_file(tmp_path):
    s = JobStore(tmp_path / "jobs", 7)
    j = s.create("p", {"k": [1, 2]})
    uuid.UUID(j.id, version=4)
    assert (tmp_path / "jobs" / "jobs.sqlite").is_file()
    assert JobStore(tmp_path / "jobs", 7).get(j.id).request == {"k": [1, 2]}


def test_from_settings_uses_jobs_dir_env(tmp_path):
    jobs = tmp_path / "data" / "jobs"
    env = {
        "METEOMAN_JOBS_DIR": str(jobs),
        "METEOMAN_DATA_DIR": str(tmp_path / "data"),
        "METEOMAN_CACHE_DIR": str(tmp_path / "cache"),
        "METEOMAN_RETENTION_DAYS": "3",
    }
    (tmp_path / "data").mkdir()
    settings = Settings.from_env(env)
    r = JobRunner.from_settings(settings, PRODUCTS)
    r.start()
    try:
        jid = r.submit("ok", {})
        job = done(r.store, jid)
        assert job.state is JobState.SUCCEEDED
        assert (jobs / "jobs.sqlite").is_file()
        assert job.expires - job.finished == pytest.approx(
            timedelta(days=3), abs=timedelta(seconds=2)
        )
    finally:
        r.shutdown()


def test_startup_retention_leaves_everything_outside_jobs_dir(tmp_path):
    root = tmp_path / "data"
    jobs = root / "jobs"
    cache = root / "cache"
    for d in (jobs, cache):
        d.mkdir(parents=True)
    (cache / "._sidecar").write_text("x")
    (root / "._jobs").write_text("x")
    (root / "keep.txt").write_text("x")
    store = JobStore(jobs, 7)
    old = datetime.now(UTC) - timedelta(days=40)
    exp = store.create("ok", {})
    live = store.create("ok", {})
    store.job_dir(exp.id).mkdir()
    (store.job_dir(exp.id) / "._a").write_text("x")
    store.job_dir(live.id).mkdir()
    store.mark_running(exp.id, now=old)
    store.mark_succeeded(exp.id, [], now=old)
    stray = jobs / "not-a-job"
    stray.mkdir()
    (jobs / f"._{exp.id}").write_text("x")
    r = JobRunner(store, PRODUCTS)
    r.start()
    try:
        wait_for(lambda: store.get(exp.id).state is JobState.EXPIRED)
    finally:
        r.shutdown()
    assert not store.job_dir(exp.id).exists()
    assert store.job_dir(live.id).is_dir()
    assert stray.is_dir() and (jobs / f"._{exp.id}").exists()
    assert (cache / "._sidecar").exists() and (root / "._jobs").exists()
    assert (root / "keep.txt").exists() and (jobs / "jobs.sqlite").exists()
    assert store.get(live.id).state is not JobState.EXPIRED


def test_purge_is_idempotent_and_tolerates_missing_dir(tmp_path):
    store = JobStore(tmp_path / "jobs", 0)
    old = datetime.now(UTC) - timedelta(days=2)
    j = store.create("ok", {})
    store.mark_running(j.id, now=old)
    store.mark_succeeded(j.id, [], now=old)  # dir never created
    assert purge_expired(store) == [j.id]
    assert purge_expired(store) == []
    assert store.get(j.id).state is JobState.EXPIRED
