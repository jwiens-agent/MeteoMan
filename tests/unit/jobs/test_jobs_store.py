from datetime import UTC, datetime, timedelta

import pytest

from meteoman.jobs.store import ERROR_MAX_CHARS, JobState, JobStore


@pytest.fixture
def store(tmp_path):
    return JobStore(tmp_path / "jobs", retention_days=7)


def test_create_and_get(store, tmp_path):
    job = store.create("tmy", {"a": 1})
    assert (tmp_path / "jobs" / "jobs.sqlite").is_file()
    got = store.get(job.id)
    assert got is not None
    assert got.state is JobState.QUEUED
    assert got.request == {"a": 1}
    assert got.product == "tmy"
    assert got.progress == 0 and got.error is None and got.warnings == []
    assert got.created is not None and got.created.tzinfo is not None
    assert got.started is None and got.finished is None and got.expires is None
    assert store.get("nope") is None


def test_happy_path_transitions(store):
    j = store.create("amy", {})
    assert store.mark_running(j.id)
    assert store.update_progress(j.id, "download", 0.4)
    assert store.mark_succeeded(j.id, [{"code": "W", "message": "m"}])
    done = store.get(j.id)
    assert done.state is JobState.SUCCEEDED
    assert done.progress == 1.0
    assert done.warnings == [{"code": "W", "message": "m"}]
    assert done.started and done.finished and done.expires
    assert done.expires - done.finished == timedelta(days=7)


def test_progress_is_monotonic_and_clamped(store):
    j = store.create("amy", {})
    store.mark_running(j.id)
    store.update_progress(j.id, "a", 0.6)
    store.update_progress(j.id, "b", 0.2)  # lower: stage updates, progress does not
    got = store.get(j.id)
    assert got.progress == 0.6 and got.stage == "b"
    store.update_progress(j.id, "c", 5)
    assert store.get(j.id).progress == 1.0


def test_late_messages_cannot_regress_a_job(store):
    j = store.create("amy", {})
    store.mark_running(j.id)
    store.mark_failed(j.id, "boom")
    assert not store.mark_running(j.id)
    assert not store.update_progress(j.id, "x", 0.9)
    assert not store.mark_succeeded(j.id)
    got = store.get(j.id)
    assert got.state is JobState.FAILED and got.error == "boom"


def test_error_is_capped_and_never_empty(store):
    j = store.create("amy", {})
    store.mark_failed(j.id, "x" * 5000)
    assert len(store.get(j.id).error) == ERROR_MAX_CHARS
    k = store.create("amy", {})
    store.mark_failed(k.id, "   ")
    assert store.get(k.id).error == "job failed"


def test_fail_interrupted_only_touches_running(store):
    q = store.create("a", {})
    r = store.create("a", {})
    s = store.create("a", {})
    store.mark_running(r.id)
    store.mark_running(s.id)
    store.mark_succeeded(s.id)
    assert store.fail_interrupted() == 1
    assert store.get(q.id).state is JobState.QUEUED
    assert store.get(r.id).state is JobState.FAILED
    assert store.get(r.id).error == "interrupted"
    assert store.get(s.id).state is JobState.SUCCEEDED


def test_due_for_expiry_and_expired_state(store):
    old = store.create("a", {})
    new = store.create("a", {})
    running = store.create("a", {})
    store.mark_running(old.id)
    store.mark_succeeded(old.id, now=datetime.now(UTC) - timedelta(days=8))
    store.mark_running(new.id)
    store.mark_succeeded(new.id)
    store.mark_running(running.id)
    due = [j.id for j in store.due_for_expiry()]
    assert due == [old.id]
    assert store.mark_expired(old.id)
    assert not store.mark_expired(running.id)
    assert store.get(old.id).state is JobState.EXPIRED
    assert store.due_for_expiry() == []


def test_list_by_state(store):
    a = store.create("a", {})
    store.create("a", {})
    store.mark_running(a.id)
    assert [j.id for j in store.list(JobState.RUNNING)] == [a.id]
    assert len(store.list()) == 2


def test_persists_across_instances(tmp_path):
    d = tmp_path / "jobs"
    jid = JobStore(d).create("a", {"k": "v"}).id
    assert JobStore(d).get(jid).request == {"k": "v"}


def test_store_does_not_create_parents(tmp_path):
    with pytest.raises(FileNotFoundError):
        JobStore(tmp_path / "missing" / "jobs")
