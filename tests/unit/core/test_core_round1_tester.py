"""Tester probes for T2 fix round 1 (items 1-4)."""

import gzip
import zlib
from pathlib import Path

import pandas as pd
import pytest

from meteoman.core.cache import RawCache
from meteoman.core.config import Settings
from meteoman.core.errors import DataDirMissing
from meteoman.core.model import HourlyData


def test_put_after_root_removed_raises_and_creates_nothing(tmp_path: Path) -> None:
    root = tmp_path / "cache"
    root.mkdir()
    c = RawCache(root)
    root.rmdir()
    with pytest.raises(DataDirMissing):
        c.put("era5", "k", 2020, b"x", {})
    assert not root.exists()
    assert list(tmp_path.iterdir()) == []


def test_put_root_replaced_by_file_raises(tmp_path: Path) -> None:
    root = tmp_path / "cache"
    root.mkdir()
    c = RawCache(root)
    root.rmdir()
    root.write_text("x")
    with pytest.raises(DataDirMissing):
        c.put("era5", "k", 2020, b"x", {})
    assert root.is_file()


def test_put_with_root_creates_source_and_key(tmp_path: Path) -> None:
    c = RawCache(tmp_path)
    c.put("era5", "k", 2020, b"hello", {})
    assert c.get("era5", "k", 2020, None) == b"hello"


@pytest.mark.parametrize("sl", [slice(12, 20), slice(20, 28)])
def test_corrupt_deflate_body_is_miss(tmp_path: Path, sl: slice) -> None:
    c = RawCache(tmp_path)
    c.put("era5", "k", 2020, b"hello world " * 500, {})
    gz = next(tmp_path.rglob("*.gz"))
    b = bytearray(gz.read_bytes())
    assert b[:2] == b"\x1f\x8b"
    for i in range(len(b))[sl]:
        b[i] ^= 0xFF
    gz.write_bytes(bytes(b))
    with pytest.raises((OSError, EOFError, zlib.error)):
        gzip.decompress(bytes(b))
    assert c.get("era5", "k", 2020, None) is None


def test_relative_cache_and_jobs_resolve_against_cwd(tmp_path: Path) -> None:
    (tmp_path / "d").mkdir()
    s = Settings.from_env(
        {"METEOMAN_DATA_DIR": "d", "METEOMAN_CACHE_DIR": "rc", "METEOMAN_JOBS_DIR": "rj"},
        cwd=tmp_path,
    )
    assert s.cache_dir == tmp_path / "rc"
    assert s.jobs_dir == tmp_path / "rj"
    a = Settings.from_env(
        {
            "METEOMAN_DATA_DIR": str(tmp_path / "d"),
            "METEOMAN_CACHE_DIR": str(tmp_path / "abs1"),
            "METEOMAN_JOBS_DIR": str(tmp_path / "abs2"),
        },
        cwd=tmp_path / "d",
    )
    assert a.cache_dir == tmp_path / "abs1" and a.jobs_dir == tmp_path / "abs2"


def test_fill_counts_offset_required() -> None:
    grid = pd.date_range("2020-01-01", periods=3, freq="h", tz="UTC")
    h = HourlyData.empty(grid)
    assert len(h.fill_counts(0.0)) >= 0
    with pytest.raises(TypeError):
        h.fill_counts()  # type: ignore[call-arg]
