"""Raw-data cache (PLAN §1, D10).

Layout: ``<root>/<source>/<key>/<year>.gz`` (gzip payload) and ``<year>.json`` (sidecar with
sha256 of the payload, retrieved_utc and the caller's metadata). Files are written to a temporary
name and renamed, so readers never see a partial file. Names starting with ``.`` (macOS ``._*``
metadata files) are ignored when listing.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import tempfile
import zlib
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from meteoman.core.errors import DataDirMissing, InvalidCacheKey

#: Years that ended more than this long ago never change (D10).
PERMANENT_AFTER = timedelta(days=90)
#: Expiry for newer years (ERA5T / POWER NRT values are revised).
RECENT_MAX_AGE = timedelta(hours=24)

_SAFE = re.compile(r"[A-Za-z0-9+-][A-Za-z0-9._=+@,-]*\Z")


def max_age_for_year(year: int, now: datetime | None = None) -> timedelta | None:
    """D10: ``None`` (never expires) once ``year`` ended > 90 days ago, else 24 h."""
    now = now or datetime.now(UTC)
    year_end = datetime(year + 1, 1, 1, tzinfo=UTC)
    return None if now - year_end > PERMANENT_AFTER else RECENT_MAX_AGE


def entry_max_age(
    year: int, retrieved: datetime, latency_days: int = 0, *, recent: timedelta = RECENT_MAX_AGE
) -> timedelta | None:
    """D10 judged from the entry itself, not from the reader's clock.

    ``None`` (permanent) only if the entry was retrieved more than ``PERMANENT_AFTER`` after
    ``year`` was fully published (year end + ``latency_days``); otherwise ``recent``, counted
    from retrieval. ``retrieved`` must be timezone-aware.
    """
    if retrieved.tzinfo is None:
        raise ValueError("retrieved must be timezone-aware")
    permanent = max_age_for_year(year, retrieved - timedelta(days=latency_days)) is None
    return None if permanent else recent


def _check_part(label: str, value: str) -> str:
    if not isinstance(value, str) or not _SAFE.match(value) or ".." in value:
        raise InvalidCacheKey(f"invalid cache {label} {value!r}: use letters, digits and ._-=+@,")
    return value


class RawCache:
    def __init__(self, root: Path):
        """``root`` must already exist; it is never created (nor any parent)."""
        root = Path(root)
        if not root.is_dir():
            raise DataDirMissing(root)
        self.root = root

    def _paths(self, source: str, key: str, year: int) -> tuple[Path, Path]:
        _check_part("source", source)
        _check_part("key", key)
        if isinstance(year, bool) or not isinstance(year, int) or not 0 <= year <= 9999:
            raise InvalidCacheKey(f"invalid cache year {year!r}")
        base = self.root / source / key
        return base / f"{year}.gz", base / f"{year}.json"

    def get(self, source: str, key: str, year: int, max_age: timedelta | None) -> bytes | None:
        """Payload bytes, or ``None`` on a miss, an expired entry or a corrupt entry."""
        gz_path, meta_path = self._paths(source, key, year)
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            payload = gzip.decompress(gz_path.read_bytes())
        except (OSError, ValueError, EOFError, zlib.error):  # missing, unreadable, bad JSON/gzip
            return None
        if not isinstance(meta, dict):
            return None
        if meta.get("sha256") != hashlib.sha256(payload).hexdigest():
            return None
        if max_age is not None:
            try:
                retrieved = datetime.fromisoformat(meta["retrieved_utc"])
            except (KeyError, TypeError, ValueError):
                return None
            if retrieved.tzinfo is None:
                return None
            if datetime.now(UTC) - retrieved > max_age:
                return None
        return payload

    def put(self, source: str, key: str, year: int, payload: bytes, meta: dict) -> None:
        """Store ``payload`` gzipped plus a sidecar.

        ``meta`` (url, ...) is merged into the sidecar; ``sha256`` is always set here and
        ``retrieved_utc`` defaults to now.
        """
        gz_path, meta_path = self._paths(source, key, year)
        if not self.root.is_dir():  # never recreate the root (PLAN §1, §4)
            raise DataDirMissing(self.root)
        for d in (gz_path.parent.parent, gz_path.parent):  # one level at a time
            d.mkdir(exist_ok=True)
        sidecar = {"url": None, "retrieved_utc": datetime.now(UTC).isoformat(), **meta}
        sidecar["sha256"] = hashlib.sha256(payload).hexdigest()
        sidecar["size_bytes"] = len(payload)
        # Payload first, sidecar last: get() needs both and checks the hash, so an interrupted
        # put never yields a readable but wrong entry.
        self._atomic_write(gz_path, gzip.compress(payload, mtime=0))
        self._atomic_write(meta_path, json.dumps(sidecar, indent=2, default=str).encode())

    @staticmethod
    def _atomic_write(dest: Path, data: bytes) -> None:
        fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, dest)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def sidecar(self, source: str, key: str, year: int) -> dict | None:
        """The stored metadata, or ``None`` when absent."""
        _, meta_path = self._paths(source, key, year)
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def years(self, source: str, key: str) -> list[int]:
        """Cached years (both files present) for ``source``/``key``; ignores ``._*`` files."""
        _check_part("source", source)
        _check_part("key", key)
        base = self.root / source / key
        if not base.is_dir():
            return []
        found = []
        for p in base.iterdir():
            if p.name.startswith(".") or p.suffix != ".gz" or not p.stem.isdigit():
                continue
            if (base / f"{p.stem}.json").is_file():
                found.append(int(p.stem))
        return sorted(found)

    def keys(self, source: str) -> list[str]:
        """Cached keys for ``source``; ignores ``._*`` files."""
        _check_part("source", source)
        base = self.root / source
        if not base.is_dir():
            return []
        return sorted(p.name for p in base.iterdir() if p.is_dir() and not p.name.startswith("."))


#: A ``retrieved_utc`` further ahead of the reader's clock than this is not trusted (clock skew
#: allowance); such an entry is a miss, so a bogus future stamp can never make an entry permanent.
FUTURE_SKEW = timedelta(minutes=5)


def entry_retrieved(
    side: dict | None,
    now: datetime,
    year: int,
    latency_days: int = 0,
    *,
    end: date | None = None,
) -> datetime | None:
    """The entry's ``retrieved_utc`` if the sidecar ``side`` is still a valid hit, else ``None``.

    Misses: no sidecar; ``retrieved_utc`` missing, unparsable or naive; ``retrieved_utc`` more
    than :data:`FUTURE_SKEW` after ``now``; (when ``end`` is given) a sidecar ``end`` that is
    missing, unparsable or earlier than ``end``; or an entry past its D10 age limit
    (:func:`entry_max_age`, judged from the entry's own ``retrieved_utc``).
    """
    if not side:
        return None
    try:
        retrieved = datetime.fromisoformat(str(side["retrieved_utc"]))
        entry_end = date.fromisoformat(str(side["end"])) if end is not None else None
    except (KeyError, ValueError):
        return None
    if retrieved.tzinfo is None or retrieved - now > FUTURE_SKEW:
        return None
    if end is not None and (entry_end is None or entry_end < end):
        return None
    max_age = entry_max_age(year, retrieved, latency_days)
    if max_age is not None and now - retrieved > max_age:
        return None
    return retrieved
