"""Cleanup 5: wrapper error messages, IPv6/loopback hosts, Origin check, upload retention."""

import datetime as dt
import logging
import os
from pathlib import Path
from queue import Queue

import pytest
from _api_support import TestClient

from meteoman.__main__ import allowed_hosts_for
from meteoman.api import create_app
from meteoman.api import work as work_mod
from meteoman.api.app import DEFAULT_HOSTS, UPLOAD_PURGE_INTERVAL_S, purge_stale_uploads
from meteoman.api.work import PUBLIC_INTERNAL, make_products, upload_path
from meteoman.core.config import Settings, SettingsError
from meteoman.jobs.runner import JobContext, JobRunner
from meteoman.jobs.store import JobStore

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "epw"
NOW = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.UTC)
INTERNAL = f"KeyError: {PUBLIC_INTERNAL}"
EVIL = {"Origin": "http://evil.example"}


def settings_for(root: Path, **kw) -> Settings:
    root.mkdir(parents=True, exist_ok=True)
    return Settings(
        data_dir=root, cache_dir=root / "cache", jobs_dir=root / "jobs", fake_sources=True, **kw
    )


# --- m1. one test per make_products() wrapper ------------------------------------------------


def _ctx(tmp_path: Path, request: dict) -> JobContext:
    return JobContext("job1", request, tmp_path / "out", Queue())


def _boom(*_a, **_k):
    raise KeyError("internal_column_name")


@pytest.mark.parametrize(
    ("product", "runner_name"), [("amy", "run_amy"), ("tmy", "run_tmy"), ("ddy", "run_ddy")]
)
def test_history_wrappers_hide_a_keyerror(tmp_path, monkeypatch, product, runner_name):
    monkeypatch.setattr(work_mod, runner_name, _boom)  # before make_products binds it
    monkeypatch.setattr(work_mod.SourceRegistry, "from_settings", lambda _s: object())
    fn = make_products(settings_for(tmp_path))[product]
    with pytest.raises(RuntimeError) as err:
        fn(_ctx(tmp_path, {"product": product}))
    assert str(err.value) == INTERNAL
    assert "internal_column_name" not in str(err.value)
    assert isinstance(err.value.__cause__, KeyError)  # the log keeps the original


def test_upload_wrapper_hides_a_keyerror(tmp_path, monkeypatch):
    settings = settings_for(tmp_path)
    upload_id = "a" * 32
    path = upload_path(settings, upload_id)
    path.parent.mkdir(parents=True)
    path.write_text("x")
    monkeypatch.setattr(work_mod, "run_ddy_upload", _boom)
    fn = make_products(settings)["ddy_upload"]
    with pytest.raises(RuntimeError) as err:
        fn(_ctx(tmp_path, {"product": "ddy_upload", "upload_id": upload_id}))
    assert str(err.value) == INTERNAL
    assert isinstance(err.value.__cause__, KeyError)


def test_every_product_has_a_wrapper_test():
    names = set(make_products(settings_for(Path("/nonexistent"))))
    assert names == {"amy", "tmy", "ddy", "ddy_upload"}


# --- m2. hosts -------------------------------------------------------------------------------


def host_status(app, host):
    with TestClient(app) as c:
        return c.get("/api/health", headers={"Host": host}).status_code


def test_default_hosts_hold_ipv6_loopback(tmp_path):
    assert "[::1]" in DEFAULT_HOSTS
    app = create_app(settings_for(tmp_path))
    assert host_status(app, "[::1]:8000") == 200
    assert host_status(app, "[::2]:8000") == 400


def test_serve_host_ipv6_loopback_adds_nothing():
    assert allowed_hosts_for("::1") == []
    assert allowed_hosts_for("[::1]") == []


def test_serve_host_secondary_loopback_is_accepted(tmp_path):
    assert allowed_hosts_for("127.0.0.2") == ["127.0.0.2"]
    app = create_app(settings_for(tmp_path), allowed_hosts=allowed_hosts_for("127.0.0.2"))
    assert host_status(app, "127.0.0.2:8000") == 200
    assert host_status(app, "127.0.0.3:8000") == 400


def test_serve_host_ipv6_address_is_bracketed(tmp_path):
    assert allowed_hosts_for("fd00::5") == ["[fd00::5]"]
    app = create_app(settings_for(tmp_path), allowed_hosts=allowed_hosts_for("fd00::5"))
    assert host_status(app, "[fd00::5]:8000") == 200
    assert host_status(app, "[fd00::6]:8000") == 400


@pytest.mark.parametrize("wild", ["::", "[::]", "0.0.0.0"])
def test_serve_host_wildcard_is_star_with_a_warning(caplog, wild):
    with caplog.at_level(logging.WARNING, logger="meteoman"):
        assert allowed_hosts_for(wild) == ["*"]
    assert "DNS rebinding" in caplog.text


# --- D2a. Origin check -----------------------------------------------------------------------


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(settings_for(tmp_path), now=lambda: NOW)) as c:
        yield c


def epw_files():
    return {"file": ("a.epw", (FIXTURES / "tmyx_small.epw").read_bytes(), "text/plain")}


@pytest.mark.parametrize(
    "origin",
    [
        "http://evil.example",
        "https://evil.example:8000",
        "http://localhost.evil.example",
        "http://127.0.0.1.evil.example",
        "null",
        "garbage",
        "http://[::2]:8000",
    ],
)
def test_cross_origin_posts_are_403(client, origin):
    headers = {"Origin": origin}
    assert client.post("/api/uploads", files=epw_files(), headers=headers).status_code == 403
    assert client.post("/api/jobs", json={"product": "x"}, headers=headers).status_code == 403
    assert not list((client.app.state.settings.data_dir / "uploads").glob("*"))


@pytest.mark.parametrize(
    "origin",
    [
        "http://localhost",
        "http://localhost:5173",
        "https://localhost:8000",
        "http://127.0.0.1:8000",
        "http://[::1]:8000",
        "http://LOCALHOST:8000",
    ],
)
def test_same_host_origins_are_accepted(client, origin):
    headers = {"Origin": origin}
    assert client.post("/api/uploads", files=epw_files(), headers=headers).status_code == 200
    # reaches validation (422), not the Origin check
    assert client.post("/api/jobs", json={"product": "x"}, headers=headers).status_code == 422


def test_post_without_origin_is_accepted(client):
    assert client.post("/api/uploads", files=epw_files()).status_code == 200
    assert client.post("/api/jobs", json={"product": "x"}).status_code == 422


def test_get_is_not_origin_checked(client):
    assert client.get("/api/health", headers=EVIL).status_code == 200


@pytest.mark.parametrize("method", ["put", "delete", "patch"])
def test_other_state_changing_methods_are_checked(client, method):
    assert getattr(client, method)("/api/jobs", headers=EVIL).status_code == 403
    # without the header the route's own answer (405) shows the check did not fire
    assert getattr(client, method)("/api/jobs").status_code == 405


def test_origin_must_match_serve_host_and_star_allows_any(tmp_path):
    named = create_app(settings_for(tmp_path), allowed_hosts=["box.lan"])
    anyhost = create_app(settings_for(tmp_path / "b"), allowed_hosts=["*"])
    body = {"product": "x"}
    with TestClient(named, base_url="http://box.lan") as c:
        ok = c.post("/api/jobs", json=body, headers={"Origin": "http://box.lan:80"})
        assert ok.status_code == 422
        assert c.post("/api/jobs", json=body, headers=EVIL).status_code == 403
    with TestClient(anyhost) as c:
        assert c.post("/api/jobs", json=body, headers=EVIL).status_code == 422


def test_bad_host_is_400_before_the_origin_check(client):
    headers = {"Host": "evil.example", **EVIL}
    assert client.post("/api/jobs", json={}, headers=headers).status_code == 400


# --- D2b. upload retention -------------------------------------------------------------------


def put_upload(settings, name, age_h, now=NOW):
    path = upload_path(settings, name * 32)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x")
    t = now.timestamp() - age_h * 3600
    os.utime(path, (t, t))
    return path


def test_setting_default_env_and_validation(tmp_path):
    assert settings_for(tmp_path).upload_retention_hours == 24
    env = {"METEOMAN_DATA_DIR": str(tmp_path), "METEOMAN_UPLOAD_RETENTION_HOURS": "48"}
    assert Settings.from_env(env).upload_retention_hours == 48
    for bad in ("0", "-1", "soon"):
        env["METEOMAN_UPLOAD_RETENTION_HOURS"] = bad
        with pytest.raises(SettingsError, match="METEOMAN_UPLOAD_RETENTION_HOURS"):
            Settings.from_env(env)


def test_purge_removes_old_unreferenced_and_keeps_young_and_referenced(tmp_path):
    settings = settings_for(tmp_path)
    store = JobStore(settings.jobs_dir, 7)
    old = put_upload(settings, "a", 25)
    young = put_upload(settings, "b", 23)
    queued = put_upload(settings, "c", 30)
    running = put_upload(settings, "d", 30)
    done = put_upload(settings, "e", 30)
    store.create("ddy_upload", {"product": "ddy_upload", "upload_id": "c" * 32})
    r = store.create("ddy_upload", {"product": "ddy_upload", "upload_id": "d" * 32})
    store.mark_running(r.id)
    d = store.create("ddy_upload", {"product": "ddy_upload", "upload_id": "e" * 32})
    store.mark_failed(d.id, "x")
    removed = purge_stale_uploads(settings, store, NOW)
    assert sorted(removed) == sorted([old.name, done.name])
    assert not old.exists() and not done.exists()
    assert young.exists() and queued.exists() and running.exists()


def test_purge_honours_the_setting_and_a_missing_folder(tmp_path):
    settings = settings_for(tmp_path, upload_retention_hours=2)
    store = JobStore(settings.jobs_dir, 7)
    assert purge_stale_uploads(settings, store, NOW) == []  # no uploads folder yet
    p = put_upload(settings, "a", 3)
    assert purge_stale_uploads(settings, store, NOW) == [p.name]


def test_server_start_purges_old_uploads(tmp_path):
    settings = settings_for(tmp_path)
    old = put_upload(settings, "a", 25)
    young = put_upload(settings, "b", 1)
    runner = JobRunner.from_settings(settings, make_products(settings))
    with TestClient(create_app(settings, runner=runner, now=lambda: NOW)):
        assert not old.exists()
        assert young.exists()


def test_purge_runs_at_most_hourly(tmp_path):
    settings = settings_for(tmp_path)
    clock = [NOW]
    app = create_app(settings, now=lambda: clock[0])
    with TestClient(app) as c:
        first = put_upload(settings, "a", 25)  # appears after the start-up purge
        c.post("/api/uploads", files=epw_files())  # within the hour: no purge
        assert first.exists()
        clock[0] = NOW + dt.timedelta(seconds=UPLOAD_PURGE_INTERVAL_S + 1)
        c.post("/api/uploads", files=epw_files())
        assert not first.exists()
