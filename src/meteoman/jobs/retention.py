"""Retention: delete the directories of expired jobs and mark them ``expired``.

Safety: only ``<jobs_dir>/<uuid>`` directories are ever removed. The job id must be a
canonical UUID (so ``..`` or absolute paths in a corrupted row are refused), the directory
must be a direct child of the jobs dir, and a symlink is unlinked, never followed.
"""

from __future__ import annotations

import logging
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path

from meteoman.jobs.store import JobStore

log = logging.getLogger(__name__)
INTERVAL_SECONDS = 3600.0


def _safe_job_dir(jobs_dir: Path, job_id: str) -> Path | None:
    try:
        if str(uuid.UUID(job_id)) != job_id:
            return None
    except ValueError:
        return None
    target = jobs_dir / job_id
    if target.parent.resolve() != jobs_dir.resolve():
        return None
    return target


def purge_expired(store: JobStore, now: datetime | None = None) -> list[str]:
    """Remove dirs of due jobs and mark them expired. Returns the ids marked expired."""
    purged: list[str] = []
    for job in store.due_for_expiry(now):
        target = _safe_job_dir(store.jobs_dir, job.id)
        if target is None:
            log.error("retention: refusing unsafe job id %r; nothing deleted", job.id)
            continue
        try:
            if target.is_symlink():
                target.unlink()
            elif target.is_dir():
                shutil.rmtree(target)
        except OSError:
            log.exception("retention: could not delete %s; will retry", target)
            continue
        if store.mark_expired(job.id):
            purged.append(job.id)
    return purged


class RetentionThread:
    """Runs :func:`purge_expired` immediately and then every ``interval`` seconds."""

    def __init__(self, store: JobStore, interval: float = INTERVAL_SECONDS) -> None:
        self._store = store
        self._interval = interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="meteoman-retention", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=10)

    def _run(self) -> None:
        while True:
            try:
                purge_expired(self._store)
            except Exception:
                log.exception("retention pass failed")
            if self._stop.wait(self._interval):
                return
