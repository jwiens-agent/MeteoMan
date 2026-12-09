"""SQLite job store at ``<jobs_dir>/jobs.sqlite`` (stdlib ``sqlite3`` only).

Every operation opens a short-lived connection, so the store is safe to use from the API
threads, the progress-listener thread and the retention thread at once. All timestamps are
UTC, ISO-8601 with ``Z`` (they sort lexicographically). Every state change is a guarded
UPDATE, so a late message can never move a job backwards.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any

DB_NAME = "jobs.sqlite"
ERROR_MAX_CHARS = 1000
INTERRUPTED = "interrupted"
_TS_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    EXPIRED = "expired"


_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    product TEXT NOT NULL,
    request TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('queued','running','succeeded','failed','expired')),
    stage TEXT,
    progress REAL NOT NULL DEFAULT 0,
    error TEXT,
    warnings TEXT NOT NULL DEFAULT '[]',
    created TEXT NOT NULL,
    started TEXT,
    finished TEXT,
    expires TEXT
)
"""
_COLUMNS = (
    "id, product, request, state, stage, progress, error, warnings, created, started, "
    "finished, expires"
)


def utcnow() -> datetime:
    return datetime.now(UTC)


def _ts(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime(_TS_FORMAT)


def _parse(s: str | None) -> datetime | None:
    return datetime.strptime(s, _TS_FORMAT).replace(tzinfo=UTC) if s else None


def clean_error(message: str) -> str:
    """Stripped, capped error text. Callers pass the exception message, never a traceback."""
    text = (message or "").strip()
    return text[:ERROR_MAX_CHARS] or "job failed"


@dataclass(frozen=True)
class Job:
    id: str
    product: str
    request: dict[str, Any]
    state: JobState
    stage: str | None
    progress: float
    error: str | None
    warnings: list[dict[str, Any]] = field(default_factory=list)
    created: datetime | None = None
    started: datetime | None = None
    finished: datetime | None = None
    expires: datetime | None = None


def _row_to_job(row: tuple[Any, ...]) -> Job:
    return Job(
        id=row[0],
        product=row[1],
        request=json.loads(row[2]),
        state=JobState(row[3]),
        stage=row[4],
        progress=row[5],
        error=row[6],
        warnings=json.loads(row[7]),
        created=_parse(row[8]),
        started=_parse(row[9]),
        finished=_parse(row[10]),
        expires=_parse(row[11]),
    )


class JobStore:
    def __init__(self, jobs_dir: Path, retention_days: int = 7) -> None:
        self.jobs_dir = Path(jobs_dir)
        self.retention_days = retention_days
        self.jobs_dir.mkdir(exist_ok=True)  # one level only, never the parents
        self.db_path = self.jobs_dir / DB_NAME
        with closing(self._conn()) as c, c:
            c.execute(_SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=30)

    def _exec(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with closing(self._conn()) as c, c:
            return c.execute(sql, params).rowcount

    def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[Job]:
        with closing(self._conn()) as c:
            return [_row_to_job(r) for r in c.execute(sql, params).fetchall()]

    def _expiry(self, now: datetime) -> str:
        return _ts(now + timedelta(days=self.retention_days))

    # -- creation / reads ---------------------------------------------------------------
    def create(self, product: str, request: dict[str, Any], now: datetime | None = None) -> Job:
        job_id = str(uuid.uuid4())
        self._exec(
            f"INSERT INTO jobs ({_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                job_id,
                product,
                json.dumps(request),
                JobState.QUEUED.value,
                None,
                0.0,
                None,
                "[]",
                _ts(now or utcnow()),
                None,
                None,
                None,
            ),
        )
        job = self.get(job_id)
        assert job is not None
        return job

    def get(self, job_id: str) -> Job | None:
        rows = self._query(f"SELECT {_COLUMNS} FROM jobs WHERE id = ?", (job_id,))
        return rows[0] if rows else None

    def list(self, state: JobState | None = None) -> list[Job]:
        if state is None:
            return self._query(f"SELECT {_COLUMNS} FROM jobs ORDER BY created, id")
        return self._query(
            f"SELECT {_COLUMNS} FROM jobs WHERE state = ? ORDER BY created, id", (state.value,)
        )

    def job_dir(self, job_id: str) -> Path:
        return self.jobs_dir / job_id

    # -- transitions --------------------------------------------------------------------
    def mark_running(self, job_id: str, now: datetime | None = None) -> bool:
        return (
            self._exec(
                "UPDATE jobs SET state = ?, started = ? WHERE id = ? AND state = ?",
                (JobState.RUNNING.value, _ts(now or utcnow()), job_id, JobState.QUEUED.value),
            )
            > 0
        )

    def update_progress(self, job_id: str, stage: str, progress: float) -> bool:
        """Set stage/progress of a *running* job; progress never decreases, stays in [0, 1]."""
        p = min(1.0, max(0.0, float(progress)))
        return (
            self._exec(
                "UPDATE jobs SET stage = ?, progress = MAX(progress, ?) WHERE id = ? AND state = ?",
                (stage, p, job_id, JobState.RUNNING.value),
            )
            > 0
        )

    def mark_succeeded(
        self, job_id: str, warnings: list[dict[str, Any]] | None = None, now: datetime | None = None
    ) -> bool:
        now = now or utcnow()
        return (
            self._exec(
                "UPDATE jobs SET state = ?, progress = 1.0, stage = 'done', warnings = ?, "
                "started = COALESCE(started, ?), finished = ?, expires = ? "
                "WHERE id = ? AND state IN (?, ?)",
                (
                    JobState.SUCCEEDED.value,
                    json.dumps(warnings or []),
                    _ts(now),
                    _ts(now),
                    self._expiry(now),
                    job_id,
                    JobState.QUEUED.value,
                    JobState.RUNNING.value,
                ),
            )
            > 0
        )

    def mark_failed(self, job_id: str, error: str, now: datetime | None = None) -> bool:
        now = now or utcnow()
        return (
            self._exec(
                "UPDATE jobs SET state = ?, error = ?, finished = ?, expires = ? "
                "WHERE id = ? AND state IN (?, ?)",
                (
                    JobState.FAILED.value,
                    clean_error(error),
                    _ts(now),
                    self._expiry(now),
                    job_id,
                    JobState.QUEUED.value,
                    JobState.RUNNING.value,
                ),
            )
            > 0
        )

    def fail_interrupted(self, now: datetime | None = None) -> int:
        """Startup recovery: ``running`` jobs of a previous process become ``failed``."""
        now = now or utcnow()
        return self._exec(
            "UPDATE jobs SET state = ?, error = ?, finished = ?, expires = ? WHERE state = ?",
            (
                JobState.FAILED.value,
                INTERRUPTED,
                _ts(now),
                self._expiry(now),
                JobState.RUNNING.value,
            ),
        )

    def mark_expired(self, job_id: str) -> bool:
        return (
            self._exec(
                "UPDATE jobs SET state = ? WHERE id = ? AND state IN (?, ?)",
                (
                    JobState.EXPIRED.value,
                    job_id,
                    JobState.SUCCEEDED.value,
                    JobState.FAILED.value,
                ),
            )
            > 0
        )

    def due_for_expiry(self, now: datetime | None = None) -> list[Job]:
        """Finished (succeeded/failed) jobs whose ``expires`` is at or before ``now``."""
        return self._query(
            f"SELECT {_COLUMNS} FROM jobs WHERE state IN (?, ?) AND expires IS NOT NULL "
            "AND expires <= ? ORDER BY expires, id",
            (JobState.SUCCEEDED.value, JobState.FAILED.value, _ts(now or utcnow())),
        )
