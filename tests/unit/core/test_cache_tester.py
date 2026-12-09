"""Tester: independent checks of RawCache acceptance criteria."""

import gzip
import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from meteoman.core.cache import RawCache
from meteoman.core.errors import DataDirMissing, InvalidCacheKey


def _tree(p: Path) -> set[str]:
    return {str(x.relative_to(p)) for x in p.rglob("*")}


def test_round_trip_gzip_sidecar(tmp_path: Path) -> None:
    c = RawCache(tmp_path)
    payload = b"hello,world\n" * 100
    c.put("ghcnh", "USW00094846", 2023, payload, {"url": "http://x/y"})
    gz = tmp_path / "ghcnh" / "USW00094846" / "2023.gz"
    assert gz.read_bytes()[:2] == b"\x1f\x8b"
    assert gzip.decompress(gz.read_bytes()) == payload
    side = json.loads((tmp_path / "ghcnh" / "USW00094846" / "2023.json").read_text())
    assert side["sha256"] == hashlib.sha256(payload).hexdigest()
    assert side["url"] == "http://x/y"
    assert datetime.fromisoformat(side["retrieved_utc"]).tzinfo is not None
    assert c.get("ghcnh", "USW00094846", 2023, None) == payload
    assert c.get("ghcnh", "USW00094846", 2022, None) is None


def test_no_temp_files_and_atomic_failure(tmp_path: Path, monkeypatch) -> None:
    c = RawCache(tmp_path)
    c.put("s", "k", 2020, b"old", {})
    monkeypatch.setattr(os, "replace", lambda *a, **k: (_ for _ in ()).throw(OSError("boom")))
    with pytest.raises(OSError):
        c.put("s", "k", 2020, b"new", {})
    monkeypatch.undo()
    assert not [n for n in _tree(tmp_path) if n.endswith(".tmp")]
    assert c.get("s", "k", 2020, None) == b"old"
    c.put("s", "k", 2021, b"x", {})
    assert not [n for n in _tree(tmp_path) if n.endswith(".tmp")]


def test_expiry(tmp_path: Path) -> None:
    c = RawCache(tmp_path)
    old = (datetime.now(UTC) - timedelta(hours=30)).isoformat()
    c.put("s", "k", 2020, b"data", {"retrieved_utc": old})
    assert c.get("s", "k", 2020, timedelta(hours=24)) is None
    assert c.get("s", "k", 2020, timedelta(days=2)) == b"data"
    assert c.get("s", "k", 2020, None) == b"data"


def test_corrupt_entries_are_misses(tmp_path: Path) -> None:
    c = RawCache(tmp_path)
    c.put("s", "k", 2020, b"data", {})
    d = tmp_path / "s" / "k"
    (d / "2020.gz").write_bytes(gzip.compress(b"tampered"))
    assert c.get("s", "k", 2020, None) is None
    (d / "2020.gz").write_bytes(b"not gzip")
    assert c.get("s", "k", 2020, None) is None
    c.put("s", "k", 2021, b"data", {})
    (d / "2021.json").write_text("{nope")
    assert c.get("s", "k", 2021, None) is None
    (d / "2021.json").unlink()
    assert c.get("s", "k", 2021, None) is None


def test_listing_ignores_appledouble(tmp_path: Path) -> None:
    c = RawCache(tmp_path)
    c.put("s", "k", 2020, b"a", {})
    c.put("s", "k", 2022, b"b", {})
    for p in (tmp_path / "s" / "k", tmp_path / "s"):
        (p / "._2021.gz").write_bytes(b"x")
        (p / "._junk").write_bytes(b"x")
    (tmp_path / "._s").write_bytes(b"x")
    (tmp_path / "s" / "._dir").mkdir()
    assert c.years("s", "k") == [2020, 2022]
    assert c.keys("s") == ["k"]


BAD = ["..", "../x", "x/..", "a/b", "a\\b", "/abs", "", ".", ".hidden", "._x", "a..b", "a\x00b"]


@pytest.mark.parametrize("bad", BAD)
def test_traversal_rejected_nothing_created(tmp_path: Path, bad: str) -> None:
    root = tmp_path / "root"
    root.mkdir()
    c = RawCache(root)
    for args in ((bad, "k"), ("s", bad)):
        with pytest.raises(InvalidCacheKey):
            c.put(*args, 2020, b"x", {})
        with pytest.raises(InvalidCacheKey):
            c.get(*args, 2020, None)
    assert _tree(tmp_path) == {"root"}


def test_negative_coordinate_key_ok(tmp_path: Path) -> None:
    c = RawCache(tmp_path)
    c.put("era5", "-33.9_151.2", 2020, b"z", {})
    assert c.get("era5", "-33.9_151.2", 2020, None) == b"z"


def test_missing_root_not_created(tmp_path: Path) -> None:
    missing = tmp_path / "a" / "b" / "cache"
    with pytest.raises(DataDirMissing):
        RawCache(missing)
    assert not (tmp_path / "a").exists()
