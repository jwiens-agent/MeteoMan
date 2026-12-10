"""Independent tester checks of T26 round 1 (error policy, start() abort, POWER bound, Host)."""

import datetime as dt
import logging
import time

import _api_products as stand_in
import pytest
from _api_support import TestClient

from meteoman.__main__ import allowed_hosts_for
from meteoman.api import create_app
from meteoman.api.work import PUBLIC_INTERNAL, _public
from meteoman.core.config import Settings
from meteoman.core.errors import DataDirMissing, SourceUnavailable
from meteoman.jobs.runner import JobRunner
from meteoman.jobs.store import JobStore
from meteoman.products.common import RequestError

STATION = {"station_id": "USW00094846"}
POINT = {"lat": 10.5, "lon": 20.5, "elevation_m": 5.0, "tz_offset_h": 1.0, "name": "P"}


def settings_for(root) -> Settings:
    return Settings(
        data_dir=root, cache_dir=root / "cache", jobs_dir=root / "jobs", fake_sources=True
    )


def raiser(exc):
    def go():
        raise exc

    return go


# --- 1. error policy at the wrapper (own inputs) -------------------------------------------


@pytest.mark.parametrize(
    "exc",
    [
        ValueError("bad column /home/alice/secret.csv"),
        PermissionError(13, "Permission denied", "/Users/bob/.cdsapirc"),
        ZeroDivisionError("division by zero"),
        OSError(28, "No space left on device", "/var/lib/meteoman/cache/x.parquet"),
    ],
)
def test_other_exceptions_are_reduced_and_chained(exc):
    with pytest.raises(RuntimeError) as info:
        _public(raiser(exc))
    text = str(info.value)
    assert text == f"{type(exc).__name__}: {PUBLIC_INTERNAL}"
    assert info.value.__cause__ is exc
    for leak in ("/home", "/Users", "/var", "secret", "column", "zero"):
        assert leak not in text


@pytest.mark.parametrize(
    "exc",
    [
        RequestError("period is too long: 3 years, the limit is 2"),
        SourceUnavailable("ERA5 is unavailable (HTTP 503); try later"),
        DataDirMissing("data dir /Volumes/X is not mounted"),
    ],
)
def test_user_messages_pass_through_the_same_object(exc):
    with pytest.raises(type(exc)) as info:
        _public(raiser(exc))
    assert info.value is exc


def test_internal_failure_traceback_reaches_the_log_not_the_status(tmp_path, caplog):
    settings = settings_for(tmp_path)
    runner = JobRunner(JobStore(settings.jobs_dir, 7), {"ddy": stand_in.guarded_oserror}, 1)
    body = {"product": "ddy", "location": STATION, "period": {"start_year": 2020, "end_year": 2022}}
    with caplog.at_level(logging.ERROR):
        with TestClient(create_app(settings, runner=runner)) as c:
            jid = c.post("/api/jobs", json=body).json()["job_id"]
            end = time.monotonic() + 60
            while (job := c.get(f"/api/jobs/{jid}").json())["state"] not in ("failed",):
                assert time.monotonic() < end, job
                time.sleep(0.05)
    assert job["error"] == f"FileNotFoundError: {PUBLIC_INTERNAL}"
    assert "secret.parquet" in caplog.text
    assert "/Volumes" not in str(job) and "secret" not in str(job)


# --- 2. start() abort ----------------------------------------------------------------------


def test_abort_before_first_handoff_with_two_queued_jobs_closes_the_generation(tmp_path):
    store = JobStore(tmp_path / "jobs", retention_days=7)
    store.create("ddy", {})
    store.create("ddy", {})
    r = JobRunner(store, {"ddy": stand_in.sparse_month}, max_workers=1)
    gens = []

    def boom(job_id):
        gens.append(r._gen)
        raise RuntimeError("abort")

    r._dispatch = boom
    with pytest.raises(RuntimeError, match="abort"):
        r.start()
    (gen,) = gens  # failed on the first job; the second was never tried
    assert gen.closed.is_set()
    assert not gen._thread.is_alive()
    assert r._gen is None
    # and a later start works (nothing is left half-started)
    r._dispatch = lambda job_id: None
    r.start()
    r.shutdown()


# --- 3. POWER bound, pinned clocks ----------------------------------------------------------

LOCATIONS = [STATION, POINT]


def post_end(tmp_path, now, end, location):
    tmp_path.mkdir(parents=True, exist_ok=True)
    with TestClient(create_app(settings_for(tmp_path), now=lambda: now)) as c:
        return c.post(
            "/api/jobs",
            json={
                "product": "amy",
                "location": location,
                "period": {"start": "2020-01-01", "end": end},
            },
        )


@pytest.mark.parametrize("location", LOCATIONS, ids=["station", "point"])
@pytest.mark.parametrize(
    "now",
    [
        dt.datetime(2025, 3, 1, 0, 0, tzinfo=dt.UTC),
        dt.datetime(2024, 7, 31, 23, 59, tzinfo=dt.UTC),
        dt.datetime(2026, 12, 10, 1, 0, tzinfo=dt.timezone(dt.timedelta(hours=-5))),
    ],
)
def test_the_bound_follows_the_clock_in_utc(tmp_path, now, location):
    limit = now.astimezone(dt.UTC).date() - dt.timedelta(days=120)
    ok = post_end(tmp_path / "a", now, limit.isoformat(), location)
    assert ok.status_code == 202, ok.text
    over = post_end(tmp_path / "b", now, (limit + dt.timedelta(days=1)).isoformat(), location)
    assert over.status_code == 422
    assert "POWER" in over.json()["detail"]


def test_the_bound_moves_when_the_clock_moves(tmp_path):
    early = dt.datetime(2025, 1, 1, tzinfo=dt.UTC)
    late = early + dt.timedelta(days=30)
    day = (late.date() - dt.timedelta(days=120)).isoformat()
    assert post_end(tmp_path / "a", early, day, STATION).status_code == 422
    assert post_end(tmp_path / "b", late, day, STATION).status_code == 202


# --- 4. decomposition -----------------------------------------------------------------------


@pytest.mark.parametrize("value", ["erbs", "dirint", None, 1])
def test_decomposition_option_is_unknown_for_any_value(tmp_path, value):
    now = dt.datetime(2026, 12, 10, tzinfo=dt.UTC)
    body = {
        "product": "amy",
        "location": STATION,
        "period": {"start": "2023-01-01", "end": "2023-01-07"},
        "options": {"decomposition": value},
    }
    with TestClient(create_app(settings_for(tmp_path), now=lambda: now)) as c:
        r = c.post("/api/jobs", json=body)
        schema = c.get("/openapi.json").text
    assert r.status_code == 422
    assert "decomposition" not in schema


# --- 5. Host --------------------------------------------------------------------------------


def status(app, host):
    with TestClient(app, base_url="http://testserver") as c:
        return c.get("/api/health", headers={"Host": host}).status_code


@pytest.mark.parametrize(
    "host,code",
    [
        ("localhost", 200),
        ("localhost:8000", 200),
        ("LOCALHOST:1", 200),
        ("127.0.0.1:9999", 200),
        ("evil.example", 400),
        ("localhost.evil.example", 400),
        ("127.0.0.1.evil.example", 400),
        ("evil.example:8000", 400),
        ("10.0.0.5", 400),
    ],
)
def test_default_hosts(tmp_path, host, code):
    assert status(create_app(settings_for(tmp_path)), host) == code


def test_host_check_also_guards_the_api_routes_and_docs(tmp_path):
    app = create_app(settings_for(tmp_path))
    with TestClient(app, base_url="http://testserver") as c:
        for path in ("/api/config", "/openapi.json", "/api/jobs/" + "0" * 32):
            assert c.get(path, headers={"Host": "evil.example"}).status_code == 400


def test_serve_host_values(tmp_path, caplog):
    assert allowed_hosts_for("192.168.4.4") == ["192.168.4.4"]
    with caplog.at_level(logging.WARNING, logger="meteoman"):
        assert allowed_hosts_for("::") == ["*"]
        assert allowed_hosts_for("0.0.0.0") == ["*"]
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 2
    named = create_app(settings_for(tmp_path), allowed_hosts=allowed_hosts_for("box.lan"))
    assert status(named, "box.lan:8000") == 200
    assert status(named, "localhost") == 200
    assert status(named, "evil.example") == 400
