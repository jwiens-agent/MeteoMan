import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from meteoman.jobs.retention import RetentionThread, purge_expired
from meteoman.jobs.store import JobState, JobStore

LONG_AGO = datetime.now(UTC) - timedelta(days=30)


@pytest.fixture
def jobs_dir(tmp_path):
    d = tmp_path / "data" / "jobs"
    d.parent.mkdir()
    return d


@pytest.fixture
def store(jobs_dir):
    return JobStore(jobs_dir, retention_days=7)


def _finished_job(store, *, when=LONG_AGO, fail=False):
    job = store.create("a", {})
    d = store.job_dir(job.id)
    d.mkdir()
    (d / "out.epw").write_text("data")
    (d / "sub").mkdir()
    (d / "sub" / "._out.epw").write_text("junk")
    store.mark_running(job.id)
    if fail:
        store.mark_failed(job.id, "x", now=when)
    else:
        store.mark_succeeded(job.id, now=when)
    return job


def test_expired_job_dir_deleted_and_marked(store, jobs_dir):
    job = _finished_job(store)
    assert purge_expired(store) == [job.id]
    assert not (jobs_dir / job.id).exists()
    assert store.get(job.id).state is JobState.EXPIRED
    assert (jobs_dir / "jobs.sqlite").is_file()


def test_failed_jobs_expire_too(store, jobs_dir):
    job = _finished_job(store, fail=True)
    assert purge_expired(store) == [job.id]
    assert not (jobs_dir / job.id).exists()


def test_unexpired_queued_and_running_are_kept(store, jobs_dir):
    fresh = _finished_job(store, when=datetime.now(UTC))
    queued = store.create("a", {})
    running = store.create("a", {})
    store.mark_running(running.id)
    for j in (queued, running):
        store.job_dir(j.id).mkdir()
    assert purge_expired(store) == []
    for j in (fresh, queued, running):
        assert (jobs_dir / j.id).is_dir()


def test_missing_directory_is_still_marked_expired(store):
    job = store.create("a", {})
    store.mark_running(job.id)
    store.mark_succeeded(job.id, now=LONG_AGO)
    assert purge_expired(store) == [job.id]
    assert store.get(job.id).state is JobState.EXPIRED


def test_retention_zero_days_expires_immediately(jobs_dir):
    store = JobStore(jobs_dir, retention_days=0)
    job = _finished_job(store, when=datetime.now(UTC) - timedelta(seconds=1))
    assert purge_expired(store) == [job.id]


def test_only_expired_job_dirs_are_touched(store, jobs_dir, tmp_path):
    """Nothing else under or beside the jobs dir may be deleted."""
    victim = _finished_job(store)
    keeper = _finished_job(store, when=datetime.now(UTC))
    stray_dir = jobs_dir / "not-a-job"  # unknown directory inside the jobs dir
    stray_dir.mkdir()
    (stray_dir / "f.txt").write_text("x")
    stray_file = jobs_dir / "notes.txt"
    stray_file.write_text("x")
    outside = tmp_path / "data" / "cache"  # sibling of the jobs dir
    outside.mkdir()
    (outside / "._junk").write_text("x")
    (outside / "keep.bin").write_text("x")
    appledouble = jobs_dir / f"._{victim.id}"  # macOS sidecar next to the job dir
    appledouble.write_text("x")

    assert purge_expired(store) == [victim.id]

    assert not (jobs_dir / victim.id).exists()
    assert (jobs_dir / keeper.id / "out.epw").is_file()
    assert (stray_dir / "f.txt").is_file() and stray_file.is_file()
    assert (outside / "keep.bin").is_file() and (outside / "._junk").is_file()
    assert appledouble.is_file()


@pytest.mark.parametrize("bad_id", ["../cache", "..", "", "/", "not-a-uuid", "A" * 36])
def test_unsafe_job_ids_never_delete_anything(store, jobs_dir, tmp_path, bad_id):
    outside = tmp_path / "data" / "cache"
    outside.mkdir()
    (outside / "._keep").write_text("x")
    # Simulate a corrupted row: an expired job whose id is a path.
    with store._conn() as c:
        c.execute(
            "INSERT INTO jobs (id, product, request, state, created, expires) "
            "VALUES (?, 'a', '{}', 'failed', '2000-01-01T00:00:00.000000Z', "
            "'2000-01-02T00:00:00.000000Z')",
            (bad_id,),
        )
    assert purge_expired(store) == []
    assert outside.is_dir() and (outside / "._keep").is_file()
    assert jobs_dir.is_dir() and (jobs_dir / "jobs.sqlite").is_file()
    assert (tmp_path / "data").is_dir()


def test_uppercase_uuid_is_refused(store, jobs_dir):
    uid = str(uuid.uuid4()).upper()
    (jobs_dir / uid).mkdir()
    with store._conn() as c:
        c.execute(
            "INSERT INTO jobs (id, product, request, state, created, expires) "
            "VALUES (?, 'a', '{}', 'failed', '2000-01-01T00:00:00.000000Z', "
            "'2000-01-02T00:00:00.000000Z')",
            (uid,),
        )
    assert purge_expired(store) == []
    assert (jobs_dir / uid).is_dir()


def test_symlinked_job_dir_is_unlinked_not_followed(store, jobs_dir, tmp_path):
    job = store.create("a", {})
    store.mark_running(job.id)
    store.mark_succeeded(job.id, now=LONG_AGO)
    target = tmp_path / "elsewhere"
    target.mkdir()
    (target / "keep.txt").write_text("x")
    try:
        (jobs_dir / job.id).symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not available")
    assert purge_expired(store) == [job.id]
    assert not (jobs_dir / job.id).exists()
    assert (target / "keep.txt").is_file()


def test_retention_thread_runs_at_start_and_repeats(store, jobs_dir):
    first = _finished_job(store)
    t = RetentionThread(store, interval=0.05)
    t.start()
    try:
        deadline = datetime.now() + timedelta(seconds=10)
        while store.get(first.id).state is not JobState.EXPIRED:
            assert datetime.now() < deadline
            threading.Event().wait(0.02)
        second = _finished_job(store)  # picked up by a later pass
        while store.get(second.id).state is not JobState.EXPIRED:
            assert datetime.now() < deadline
            threading.Event().wait(0.02)
    finally:
        t.stop()
    assert not (jobs_dir / second.id).exists()
