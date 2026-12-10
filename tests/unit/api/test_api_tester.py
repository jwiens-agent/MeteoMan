"""Independent tester checks of the T26 HTTP API (TestClient, fake sources, no network)."""

import datetime as dt
import io
import time
import zipfile
from pathlib import Path

import _api_products as stand_in
import pytest
from _api_support import TestClient

from meteoman.__main__ import OPENAPI_PATH, render_openapi
from meteoman.api import create_app
from meteoman.core.config import Settings
from meteoman.jobs.runner import JobRunner
from meteoman.jobs.store import JobStore

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "epw"
NOW = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.UTC)
STATION = {"station_id": "USW00094846"}
KEY = "tester-sentinel-0f9e8d7c6b5a"
TERMINAL = ("succeeded", "failed", "expired")


def settings_for(root: Path, **kw) -> Settings:
    return Settings(
        data_dir=root,
        cache_dir=root / "cache",
        jobs_dir=root / "jobs",
        fake_sources=True,
        **kw,
    )


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    root = tmp_path_factory.mktemp("tester_api")
    with TestClient(create_app(settings_for(root), now=lambda: NOW)) as c:
        yield c


def wait_job(c, job_id, timeout=180.0):
    end = time.monotonic() + timeout
    while True:
        body = c.get(f"/api/jobs/{job_id}").json()
        if body["state"] in TERMINAL:
            return body
        assert time.monotonic() < end, body
        time.sleep(0.1)


def submit(c, **body):
    r = c.post("/api/jobs", json=body)
    assert r.status_code == 202, r.text
    return r.json()["job_id"]


def amy_body(**over):
    body = {
        "product": "amy",
        "location": STATION,
        "period": {"start": "2023-01-01", "end": "2023-01-07"},
    }
    body.update(over)
    return body


# --- config / secrets ------------------------------------------------------------------------


def test_config_with_key_set_never_exposes_the_key(tmp_path, monkeypatch):
    monkeypatch.setenv("CDSAPI_KEY", KEY)
    with TestClient(create_app(settings_for(tmp_path, cds_key=KEY), now=lambda: NOW)) as c:
        r = c.get("/api/config")
        health = c.get("/api/health")
        openapi = c.get("/openapi.json")
    assert r.status_code == 200
    assert r.json()["cds_configured"] is True
    for text in (r.text, health.text, openapi.text):
        assert KEY not in text


def test_config_without_key_reports_not_configured(tmp_path, monkeypatch):
    monkeypatch.delenv("CDSAPI_KEY", raising=False)
    with TestClient(create_app(settings_for(tmp_path, cds_key=None), now=lambda: NOW)) as c:
        assert c.get("/api/config").json()["cds_configured"] is False


# --- invalid requests ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {
            "product": "amy",
            "location": {"lat": 95, "lon": 10, "elevation_m": 0, "tz_offset_h": 0, "name": "x"},
            "period": {"start": "2023-01-01", "end": "2023-01-07"},
        },
        {"product": "tmy", "location": STATION, "period": {"start_year": 2020, "end_year": 2021}},
        {"product": "tmy", "location": STATION, "period": {"start_year": 1980, "end_year": 2021}},
        amy_body(period={"start": "2023-01-07", "end": "2023-01-01"}),
        amy_body(period={"start": "1980-01-01", "end": "2020-01-01"}),
        amy_body(location={"station_id": "ZZ000000000"}),
        {"product": "nonsense"},
        {"product": "ddy_upload"},
        {"product": "ddy_upload", "upload_id": "a" * 32},
    ],
)
def test_invalid_job_requests_are_422_and_create_no_job(client, body):
    before = (
        len(client.get("/api/jobs").json()) if client.get("/api/jobs").status_code == 200 else 0
    )
    r = client.post("/api/jobs", json=body)
    assert r.status_code == 422, r.text
    if client.get("/api/jobs").status_code == 200:
        assert len(client.get("/api/jobs").json()) == before


def test_station_query_with_lat_95_is_422(client):
    assert client.get("/api/stations/nearby?lat=95&lon=0&radius_km=50").status_code == 422


def test_period_after_available_data_is_422_with_a_clear_message(client):
    reanalysis = {
        "product": "amy",
        "location": {
            "lat": 41.98,
            "lon": -87.9,
            "elevation_m": 200.0,
            "tz_offset_h": -6.0,
            "name": "P",
        },
        "period": {"start": "2026-08-01", "end": "2026-12-09"},
    }
    r = client.post("/api/jobs", json=reanalysis)
    assert r.status_code == 422
    assert isinstance(r.json()["detail"], str) and r.json()["detail"]
    future = amy_body(period={"start": "2026-12-01", "end": "2026-12-20"})
    assert client.post("/api/jobs", json=future).status_code == 422


# --- uploads ---------------------------------------------------------------------------------


def test_upload_over_10_mb_is_413_and_exactly_10_mb_is_not(client):
    big = b"x" * (10 * 1024 * 1024 + 1)
    r = client.post("/api/uploads", files={"file": ("big.epw", big, "text/plain")})
    assert r.status_code == 413
    ok = client.post(
        "/api/uploads", files={"file": ("pad.epw", b"x" * (10 * 1024 * 1024), "text/plain")}
    )
    assert ok.status_code != 413  # content is junk, so a 422 is the right answer, not 413
    assert ok.status_code == 422


def test_every_malformed_fixture_is_422_with_string_detail(client):
    files = sorted((FIXTURES / "malformed").glob("*.epw"))
    assert files
    for f in files:
        r = client.post("/api/uploads", files={"file": (f.name, f.read_bytes(), "text/plain")})
        assert r.status_code == 422, f.name
        assert isinstance(r.json()["detail"], str), f.name


# --- end to end ------------------------------------------------------------------------------


def test_amy_job_runs_downloads_and_bundles(client):
    job = wait_job(client, submit(client, **amy_body()))
    assert job["state"] == "succeeded", job
    assert job["files"]
    names = []
    for f in job["files"]:
        name = f["name"] if isinstance(f, dict) else f
        names.append(name)
        r = client.get(f"/api/jobs/{job['job_id']}/files/{name}")
        assert r.status_code == 200 and r.content
    z = client.get(f"/api/jobs/{job['job_id']}/bundle.zip")
    assert z.status_code == 200
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        members = zf.namelist()
    assert "report.json" in members and "report.md" in members
    assert any(n.endswith(".epw") for n in members)


def test_tmy_job_and_ddy_upload_job_succeed(client):
    tmy = wait_job(
        client,
        submit(
            client, product="tmy", location=STATION, period={"start_year": 2020, "end_year": 2022}
        ),
    )
    assert tmy["state"] == "succeeded", tmy
    up = client.post(
        "/api/uploads",
        files={"file": ("t.epw", (FIXTURES / "tmyx_small.epw").read_bytes(), "text/plain")},
    )
    assert up.status_code == 200
    ddy = wait_job(client, submit(client, product="ddy_upload", upload_id=up.json()["upload_id"]))
    assert ddy["state"] == "succeeded", ddy


# --- RequestError job failures ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("product", "fn", "message"),
    [
        ("ddy", stand_in.enthalpy_range, stand_in.ENTHALPY),
        ("ddy", stand_in.sparse_month, stand_in.SPARSE),
        ("tmy", stand_in.too_few_years, stand_in.FEW_YEARS),
    ],
)
def test_request_error_fails_job_and_carries_message(tmp_path, product, fn, message):
    settings = settings_for(tmp_path)
    runner = JobRunner(JobStore(settings.jobs_dir, 7), {product: fn}, max_workers=1)
    body = {
        "product": product,
        "location": STATION,
        "period": {"start_year": 2020, "end_year": 2022},
    }
    with TestClient(create_app(settings, runner=runner, now=lambda: NOW)) as c:
        job = wait_job(c, submit(c, **body))
    assert job["state"] == "failed"
    assert job["error"] == message
    assert "Traceback" not in job["error"] and "\n" not in job["error"]


# --- traversal -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "%2e%2e%2fjobs.sqlite",
        "%2e%2e%2f%2e%2e%2fjobs.sqlite",
        "..%2fjobs.sqlite",
        "%2fetc%2fpasswd",
        "%252e%252e%252fjobs.sqlite",
        "..%5cjobs.sqlite",
        "%2e%2e",
        ".hidden",
        "a%2fb",
        "%00",
        "nope.epw",
    ],
)
def test_traversal_in_file_name_never_returns_content(client, name):
    job_id = submit(client, **amy_body())
    wait_job(client, job_id)
    r = client.get(f"/api/jobs/{job_id}/files/{name}")
    assert r.status_code in (404, 422), (name, r.status_code)
    assert b"SQLite format" not in r.content and b"root:" not in r.content


@pytest.mark.parametrize("job_id", ["%2e%2e", "..%2f..%2fetc", "%2fetc%2fpasswd", "..%5c"])
def test_traversal_in_job_id_is_not_found(client, job_id):
    for suffix in ("", "/bundle.zip", "/files/a.epw"):
        r = client.get(f"/api/jobs/{job_id}{suffix}")
        assert r.status_code in (404, 422)
        assert b"root:" not in r.content


# --- schema ----------------------------------------------------------------------------------


def test_committed_openapi_matches_the_app(tmp_path):
    app = create_app(settings_for(tmp_path), now=lambda: NOW)
    assert OPENAPI_PATH.read_text() == render_openapi(app.openapi())
