"""T26 round 1: error policy, POWER data bound, options schema and the Host check."""

import datetime as dt
import logging
import time

import _api_products as stand_in
import pytest
from _api_support import TestClient

from meteoman.__main__ import allowed_hosts_for
from meteoman.api import create_app
from meteoman.api.work import PUBLIC_INTERNAL
from meteoman.core.config import Settings
from meteoman.jobs.runner import JobRunner
from meteoman.jobs.store import JobStore

NOW = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.UTC)
STATION = {"station_id": "USW00094846"}
BODY = {"product": "ddy", "location": STATION, "period": {"start_year": 2020, "end_year": 2022}}


def settings_for(root) -> Settings:
    return Settings(
        data_dir=root, cache_dir=root / "cache", jobs_dir=root / "jobs", fake_sources=True
    )


def run_failing(tmp_path, fn):
    tmp_path.mkdir(parents=True, exist_ok=True)
    settings = settings_for(tmp_path)
    runner = JobRunner(JobStore(settings.jobs_dir, 7), {"ddy": fn}, max_workers=1)
    with TestClient(create_app(settings, runner=runner, now=lambda: NOW)) as c:
        jid = c.post("/api/jobs", json=BODY).json()["job_id"]
        deadline = time.monotonic() + 60
        while (job := c.get(f"/api/jobs/{jid}").json())["state"] not in ("failed", "succeeded"):
            assert time.monotonic() < deadline, job
            time.sleep(0.05)
    return job


# --- 1. error policy -------------------------------------------------------------------------


def test_an_unexpected_exception_is_reduced_to_its_type(tmp_path, caplog):
    with caplog.at_level(logging.ERROR, logger="meteoman.jobs.runner"):
        job = run_failing(tmp_path, stand_in.guarded_keyerror)
    assert job["state"] == "failed"
    assert job["error"] == "KeyError: internal error (details are in the server log)"
    assert PUBLIC_INTERNAL in job["error"] and "internal_column_name" not in job["error"]
    # the original traceback (the cause) is in the server log
    assert "KeyError: 'internal_column_name'" in caplog.text
    assert "Traceback" in caplog.text


def test_an_oserror_with_a_volumes_path_leaves_no_path_in_the_error(tmp_path, caplog):
    with caplog.at_level(logging.ERROR, logger="meteoman.jobs.runner"):
        job = run_failing(tmp_path, stand_in.guarded_oserror)
    assert job["error"] == "FileNotFoundError: internal error (details are in the server log)"
    for leak in ("/Volumes", "Samsung", "secret.parquet", "No such file"):
        assert leak not in job["error"]
    assert "secret.parquet" in caplog.text


@pytest.mark.parametrize(
    ("fn", "message"),
    [
        (stand_in.guarded_request_error, stand_in.SPARSE),
        (stand_in.guarded_source_unavailable, stand_in.SOURCE_DOWN),
    ],
)
def test_request_errors_and_meteoman_errors_pass_through_verbatim(tmp_path, fn, message):
    assert run_failing(tmp_path, fn)["error"] == message


# --- 2. start() abort ------------------------------------------------------------------------


def test_start_aborted_before_the_first_handoff_closes_its_generation(tmp_path):
    store = JobStore(tmp_path / "jobs", retention_days=7)
    store.create("ddy", {})
    r = JobRunner(store, {"ddy": stand_in.sparse_month}, max_workers=1)
    seen = []

    def dispatch(job_id):
        seen.append(r._gen)
        raise KeyboardInterrupt

    r._dispatch = dispatch
    with pytest.raises(KeyboardInterrupt):
        r.start()
    (gen,) = seen
    assert not gen.dispatched
    assert gen.closed.is_set()
    assert not gen._thread.is_alive()
    assert r._gen is None


# --- 3. POWER lag in both modes --------------------------------------------------------------


def post_period(client, end, **kw):
    body = {"product": "amy", "period": {"start": "2026-07-01", "end": end}, **kw}
    return client.post("/api/jobs", json=body)


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(settings_for(tmp_path), now=lambda: NOW)) as c:
        yield c


POINT = {"lat": 41.98, "lon": -87.9, "elevation_m": 200.0, "tz_offset_h": -6.0, "name": "Pt"}


@pytest.mark.parametrize("location", [{"location": STATION}, {"location": POINT}])
def test_both_modes_stop_at_the_power_lag(client, location):
    limit = (NOW - dt.timedelta(days=120)).date()
    inside = post_period(client, limit.isoformat(), **location)
    assert inside.status_code == 202, inside.text
    outside = post_period(client, (limit + dt.timedelta(days=1)).isoformat(), **location)
    assert outside.status_code == 422
    detail = outside.json()["detail"]
    assert "POWER" in detail and "120 days" in detail and limit.isoformat() in detail


def test_station_mode_inside_the_lag_window_is_rejected_at_119_days(client):
    end = (NOW - dt.timedelta(days=119)).date().isoformat()
    assert post_period(client, end, location=STATION).status_code == 422
    end = (NOW - dt.timedelta(days=120)).date().isoformat()
    assert post_period(client, end, location=STATION).status_code == 202


# --- 4. options.decomposition ----------------------------------------------------------------


def test_options_decomposition_is_rejected(client):
    r = client.post("/api/jobs", json={**BODY, "options": {"decomposition": "erbs"}})
    assert r.status_code == 422
    assert "decomposition" in r.text


# --- 5. Host check ---------------------------------------------------------------------------


def host_status(app, host):
    with TestClient(app, base_url="http://testserver") as c:
        return c.get("/api/health", headers={"Host": host}).status_code


def test_host_check_allows_local_names_and_refuses_others(tmp_path):
    app = create_app(settings_for(tmp_path))
    assert host_status(app, "localhost:8000") == 200
    assert host_status(app, "127.0.0.1") == 200
    assert host_status(app, "evil.example") == 400
    assert host_status(app, "evil.example:8000") == 400


def test_allowed_hosts_adds_a_name_and_star_allows_any(tmp_path):
    named = create_app(settings_for(tmp_path), allowed_hosts=["box.lan"])
    assert host_status(named, "box.lan:8000") == 200
    assert host_status(named, "evil.example") == 400
    (tmp_path / "b").mkdir()
    anyhost = create_app(settings_for(tmp_path / "b"), allowed_hosts=["*"])
    assert host_status(anyhost, "evil.example") == 200


def test_serve_host_rules(caplog):
    assert allowed_hosts_for("127.0.0.1") == []
    assert allowed_hosts_for("localhost") == []
    assert allowed_hosts_for("::1") == []
    assert allowed_hosts_for("192.168.1.5") == ["192.168.1.5"]
    assert allowed_hosts_for("box.lan") == ["box.lan"]
    with caplog.at_level(logging.WARNING, logger="meteoman"):
        assert allowed_hosts_for("0.0.0.0") == ["*"]
    assert "DNS rebinding" in caplog.text
