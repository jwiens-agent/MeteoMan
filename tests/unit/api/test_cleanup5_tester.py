"""Cleanup 5, tester's own cases: hosts, Origin check, upload retention, wrapper messages."""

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
from meteoman.api.app import DEFAULT_HOSTS, purge_stale_uploads
from meteoman.api.work import PUBLIC_INTERNAL, make_products, upload_path
from meteoman.core.config import Settings, SettingsError
from meteoman.jobs.runner import JobContext
from meteoman.jobs.store import JobStore

EPW = (Path(__file__).resolve().parents[2] / "fixtures" / "epw" / "tmyx_small.epw").read_bytes()
NOW = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.UTC)


def _settings(root: Path, **kw) -> Settings:
    root.mkdir(parents=True, exist_ok=True)
    return Settings(
        data_dir=root, cache_dir=root / "cache", jobs_dir=root / "jobs", fake_sources=True, **kw
    )


def _client(root: Path, hosts=(), **kw) -> TestClient:
    return TestClient(create_app(_settings(root), allowed_hosts=hosts, **kw))


def _post_upload(client, **headers):
    return client.post("/api/uploads", files={"file": ("a.epw", EPW)}, headers=headers)


def _age(path: Path, hours: float) -> None:
    t = (NOW - dt.timedelta(hours=hours)).timestamp()
    os.utime(path, (t, t))


# --- m1 -----------------------------------------------------------------------------------


@pytest.mark.parametrize("exc", [KeyError("secret_col"), ValueError("secret_col")])
@pytest.mark.parametrize(("product", "runner"), [("amy", "run_amy"), ("tmy", "run_tmy")])
def test_wrapper_message_is_fixed_for_any_exception_type(
    tmp_path, monkeypatch, product, runner, exc
):
    def boom(*_a, **_k):
        raise exc

    monkeypatch.setattr(work_mod, runner, boom)
    monkeypatch.setattr(work_mod.SourceRegistry, "from_settings", lambda _s: object())
    fn = make_products(_settings(tmp_path))[product]
    with pytest.raises(RuntimeError) as err:
        fn(JobContext("j", {"product": product}, tmp_path / "out", Queue()))
    assert str(err.value) == f"{type(exc).__name__}: {PUBLIC_INTERNAL}"
    assert "secret_col" not in str(err.value)


# --- m2 -----------------------------------------------------------------------------------


def test_default_hosts_include_ipv6_loopback(tmp_path):
    assert "[::1]" in DEFAULT_HOSTS
    r = _client(tmp_path).get("/api/health", headers={"Host": "[::1]:8000"})
    assert r.status_code == 200


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("::1", []),
        ("[::1]", []),
        ("127.0.0.1", []),
        ("localhost", []),
        ("127.0.0.2", ["127.0.0.2"]),
        ("fe80::1", ["[fe80::1]"]),
        ("0.0.0.0", ["*"]),  # noqa: S104
        ("::", ["*"]),
    ],
)
def test_allowed_hosts_for(host, expected):
    assert allowed_hosts_for(host) == expected


@pytest.mark.parametrize("host", ["::", "0.0.0.0"])  # noqa: S104
def test_wildcard_bind_warns(host, caplog):
    with caplog.at_level(logging.WARNING, logger="meteoman"):
        allowed_hosts_for(host)
    assert "DNS rebinding" in caplog.text


def test_secondary_loopback_accepted_only_when_passed(tmp_path):
    with_it = _client(tmp_path / "a", allowed_hosts_for("127.0.0.2"))
    without = _client(tmp_path / "b")
    assert with_it.get("/api/health", headers={"Host": "127.0.0.2:9"}).status_code == 200
    assert with_it.get("/api/health", headers={"Host": "127.0.0.3:9"}).status_code == 400
    assert without.get("/api/health", headers={"Host": "127.0.0.2:9"}).status_code == 400


def test_wildcard_app_accepts_any_host_and_origin(tmp_path):
    c = _client(tmp_path, allowed_hosts_for("::"))
    assert c.get("/api/health", headers={"Host": "evil.example"}).status_code == 200


# --- D2 Origin ----------------------------------------------------------------------------


def test_cross_origin_post_is_refused_and_stores_nothing(tmp_path):
    c = _client(tmp_path)
    assert _post_upload(c, Origin="http://evil.example").status_code == 403
    assert (
        c.post(
            "/api/jobs", json={"product": "x"}, headers={"Origin": "http://evil.example"}
        ).status_code
        == 403
    )
    assert not list((tmp_path / "uploads").glob("*"))


@pytest.mark.parametrize(
    "origin", ["null", "http://localhost.evil.example", "http://evil.example:8000", "garbage"]
)
def test_odd_origins_are_refused(tmp_path, origin):
    assert _post_upload(_client(tmp_path), Origin=origin).status_code == 403


@pytest.mark.parametrize(
    "origin",
    ["http://localhost:8000", "https://localhost", "http://LOCALHOST:1", "http://[::1]:5173"],
)
def test_same_host_origin_any_scheme_and_port_accepted(tmp_path, origin):
    assert _post_upload(_client(tmp_path), Origin=origin).status_code == 200


def test_no_origin_accepted_and_get_ignores_origin(tmp_path):
    c = _client(tmp_path)
    assert _post_upload(c).status_code == 200
    assert c.get("/api/health", headers={"Origin": "http://evil.example"}).status_code == 200


def test_origin_of_extra_allowed_host(tmp_path):
    c = _client(tmp_path, allowed_hosts_for("127.0.0.2"))
    assert _post_upload(c, Origin="http://127.0.0.2:8000").status_code == 200
    assert _post_upload(c, Origin="http://127.0.0.3:8000").status_code == 403


# --- D2 retention -------------------------------------------------------------------------


def test_purge_deletes_old_unreferenced_keeps_referenced_and_young(tmp_path):
    settings = _settings(tmp_path)
    store = JobStore(settings.jobs_dir)
    ids = {"old": "a" * 32, "ref": "b" * 32, "young": "c" * 32, "edge": "d" * 32}
    for name in ids.values():
        p = upload_path(settings, name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(EPW)
    _age(upload_path(settings, ids["old"]), 48)
    _age(upload_path(settings, ids["ref"]), 48)
    _age(upload_path(settings, ids["young"]), 1)
    _age(upload_path(settings, ids["edge"]), 23)
    store.create("ddy_upload", {"product": "ddy_upload", "upload_id": ids["ref"]})
    purge_stale_uploads(settings, store, NOW)
    assert not upload_path(settings, ids["old"]).exists()
    for k in ("ref", "young", "edge"):
        assert upload_path(settings, ids[k]).exists(), k


def test_app_start_purges_old_upload(tmp_path):
    settings = _settings(tmp_path)
    p = upload_path(settings, "e" * 32)
    p.parent.mkdir(parents=True)
    p.write_bytes(EPW)
    _age(p, 72)
    with TestClient(create_app(settings, now=lambda: NOW)):
        assert not p.exists()


def test_retention_setting_is_configurable_and_validated(tmp_path):
    base = {"METEOMAN_DATA_DIR": str(tmp_path)}
    assert (
        Settings.from_env({**base, "METEOMAN_UPLOAD_RETENTION_HOURS": "6"}).upload_retention_hours
        == 6
    )
    assert Settings.from_env(base).upload_retention_hours == 24
    with pytest.raises(SettingsError, match="METEOMAN_UPLOAD_RETENTION_HOURS"):
        Settings.from_env({**base, "METEOMAN_UPLOAD_RETENTION_HOURS": "0"})

    settings = _settings(tmp_path / "x", upload_retention_hours=6)
    p = upload_path(settings, "f" * 32)
    p.parent.mkdir(parents=True)
    p.write_bytes(EPW)
    _age(p, 7)
    assert purge_stale_uploads(settings, JobStore(settings.jobs_dir), NOW) == [p.name]
