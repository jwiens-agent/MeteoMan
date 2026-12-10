"""The functions the job runner executes in worker processes (PLAN T26).

Each product function is ``fn(ctx) -> warnings`` as the runner requires; ``functools.partial``
binds the (picklable) :class:`Settings`. The source registry is built inside the worker from
those settings, so a worker never shares network clients with the server.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import partial
from pathlib import Path
from typing import Any

from meteoman.core.config import Settings
from meteoman.core.errors import MeteoManError
from meteoman.jobs.runner import JobContext, ProductFn
from meteoman.products import run_amy, run_ddy, run_ddy_upload
from meteoman.products.common import RequestError
from meteoman.products.tmy import run_tmy
from meteoman.sources.registry import SourceRegistry

__all__ = ["PUBLIC_INTERNAL", "UPLOAD_SUFFIX", "make_products", "upload_path"]

UPLOAD_SUFFIX = ".epw"
PUBLIC_INTERNAL = "internal error (details are in the server log)"


def upload_path(settings: Settings, upload_id: str) -> Path:
    """Where the stored upload ``upload_id`` lives (the id is 32 hex digits, checked by the API)."""
    return settings.data_dir / "uploads" / f"{upload_id}{UPLOAD_SUFFIX}"


def _public(fn: Callable[[], list[dict[str, str]]]) -> list[dict[str, str]]:
    """Run ``fn`` and let only messages written for the user reach ``JobStatus.error``.

    ``RequestError`` and every ``MeteoManError`` subclass (``SourceUnavailable``,
    ``CredentialsMissing``, ``DataDirMissing``, ``EpwValidationError``, ``TmyError``,
    ``SettingsError``, ...) keep their message. Any other exception (``KeyError``, ``OSError``
    with a file path, a pandas error, ...) becomes ``"<ExcType>: internal error (details are in
    the server log)"``, raised from the original so the traceback is logged by the runner.
    """
    try:
        return fn()
    except (RequestError, MeteoManError):
        raise
    except Exception as exc:
        raise RuntimeError(f"{type(exc).__name__}: {PUBLIC_INTERNAL}") from exc


def _history_job(run: Any, settings: Settings, ctx: JobContext) -> list[dict[str, str]]:
    def go() -> list[dict[str, str]]:
        registry = SourceRegistry.from_settings(settings)
        result = run(
            ctx.request, registry, settings, ctx.progress, out_dir=ctx.job_dir, job_id=ctx.job_id
        )
        return list(result.warnings)

    return _public(go)


def _upload_job(settings: Settings, ctx: JobContext) -> list[dict[str, str]]:
    def go() -> list[dict[str, str]]:
        upload_id = str(ctx.request.get("upload_id", ""))
        path = upload_path(settings, upload_id)
        if not path.is_file():
            raise RequestError("the uploaded file is no longer available; upload it again")
        result = run_ddy_upload(
            ctx.request, path, settings, ctx.progress, out_dir=ctx.job_dir, job_id=ctx.job_id
        )
        return list(result.warnings)

    return _public(go)


def make_products(settings: Settings) -> Mapping[str, ProductFn]:
    """``{product name: picklable fn}`` for :class:`~meteoman.jobs.runner.JobRunner`."""
    return {
        "amy": partial(_history_job, run_amy, settings),
        "tmy": partial(_history_job, run_tmy, settings),
        "ddy": partial(_history_job, run_ddy, settings),
        "ddy_upload": partial(_upload_job, settings),
    }
