"""FastAPI application (PLAN T26): stations, uploads, jobs, downloads and static serving.

Error policy of the API:

* a request that fails validation is ``422`` (FastAPI's standard ``detail`` list, or a ``detail``
  string for checks that need the catalog, the clock or the upload store);
* ``JobStatus.error`` holds only messages written for the user: that of a ``RequestError`` or
  of a ``MeteoManError`` subclass raised by a product (``SourceUnavailable``,
  ``CredentialsMissing``, ``DataDirMissing``, ``EpwValidationError``, ``TmyError``,
  ``SettingsError``, ...) and the runner's fixed messages. Any other exception becomes
  ``"<ExcType>: internal error (details are in the server log)"`` (see ``api/work.py``). All of
  it passes through :func:`meteoman.jobs.runner.public_error` too. Tracebacks and raw
  diagnostics (file paths, column names) are only in the server log.
* the ``Host`` header must name ``localhost``, ``127.0.0.1`` or ``[::1]`` (plus
  ``allowed_hosts``), else the answer is ``400``: this blocks DNS rebinding against the local
  server.
* a state-changing request (POST, PUT, PATCH, DELETE) that carries an ``Origin`` header must
  name an allowed host (any scheme and port), else the answer is ``403``: this blocks
  cross-site requests from a page in the user's browser. No ``Origin`` is allowed (curl, CLI).
* uploads older than ``Settings.upload_retention_hours`` (default 24, env
  ``METEOMAN_UPLOAD_RETENTION_HOURS``) that no queued or running job names are deleted at
  server start and at most once an hour after that (checked when an upload arrives).
* ``GET /api/config`` reports whether a CDS key is configured, never the key.
"""

from __future__ import annotations

import datetime as dt
import io
import logging
import os
import threading
import uuid
import zipfile
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.middleware.trustedhost import TrustedHostMiddleware, parse_host_header
from starlette.types import ASGIApp, Receive, Scope, Send

from meteoman import __version__
from meteoman.api import schemas as s
from meteoman.api.work import UPLOAD_SUFFIX, make_products, upload_path
from meteoman.core.config import Settings
from meteoman.ddy.model import DEFAULT_COOLING_CLEARNESS
from meteoman.design.stats import DEFAULT_COOLING_PERCENTILES, DEFAULT_HEATING_PERCENTILES
from meteoman.epw.reader import read_epw
from meteoman.epw.typical import detect_typical
from meteoman.epw.validate import EpwValidationError
from meteoman.jobs.runner import JobRunner, public_error
from meteoman.jobs.store import Job, JobState, JobStore
from meteoman.pipeline.history import ProcessingOptions
from meteoman.sources import power
from meteoman.sources.registry import SourceRegistry
from meteoman.stations.catalog import Catalog, StationInfo
from meteoman.stations.restrictions import licence_hint, load_restrictions
from meteoman.tmy.method import DEFAULT_WEIGHTS

__all__ = ["DEFAULT_HOSTS", "UPLOAD_MAX_BYTES", "create_app", "default_static_dir"]

log = logging.getLogger(__name__)

DEFAULT_HOSTS = ("localhost", "127.0.0.1", "[::1]")
UPLOAD_PURGE_INTERVAL_S = 3600
_STATE_CHANGING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
UPLOAD_MAX_BYTES = 10 * 1024 * 1024
_CHUNK = 1024 * 1024
_MEDIA = {
    ".epw": "text/plain; charset=utf-8",
    ".ddy": "text/plain; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".json": "application/json",
    ".md": "text/markdown; charset=utf-8",
    ".zip": "application/zip",
}


def _host_allowed(host: str, patterns: Sequence[str]) -> bool:
    host = host.lower()
    return any(
        host == p.lower() or (p.startswith("*") and host.endswith(p[1:].lower())) for p in patterns
    )


class OriginCheckMiddleware:
    """Refuse a state-changing request whose ``Origin`` is not an allowed host (403).

    Any scheme and port is accepted on an allowed host. A request without ``Origin`` passes.
    """

    def __init__(self, app: ASGIApp, allowed_hosts: Sequence[str]) -> None:
        self.app = app
        self.allowed_hosts = list(allowed_hosts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in _STATE_CHANGING:
            origin = Headers(scope=scope).get("origin")
            if origin is not None and not self._ok(origin):
                resp = JSONResponse({"detail": "cross-origin request refused"}, status_code=403)
                await resp(scope, receive, send)
                return
        await self.app(scope, receive, send)

    def _ok(self, origin: str) -> bool:
        if "*" in self.allowed_hosts:
            return True
        try:
            parsed = parse_host_header(urlsplit(origin).netloc)
        except ValueError:
            return False
        return parsed is not None and _host_allowed(parsed.host, self.allowed_hosts)


def default_static_dir() -> Path:
    """``frontend/dist`` of the source checkout (it need not exist)."""
    return Path(__file__).resolve().parents[3] / "frontend" / "dist"


def _station_out(info: StationInfo, years: dict[int, float] | None = None) -> dict:
    mean = None
    if years:
        mean = round(sum(years.values()) / len(years), 4)
    return {
        "id": info.id,
        "name": info.name,
        "lat": info.lat,
        "lon": info.lon,
        "elevation_m": info.elevation_m,
        "state": info.state,
        "country": info.country,
        "iso_code": info.iso_code,
        "wmo_id": info.wmo_id,
        "icao": info.icao,
        "por_start": info.por_start,
        "por_end": info.por_end,
        "mean_completeness": mean,
        "licence_hint": licence_hint(info.id),
    }


def _notice_providers():
    """CC BY providers for the pre-run notice: none when no non-US GHCNh data is used."""
    rules = load_restrictions()
    return rules.cc_by_providers if rules.non_us_station_mode else ()


def _job_files(job_dir: Path) -> list[Path]:
    if not job_dir.is_dir():
        return []
    return sorted(p for p in job_dir.iterdir() if p.is_file() and not p.name.startswith("."))


def _data_limit(now: dt.datetime) -> tuple[dt.date, str]:
    """Newest date the request's sources can hold (architect note, PR #33 D4).

    Both modes take their solar data from NASA POWER, which is about 120 days behind, and the
    pipeline leaves hour-level POWER gaps unfilled. So one bound serves both modes.
    """
    return power.latest_available_date(now), "NASA POWER solar data lag about 120 days"


def create_app(
    settings: Settings,
    *,
    registry: SourceRegistry | None = None,
    static_dir: Path | None = None,
    now: Callable[[], dt.datetime] | None = None,
    runner: JobRunner | None = None,
    allowed_hosts: Sequence[str] = (),
) -> FastAPI:
    """Build the application. ``registry`` serves the station routes (default: from settings).

    Requests are accepted only for the ``Host`` values ``localhost``, ``127.0.0.1`` and
    ``allowed_hosts`` (``"*"`` allows any); ``serve --host`` adds its host.

    The runner is started exactly once, in the lifespan, and shut down after the server has
    drained its requests (PLAN T26). One server process must own a jobs database.
    """
    clock = now or (lambda: dt.datetime.now(dt.UTC))
    runner = runner or JobRunner.from_settings(settings, make_products(settings))
    store = runner.store
    state: dict[str, object] = {}
    lock = threading.Lock()

    def catalog() -> Catalog:
        with lock:
            if "catalog" in state:
                return state["catalog"]  # type: ignore[return-value]
            try:
                reg = registry or SourceRegistry.from_settings(settings)
                if reg.catalog is None:
                    raise HTTPException(503, "this server has no station catalog")
                state["catalog"] = reg.catalog()
            except HTTPException:
                raise
            except Exception:
                log.exception("station catalog could not be loaded")
                raise HTTPException(503, "the station catalog is not available") from None
            return state["catalog"]  # type: ignore[return-value]

    purge_state = {"at": float("-inf")}

    def maybe_purge(*, force: bool = False) -> None:
        """Run :func:`purge_stale_uploads` at start and then at most once an hour."""
        with lock:
            now = clock().timestamp()
            if not force and now - purge_state["at"] < UPLOAD_PURGE_INTERVAL_S:
                return
            purge_state["at"] = now
        try:
            purge_stale_uploads(settings, store, clock())
        except Exception:
            log.exception("upload purge failed")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        runner.start()  # once; a failure ends the process (no retry)
        maybe_purge(force=True)
        try:
            yield
        finally:
            runner.shutdown()  # after the server has drained in-flight requests

    app = FastAPI(
        title="MeteoMan",
        version=__version__,
        description="Weather files (AMY, TMY, DDY) for building energy simulation.",
        lifespan=lifespan,
    )
    hosts = [*DEFAULT_HOSTS, *allowed_hosts]
    app.add_middleware(OriginCheckMiddleware, allowed_hosts=hosts)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)  # outermost: Host first
    app.state.runner = runner
    app.state.settings = settings

    # -- meta ---------------------------------------------------------------------------
    @app.get("/api/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/config", response_model=s.ConfigOut, tags=["meta"])
    def config() -> s.ConfigOut:
        # Never put the CDS key (or anything derived from it) in this response.
        cds = bool(settings.cds_key)
        fake = settings.fake_sources
        defaults = ProcessingOptions()
        return s.ConfigOut(
            tile_url=settings.tile_url,
            tile_attribution=settings.tile_attribution,
            fake_sources=fake,
            cds_configured=cds,
            sources=[
                s.SourceOut(
                    role="station",
                    name="NOAA GHCNh (synthetic stand-in)" if fake else "NOAA GHCNh",
                    configured=True,
                ),
                s.SourceOut(role="reanalysis", name="ERA5 (CDS)", configured=cds or fake),
                s.SourceOut(
                    role="solar",
                    name="NASA POWER (synthetic stand-in)" if fake else "NASA POWER",
                    configured=True,
                ),
            ],
            defaults=s.DefaultsOut(
                short_gap_hours=defaults.short_gap_hours,
                max_fill_share=defaults.max_fill_share,
                tmy_weights=dict(DEFAULT_WEIGHTS),
                cooling_percentiles=list(DEFAULT_COOLING_PERCENTILES),
                heating_percentiles=list(DEFAULT_HEATING_PERCENTILES),
                clearness=DEFAULT_COOLING_CLEARNESS,
            ),
            limits=s.LimitsOut(
                amy_max_years=s.AMY_MAX_YEARS,
                tmy_min_years=s.TMY_MIN_YEARS,
                tmy_max_years=s.TMY_MAX_YEARS,
                ddy_max_years=s.DDY_MAX_YEARS,
                upload_max_bytes=UPLOAD_MAX_BYTES,
            ),
            cc_by_providers=[
                s.CcByProviderOut(code=p.code, name=p.name) for p in _notice_providers()
            ],
        )

    # -- stations -----------------------------------------------------------------------
    @app.get("/api/stations", response_model=list[s.StationOut], tags=["stations"])
    def stations(
        q: Annotated[str, Query(min_length=1, max_length=100)],
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> list[dict]:
        return [_station_out(i) for i in catalog().search(q, limit)]

    @app.get("/api/stations/nearby", response_model=list[s.NearbyOut], tags=["stations"])
    def stations_nearby(
        lat: Annotated[float, Query(ge=-90, le=90)],
        lon: Annotated[float, Query(ge=-180, le=180)],
        radius_km: Annotated[float, Query(gt=0, le=2000)] = 100.0,
        limit: Annotated[int, Query(ge=1, le=50)] = 10,
    ) -> list[dict]:
        found = catalog().nearby(lat, lon, radius_km, limit)
        return [
            {"station": _station_out(n.station), "distance_km": round(n.distance_km, 3)}
            for n in found
        ]

    @app.get("/api/stations/{station_id}", response_model=s.StationDetailOut, tags=["stations"])
    def station(station_id: str) -> dict:
        cat = catalog()
        try:
            info = cat.get(station_id)
        except KeyError:
            raise HTTPException(404, f"unknown station {station_id!r}") from None
        years = cat.years(info.id)
        out = _station_out(info, years)
        out["completeness_by_year"] = {str(y): v for y, v in years.items()}
        return out

    # -- uploads ------------------------------------------------------------------------
    @app.post("/api/uploads", response_model=s.UploadOut, tags=["uploads"])
    def upload(file: Annotated[UploadFile, File(description="an EPW file, at most 10 MB")]) -> dict:
        chunks: list[bytes] = []
        size = 0
        while chunk := file.file.read(_CHUNK):
            size += len(chunk)
            if size > UPLOAD_MAX_BYTES:
                raise HTTPException(
                    413, f"the file is larger than the {UPLOAD_MAX_BYTES // 1024 // 1024} MB limit"
                )
            chunks.append(chunk)
        data = b"".join(chunks)
        if not data.strip():
            raise HTTPException(422, "the file is empty")
        try:
            epw = read_epw(data)
        except EpwValidationError as exc:
            raise HTTPException(422, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(422, f"not a valid EPW file: {exc}") from None
        verdict = detect_typical(epw)
        upload_id = uuid.uuid4().hex
        path = upload_path(settings, upload_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        maybe_purge()
        loc = epw.header.location
        return {
            "upload_id": upload_id,
            "site": {
                "name": loc.city,
                "country": loc.country,
                "lat": loc.latitude,
                "lon": loc.longitude,
                "elevation_m": loc.elevation,
                "tz_offset_h": loc.time_zone,
                "wmo": loc.wmo,
            },
            "years": sorted({int(y) for y in epw.data["year"].unique()}),
            "typical": {"is_typical": verdict.is_typical, "reasons": list(verdict.reasons)},
        }

    # -- jobs ---------------------------------------------------------------------------
    @app.post("/api/jobs", status_code=202, response_model=s.JobCreated, tags=["jobs"])
    def create_job(req: s.JobRequest) -> s.JobCreated:
        if req.product == "ddy_upload":
            if not upload_path(settings, req.upload_id or "").is_file():
                raise HTTPException(422, "unknown or expired upload_id; upload the file again")
        else:
            if isinstance(req.location, s.StationLocation):
                try:
                    catalog().get(req.location.station_id)
                except KeyError:
                    raise HTTPException(
                        422, f"unknown station {req.location.station_id!r}"
                    ) from None
            limit, why = _data_limit(clock())
            last = req.last_day()
            if last is not None and last > limit:
                raise HTTPException(
                    422, f"the period ends {last}, after the newest available data ({limit}): {why}"
                )
        job_id = runner.submit(req.product, req.model_dump(mode="json", exclude_none=True))
        return s.JobCreated(job_id=job_id)

    def _status(job: Job) -> s.JobStatus:
        files: list[s.FileOut] = []
        if job.state is JobState.SUCCEEDED:
            files = [
                s.FileOut(name=p.name, size_bytes=p.stat().st_size)
                for p in _job_files(store.job_dir(job.id))
            ]
        return s.JobStatus(
            job_id=job.id,
            product=job.product,
            state=job.state.value,
            stage=job.stage,
            progress=job.progress,
            error=public_error(job.error) if job.error else None,
            warnings=[s.WarningOut(**w) for w in job.warnings],
            created=job.created,
            started=job.started,
            finished=job.finished,
            expires=job.expires,
            files=files,
        )

    def _job(job_id: str) -> Job:
        job = store.get(job_id)
        if job is None:
            raise HTTPException(404, "unknown job")
        return job

    def _download(job: Job, path: Path | None) -> FileResponse:
        if job.state is JobState.EXPIRED:
            raise HTTPException(410, "the files of this job have expired")
        if job.state is not JobState.SUCCEEDED or path is None:
            raise HTTPException(404, "file not found")
        return FileResponse(
            path,
            filename=path.name,
            media_type=_MEDIA.get(path.suffix.lower(), "application/octet-stream"),
        )

    @app.get("/api/jobs/{job_id}", response_model=s.JobStatus, tags=["jobs"])
    def job_status(job_id: str) -> s.JobStatus:
        return _status(_job(job_id))

    @app.get("/api/jobs/{job_id}/bundle.zip", tags=["jobs"], response_class=FileResponse)
    def job_bundle(job_id: str) -> Response:
        job = _job(job_id)
        files = _job_files(store.job_dir(job.id))
        zips = [p for p in files if p.suffix == ".zip"]
        if zips or job.state is not JobState.SUCCEEDED or not files:
            return _download(job, zips[0] if zips else None)
        # the product wrote no zip (a single data file): zip everything it wrote
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in files:
                z.write(p, arcname=p.name)
        return Response(
            buf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="bundle.zip"'},
        )

    @app.get("/api/jobs/{job_id}/files/{name}", tags=["jobs"], response_class=FileResponse)
    def job_file(job_id: str, name: str) -> FileResponse:
        job = _job(job_id)
        # only names that the job's own listing holds: no separators, no traversal
        match = [p for p in _job_files(store.job_dir(job.id)) if p.name == name]
        return _download(job, match[0] if match else None)

    # -- static front end (last, so it never shadows /api) ------------------------------
    dist = default_static_dir() if static_dir is None else static_dir
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app


def purge_stale_uploads(settings: Settings, store: JobStore, now: dt.datetime) -> list[str]:
    """Delete uploads older than ``upload_retention_hours`` that no live job needs.

    A queued or running job keeps the upload it names. Best effort: a file that cannot be
    removed is logged and skipped. Returns the names removed.
    """
    directory = upload_path(settings, "x").parent
    if not directory.is_dir():
        return []
    cutoff = now.timestamp() - settings.upload_retention_hours * 3600
    live = {
        str(j.request.get("upload_id"))
        for state in (JobState.QUEUED, JobState.RUNNING)
        for j in store.list(state)
        if j.request.get("upload_id")
    }
    removed: list[str] = []
    for p in directory.glob(f"*{UPLOAD_SUFFIX}"):
        try:
            if p.stem not in live and p.stat().st_mtime < cutoff:
                p.unlink()
                removed.append(p.name)
        except OSError:
            log.warning("could not remove expired upload %s", p.name)
    return removed
