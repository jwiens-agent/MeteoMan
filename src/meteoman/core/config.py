"""Settings read from the environment (PLAN §4).

The data directory is never created by MeteoMan, nor any parent of it. Only ``cache/`` and
``jobs/`` are created, inside a root that already exists (see :meth:`Settings.ensure_dirs`).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from meteoman.core.errors import DataDirMissing, MeteoManError

DEFAULT_EXTERNAL_DIR = "/Volumes/Samsung USB/hermes/data/MeteoMan"
DEFAULT_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
DEFAULT_TILE_ATTRIBUTION = "© OpenStreetMap contributors"
DEFAULT_CDS_URL = "https://cds.climate.copernicus.eu/api"


class SettingsError(MeteoManError, ValueError):
    """An environment variable has an unusable value."""


def _int(env: Mapping[str, str], name: str, default: int, minimum: int) -> int:
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise SettingsError(f"{name} must be an integer, got {raw!r}") from None
    if value < minimum:
        raise SettingsError(f"{name} must be >= {minimum}, got {value}")
    return value


def _opt_path(env: Mapping[str, str], name: str) -> Path | None:
    raw = env.get(name)
    return Path(raw).expanduser() if raw and raw.strip() else None


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    cache_dir: Path
    jobs_dir: Path
    retention_days: int = 7
    upload_retention_hours: int = 24  # METEOMAN_UPLOAD_RETENTION_HOURS (>= 1)
    max_workers: int = 1
    fake_sources: bool = False
    tile_url: str = DEFAULT_TILE_URL
    tile_attribution: str = DEFAULT_TILE_ATTRIBUTION
    cds_url: str = DEFAULT_CDS_URL
    cds_key: str | None = field(default=None, repr=False)  # secret: never printed
    energyplus_dir: Path | None = None
    external_dir: Path = Path(DEFAULT_EXTERNAL_DIR)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, cwd: Path | None = None) -> Settings:
        """Build settings from ``env`` (default ``os.environ``).

        Data dir: ``METEOMAN_DATA_DIR``, else ``<cwd>/external`` if it exists, else
        :class:`DataDirMissing`. A configured directory that does not exist also raises
        :class:`DataDirMissing`. Nothing is created.
        """
        env = os.environ if env is None else env
        base = Path.cwd() if cwd is None else Path(cwd)

        configured = _opt_path(env, "METEOMAN_DATA_DIR")
        if configured is not None:
            data_dir = configured if configured.is_absolute() else base / configured
        else:
            data_dir = base / "external"
        if not data_dir.is_dir():
            raise DataDirMissing(data_dir)

        cache_dir = _opt_path(env, "METEOMAN_CACHE_DIR") or data_dir / "cache"
        jobs_dir = _opt_path(env, "METEOMAN_JOBS_DIR") or data_dir / "jobs"
        if not cache_dir.is_absolute():
            cache_dir = base / cache_dir
        if not jobs_dir.is_absolute():
            jobs_dir = base / jobs_dir
        return cls(
            data_dir=data_dir,
            cache_dir=cache_dir,
            jobs_dir=jobs_dir,
            retention_days=_int(env, "METEOMAN_RETENTION_DAYS", 7, 0),
            upload_retention_hours=_int(env, "METEOMAN_UPLOAD_RETENTION_HOURS", 24, 1),
            max_workers=_int(env, "METEOMAN_MAX_WORKERS", 1, 1),
            fake_sources=env.get("METEOMAN_FAKE_SOURCES", "").strip() == "1",
            tile_url=env.get("METEOMAN_TILE_URL") or DEFAULT_TILE_URL,
            tile_attribution=env.get("METEOMAN_TILE_ATTRIBUTION") or DEFAULT_TILE_ATTRIBUTION,
            cds_url=env.get("CDSAPI_URL") or DEFAULT_CDS_URL,
            cds_key=env.get("CDSAPI_KEY") or None,
            energyplus_dir=_opt_path(env, "ENERGYPLUS_DIR"),
            external_dir=_opt_path(env, "METEOMAN_EXTERNAL_DIR") or Path(DEFAULT_EXTERNAL_DIR),
        )

    def ensure_dirs(self) -> None:
        """Create ``cache_dir`` and ``jobs_dir`` (one level only, never their parents)."""
        if not self.data_dir.is_dir():
            raise DataDirMissing(self.data_dir)
        for d in (self.cache_dir, self.jobs_dir):
            if not d.parent.is_dir():
                raise DataDirMissing(d.parent)
            d.mkdir(exist_ok=True)
