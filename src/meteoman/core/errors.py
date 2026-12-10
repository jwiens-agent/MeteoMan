"""Exceptions shared across MeteoMan."""


class MeteoManError(Exception):
    """Base class for every error MeteoMan raises on purpose."""


class DataDirMissing(MeteoManError):
    """The data directory (or the cache root) does not exist and is never created."""

    def __init__(self, path: object) -> None:
        self.path = str(path)
        super().__init__(
            f"MeteoMan data directory {self.path} does not exist. "
            "If it is on the external drive, the drive may be unplugged. "
            "Set METEOMAN_DATA_DIR."
        )


class CacheError(MeteoManError):
    """A raw-cache operation failed."""


class InvalidCacheKey(CacheError, ValueError):
    """A cache source or key is empty or could escape the cache root."""


class SourceUnavailable(MeteoManError):
    """A data source could not deliver; the pipeline falls back to another source."""
