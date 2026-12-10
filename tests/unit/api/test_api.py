"""HTTP API (T26): every route through TestClient, with fake sources and no network."""

import datetime as dt
import io
import json
import time
import zipfile
from pathlib import Path

import _api_products as stand_in
import pytest
from _api_support import TestClient

from meteoman.__main__ import OPENAPI_PATH, render_openapi
from meteoman.api import create_app
from meteoman.api.schemas import JobRequest
from meteoman.core.config import Settings
from meteoman.jobs.runner import JobRunner
from meteoman.jobs.store import JobStore

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "epw"
NOW = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.UTC)
STATION = {"station_id": "USW00094846"}
POINT = {"lat": 41.98, "lon": -87.9, "elevation_m": 200.0, "tz_offset_h": -6.0, "name": "Pt"}
SECRET = "0123456789abcdef-secret-key"


def make_settings(root: Path, **kw) -> Settings:
    return Settings(
        data_dir=root,
        cache_dir=root / "cache",
        jobs_dir=root / "jobs",
        fake_sources=True,
        **kw,
    )


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    # one app per module: starting the runner costs a second, and these tests do not interfere
    root = tmp_path_factory.mktemp("api")
    app = create_app(make_settings(root), now=lambda: NOW, static_dir=root / "none")
    with TestClient(app) as c:
        yield c


def wait_job(client, job_id, timeout=120.0):
    deadline = time.monotonic() + timeout
    while True:
        body = client.get(f"/api/jobs/{job_id}").json()
        if body["state"] in ("succeeded", "failed", "expired"):
            return body
        assert time.monotonic() < deadline, body
        time.sleep(0.1)


def post_job(client, **body):
    r = client.post("/api/jobs", json=body)
    assert r.status_code == 202, r.text
    return r.json()["job_id"]


def upload_epw(client, name="tmyx_small.epw"):
    data = (FIXTURES / name).read_bytes()
    return client.post("/api/uploads", files={"file": (name, data, "text/plain")})


# --- meta ------------------------------------------------------------------------------------


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_config_has_tiles_defaults_sources_and_never_the_key(tmp_path, monkeypatch):
    monkeypatch.setenv("CDSAPI_KEY", SECRET)
    settings = make_settings(tmp_path, cds_key=SECRET)
    with TestClient(create_app(settings, now=lambda: NOW)) as c:
        r = c.get("/api/config")
    assert r.status_code == 200
    body = r.json()
    assert SECRET not in r.text and "CDSAPI_KEY" not in r.text and "cds_key" not in r.text
    assert body["cds_configured"] is True
    assert body["tile_url"] == settings.tile_url
    assert body["defaults"]["short_gap_hours"] == 6
    assert body["defaults"]["cooling_percentiles"] == [0.4, 1.0, 2.0]
    assert abs(sum(body["defaults"]["tmy_weights"].values()) - 1.0) < 1e-9
    assert body["limits"]["upload_max_bytes"] == 10 * 1024 * 1024
    assert {s["role"] for s in body["sources"]} == {"station", "reanalysis", "solar"}


def test_config_without_a_key_says_not_configured(tmp_path):
    with TestClient(create_app(make_settings(tmp_path))) as c:
        assert c.get("/api/config").json()["cds_configured"] is False


# --- stations --------------------------------------------------------------------------------


def test_station_search(client):
    r = client.get("/api/stations", params={"q": "chicago", "limit": 5})
    assert r.status_code == 200
    ids = [s["id"] for s in r.json()]
    assert ids == ["USW00094846"]
    assert r.json()[0]["name"].startswith("CHICAGO")


@pytest.mark.parametrize(
    "params", [{}, {"q": ""}, {"q": "x", "limit": 0}, {"q": "x", "limit": 101}]
)
def test_station_search_rejects_bad_parameters(client, params):
    assert client.get("/api/stations", params=params).status_code == 422


def test_nearby_orders_by_distance(client):
    r = client.get("/api/stations/nearby", params={"lat": 42.0, "lon": -88.0, "radius_km": 50})
    assert r.status_code == 200
    body = r.json()
    assert [n["station"]["id"] for n in body] == ["USW00094846"]
    assert 0 < body[0]["distance_km"] < 50


@pytest.mark.parametrize(
    "params",
    [
        {"lat": 95, "lon": 0},
        {"lat": 0, "lon": 181},
        {"lat": 0, "lon": 0, "radius_km": 0},
        {"lat": 0, "lon": 0, "limit": 0},
        {"lat": "x", "lon": 0},
    ],
)
def test_nearby_rejects_bad_parameters(client, params):
    assert client.get("/api/stations/nearby", params=params).status_code == 422


def test_station_detail_and_unknown(client):
    r = client.get("/api/stations/USW00094846")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == "USW00094846" and body["country"] == "US"
    assert body["completeness_by_year"]["2020"] == 1.0
    assert client.get("/api/stations/NOPE").status_code == 404


# --- uploads ---------------------------------------------------------------------------------


def test_upload_returns_site_years_and_typical_verdict(client):
    r = upload_epw(client)
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["upload_id"]) == 32
    assert body["site"]["lat"] and body["site"]["name"]
    assert body["years"] and body["typical"]["is_typical"] is True
    assert body["typical"]["reasons"]


def test_upload_of_a_real_year_is_not_typical(client):
    body = upload_epw(client, "real_year_small.epw").json()
    assert body["typical"] == {"is_typical": False, "reasons": []}


def test_malformed_upload_is_422_with_the_line_specific_message(client):
    r = upload_epw(client, "malformed/02_non_numeric.epw")
    assert r.status_code == 422
    assert "line " in r.json()["detail"]


@pytest.mark.parametrize("name", sorted(p.name for p in (FIXTURES / "malformed").glob("*.epw")))
def test_every_malformed_fixture_is_422_and_stores_nothing(client, name):
    folder = client.app.state.settings.data_dir / "uploads"
    before = sorted(folder.glob("*")) if folder.exists() else []
    r = upload_epw(client, f"malformed/{name}")
    assert r.status_code == 422, r.text
    assert isinstance(r.json()["detail"], str) and r.json()["detail"]
    assert (sorted(folder.glob("*")) if folder.exists() else []) == before


def test_empty_and_binary_uploads_are_422(client):
    assert (
        client.post("/api/uploads", files={"file": ("a.epw", b"", "text/plain")}).status_code == 422
    )
    r = client.post("/api/uploads", files={"file": ("a.epw", bytes(range(256)) * 4, "x/y")})
    assert r.status_code == 422


def test_upload_over_10_mb_is_413(client):
    big = b"x" * (10 * 1024 * 1024 + 1)
    r = client.post("/api/uploads", files={"file": ("big.epw", big, "text/plain")})
    assert r.status_code == 413
    assert "10 MB" in r.json()["detail"]


def test_upload_without_a_file_is_422(client):
    assert client.post("/api/uploads").status_code == 422


# --- job validation --------------------------------------------------------------------------

AMY = {
    "product": "amy",
    "location": STATION,
    "period": {"start": "2023-01-01", "end": "2023-01-07"},
}


def tmy(first, last, **kw):
    return {
        "product": "tmy",
        "location": STATION,
        "period": {"start_year": first, "end_year": last},
        **kw,
    }


@pytest.mark.parametrize(
    "body",
    [
        tmy(2021, 2022),  # TMY with 2 years
        tmy(1980, 2020),  # 41 years
        tmy(2023, 2021),
        {**AMY, "location": {"lat": 95, "lon": 0}},
        {**AMY, "location": {"lat": 0, "lon": 181}},
        {**AMY, "location": {"station_id": "US 1; DROP"}},
        {**AMY, "location": {"station_id": "USW00094846", "lat": 1, "lon": 2}},
        {**AMY, "period": {"start": "2023-02-01", "end": "2023-01-01"}},
        {**AMY, "period": {"start": "1990-01-01", "end": "2023-01-01"}},  # 34 years
        {**AMY, "period": {"start_year": 2020, "end_year": 2021}},
        {**AMY, "period": {"start": "garbage", "end": "2023-01-01"}},
        {**AMY, "product": "nope"},
        {**AMY, "mode": "station", "location": POINT},
        {**AMY, "upload_id": "a" * 32},
        {**AMY, "extra": 1},
        {**AMY, "options": {"short_gap_hours": -1}},
        {**AMY, "options": {"max_fill_share": 1.5}},
        {**AMY, "options": {"clearness": 2}},
        {**AMY, "options": {"cooling_percentiles": [0.4, 0.4]}},
        {**AMY, "options": {"tmy_weights": {"dry_bulb": 2.0}}},
        {"product": "amy"},
        {"product": "amy", "location": STATION},
        {"product": "ddy_upload"},
        {"product": "ddy_upload", "upload_id": "short"},
        {"product": "ddy_upload", "upload_id": "a" * 32, "location": STATION},
    ],
)
def test_invalid_requests_are_422_and_create_no_job(client, body):
    before = len(client.app.state.runner.store.list())
    r = client.post("/api/jobs", json=body)
    assert r.status_code == 422, r.text
    assert len(client.app.state.runner.store.list()) == before


def test_two_year_tmy_message_matches_the_product_rejection(client):
    r = client.post("/api/jobs", json=tmy(2021, 2022))
    assert "at least 3 years" in json.dumps(r.json())


def test_unknown_station_and_unknown_upload_are_422(client):
    r = client.post("/api/jobs", json={**AMY, "location": {"station_id": "ZZ000000000"}})
    assert r.status_code == 422 and "unknown station" in r.json()["detail"]
    r = client.post("/api/jobs", json={"product": "ddy_upload", "upload_id": "a" * 32})
    assert r.status_code == 422 and "upload" in r.json()["detail"]


def test_non_json_body_is_422(client):
    assert client.post("/api/jobs", content=b"not json").status_code == 422


def test_period_after_the_available_data_is_rejected_per_source(client):
    # reanalysis: POWER lags 120 days -> 2026-12-10 minus 120 d = 2026-08-12
    late = {
        "product": "amy",
        "location": POINT,
        "period": {"start": "2026-07-01", "end": "2026-08-13"},
    }
    r = client.post("/api/jobs", json=late)
    assert r.status_code == 422
    assert "2026-08-12" in r.json()["detail"] and "120 days" in r.json()["detail"]
    ok = {**late, "period": {"start": "2026-07-01", "end": "2026-08-12"}}
    assert client.post("/api/jobs", json=ok).status_code == 202
    # a TMY whose last year is not over yet: its December lies after the data
    r = client.post("/api/jobs", json={**tmy(2024, 2026), "location": POINT})
    assert r.status_code == 422


def test_station_mode_rejects_only_the_future(client):
    near = {**AMY, "period": {"start": "2026-11-01", "end": "2026-12-09"}}
    assert client.post("/api/jobs", json=near).status_code == 202  # no fixed latency
    future = {**AMY, "period": {"start": "2026-11-01", "end": "2026-12-11"}}
    r = client.post("/api/jobs", json=future)
    assert r.status_code == 422 and "future" in r.json()["detail"]


def test_job_request_is_stored_verbatim_and_validated_model_round_trips(client):
    jid = post_job(client, **{**AMY, "options": {"short_gap_hours": 3}})
    stored = client.app.state.runner.store.get(jid).request
    assert stored == {
        "product": "amy",
        "location": STATION,
        "period": {"start": "2023-01-01", "end": "2023-01-07"},
        "options": {"short_gap_hours": 3},
    }
    assert JobRequest.model_validate(stored).effective_mode() == "station"


# --- job status and download paths -----------------------------------------------------------


def test_unknown_job_is_404_everywhere(client):
    for path in ("", "/files/x.epw", "/bundle.zip"):
        assert client.get(f"/api/jobs/does-not-exist{path}").status_code == 404


def stand_in_client(tmp_path, product, fn):
    tmp_path.mkdir(parents=True, exist_ok=True)
    settings = make_settings(tmp_path)
    runner = JobRunner(JobStore(settings.jobs_dir, 7), {product: fn}, max_workers=1)
    return TestClient(create_app(settings, runner=runner, now=lambda: NOW))


@pytest.mark.parametrize(
    ("product", "fn", "message"),
    [
        ("ddy", stand_in.enthalpy_range, stand_in.ENTHALPY),
        ("ddy", stand_in.sparse_month, stand_in.SPARSE),
        ("tmy", stand_in.too_few_years, stand_in.FEW_YEARS),
    ],
)
def test_request_errors_end_the_job_failed_with_the_short_message(tmp_path, product, fn, message):
    body = {
        "product": product,
        "location": STATION,
        "period": {"start_year": 2020, "end_year": 2022},
    }
    with stand_in_client(tmp_path, product, fn) as c:
        job = wait_job(c, post_job(c, **body))
    assert job["state"] == "failed"
    assert job["error"] == message
    assert job["files"] == []
    assert "Traceback" not in job["error"] and "\n" not in job["error"]


def test_wrapped_diagnostic_and_unexpected_errors_do_not_leak(tmp_path, caplog):
    body = {"product": "ddy", "location": STATION, "period": {"start_year": 2020, "end_year": 2022}}
    with stand_in_client(tmp_path, "ddy", stand_in.wrapped_diagnostic) as c:
        job = wait_job(c, post_job(c, **body))
    assert job["error"] == "RuntimeError: internal error (details are in the server log)"
    assert "secret_module" not in json.dumps(job)
    with stand_in_client(tmp_path / "b", "ddy", stand_in.unexpected) as c:
        job = wait_job(c, post_job(c, **body))
    assert job["state"] == "failed" and "Traceback" not in job["error"]


# --- the four products end to end (real product code on fake sources) -------------------------


def check_report(body_zip: bytes):
    with zipfile.ZipFile(io.BytesIO(body_zip)) as z:
        names = z.namelist()
        report = json.loads(z.read("report.json"))
    assert "report.md" in names
    return names, report


def test_all_products_run_and_download(tmp_path):
    settings = make_settings(tmp_path)
    with TestClient(create_app(settings, now=lambda: NOW, static_dir=tmp_path / "x")) as c:
        up = upload_epw(c).json()
        ids = {
            "amy": post_job(c, **AMY),
            "tmy": post_job(c, **tmy(2020, 2022)),
            "ddy": post_job(
                c,
                product="ddy",
                location=POINT,
                mode="reanalysis",
                period={"start_year": 2022, "end_year": 2023},
            ),
            "ddy_upload": post_job(c, product="ddy_upload", upload_id=up["upload_id"]),
        }
        for product, jid in ids.items():
            job = wait_job(c, jid)
            assert job["state"] == "succeeded", (product, job)
            assert job["product"] == product and job["progress"] == 1.0 and job["error"] is None
            names = [f["name"] for f in job["files"]]
            assert names and all(f["size_bytes"] > 0 for f in job["files"])
            for name in names:
                r = c.get(f"/api/jobs/{jid}/files/{name}")
                assert r.status_code == 200 and len(r.content) > 0
                assert "attachment" in r.headers["content-disposition"]
            suffixes = {Path(n).suffix for n in names}
            assert ".json" in suffixes and ".md" in suffixes
            if product in ("amy", "tmy"):
                assert ".epw" in suffixes
            else:
                assert ".ddy" in suffixes
            zipped, report = check_report(c.get(f"/api/jobs/{jid}/bundle.zip").content)
            assert report["job"]["request"] == c.app.state.runner.store.get(jid).request  # verbatim
            assert {"report.json", "report.md"} <= set(zipped)
            assert {n for n in names if not n.endswith(".zip")} <= set(zipped)
            direct = c.get(f"/api/jobs/{jid}/files/report.json").json()
            assert direct == report
        assert c.get(f"/api/jobs/{ids['ddy']}/files/report.json").json()["mode"] == "reanalysis"
        assert c.get(f"/api/jobs/{ids['amy']}/files/report.json").json()["mode"] == "station"


@pytest.fixture(scope="module")
def one_job(tmp_path_factory):
    root = tmp_path_factory.mktemp("one")
    app = create_app(make_settings(root), now=lambda: NOW)
    with TestClient(app) as c:
        jid = post_job(c, **AMY)
        assert wait_job(c, jid)["state"] == "succeeded"
        yield c, jid


@pytest.mark.parametrize(
    "name",
    [
        "../jobs.sqlite",
        "..%2fjobs.sqlite",
        "%2e%2e%2fjobs.sqlite",
        "%2e%2e",
        "....//x",
        "/etc/passwd",
        "%2fetc%2fpasswd",
        "..\\x",
        "%5c..%5cx",
        "a/b",
        ".hidden",
        "%00",
        "nothing.epw",
        "REPORT.JSON",
    ],
)
def test_path_traversal_in_the_file_name_is_404(one_job, name):
    c, jid = one_job
    r = c.get(f"/api/jobs/{jid}/files/{name}")
    assert r.status_code == 404, (name, r.status_code)
    assert "root:" not in r.text and "SQLite" not in r.text


def test_path_traversal_in_the_job_id_is_404(one_job):
    c, _ = one_job
    for jid in ("%2e%2e", "..%2f..%2fetc"):
        assert c.get(f"/api/jobs/{jid}").status_code == 404
        assert c.get(f"/api/jobs/{jid}/files/x").status_code == 404


def test_status_of_a_finished_job_lists_warnings_and_times(one_job):
    c, jid = one_job
    body = c.get(f"/api/jobs/{jid}").json()
    assert body["state"] == "succeeded" and body["finished"] and body["expires"]
    assert all({"code", "message"} == set(w) for w in body["warnings"])


def test_files_of_a_running_or_missing_job_are_404_and_expired_is_410(tmp_path):
    settings = make_settings(tmp_path)
    runner = JobRunner(
        JobStore(settings.jobs_dir, 7), {"amy": stand_in.sparse_month}, max_workers=1
    )
    store = runner.store
    queued = store.create("amy", {})
    with TestClient(create_app(settings, runner=runner, now=lambda: NOW)) as c:
        wait_job(c, queued.id)
        assert c.get(f"/api/jobs/{queued.id}/files/report.json").status_code == 404
        assert c.get(f"/api/jobs/{queued.id}/bundle.zip").status_code == 404
        done = store.create("amy", {})
        store.mark_running(done.id)
        store.mark_succeeded(done.id)
        (store.job_dir(done.id)).mkdir(exist_ok=True)
        (store.job_dir(done.id) / "a.epw").write_text("x")
        assert c.get(f"/api/jobs/{done.id}/files/a.epw").status_code == 200
        assert store.mark_expired(done.id)
        assert c.get(f"/api/jobs/{done.id}").json()["state"] == "expired"
        assert c.get(f"/api/jobs/{done.id}/files/a.epw").status_code == 410


# --- lifespan and static files ---------------------------------------------------------------


def test_runner_is_started_once_and_shut_down_after_the_lifespan(tmp_path):
    calls = []
    runner = JobRunner(JobStore(make_settings(tmp_path).jobs_dir, 7), {}, max_workers=1)
    real_start, real_shutdown = runner.start, runner.shutdown
    runner.start = lambda: (calls.append("start"), real_start())[1]
    runner.shutdown = lambda *a, **k: (calls.append("shutdown"), real_shutdown(*a, **k))[1]
    app = create_app(make_settings(tmp_path), runner=runner)
    assert calls == []
    with TestClient(app) as c:
        assert c.get("/api/health").status_code == 200
        assert calls == ["start"]
    assert calls == ["start", "shutdown"]


def test_failed_start_fails_the_lifespan_and_is_not_retried(tmp_path):
    runner = JobRunner(JobStore(make_settings(tmp_path).jobs_dir, 7), {}, max_workers=1)
    attempts = []

    def boom():
        attempts.append(1)
        raise RuntimeError("cannot start")

    runner.start = boom
    app = create_app(make_settings(tmp_path), runner=runner)
    with pytest.raises(RuntimeError, match="cannot start"):
        with TestClient(app):
            pass
    assert attempts == [1]


def test_static_front_end_is_served_at_root_and_never_shadows_the_api(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>MeteoMan UI</html>")
    (dist / "app.js").write_text("console.log(1)")
    with TestClient(create_app(make_settings(tmp_path), static_dir=dist)) as c:
        assert "MeteoMan UI" in c.get("/").text
        assert c.get("/app.js").status_code == 200
        assert c.get("/api/health").json()["status"] == "ok"
        assert c.get("/api/nope").status_code == 404
        assert c.get("/../secret").status_code in (404, 400)


def test_without_a_front_end_root_is_404(client):
    assert client.get("/").status_code == 404


# --- OpenAPI ---------------------------------------------------------------------------------


def test_committed_openapi_matches_the_app(tmp_path):
    schema = create_app(make_settings(tmp_path)).openapi()
    committed = OPENAPI_PATH.read_text(encoding="utf-8")
    assert committed == render_openapi(schema), (
        "schemas/openapi.json is stale: run `uv run python -m meteoman openapi`"
    )
    paths = set(schema["paths"])
    assert {
        "/api/health",
        "/api/config",
        "/api/stations",
        "/api/stations/nearby",
        "/api/stations/{station_id}",
        "/api/uploads",
        "/api/jobs",
        "/api/jobs/{job_id}",
        "/api/jobs/{job_id}/files/{name}",
        "/api/jobs/{job_id}/bundle.zip",
    } <= paths
