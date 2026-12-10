import gzip
import hashlib
import json
import os
from datetime import UTC, datetime, timedelta

import pytest

from meteoman.core.cache import RawCache, max_age_for_year
from meteoman.core.errors import DataDirMissing, InvalidCacheKey


@pytest.fixture
def cache(tmp_path):
    root = tmp_path / "cache"
    root.mkdir()
    return RawCache(root)


def test_round_trip_bytes(cache):
    payload = b"a|b|c\n1|2|3\n" * 100
    cache.put("ghcnh", "USW00094846", 2023, payload, {"url": "https://x/y"})
    assert cache.get("ghcnh", "USW00094846", 2023, None) == payload
    assert cache.get("ghcnh", "USW00094846", 2022, None) is None
    assert cache.get("ghcnh", "OTHER", 2023, None) is None


def test_gzip_on_disk_and_sidecar(cache):
    payload = b"hello world " * 50
    cache.put("era5", "41.98_-87.90", 2020, payload, {"url": "https://u", "dataset": "d"})
    d = cache.root / "era5" / "41.98_-87.90"
    assert gzip.decompress((d / "2020.gz").read_bytes()) == payload
    assert (d / "2020.gz").read_bytes()[:2] == b"\x1f\x8b"
    meta = json.loads((d / "2020.json").read_text())
    assert meta["sha256"] == hashlib.sha256(payload).hexdigest()
    assert meta["url"] == "https://u"
    assert meta["dataset"] == "d"
    assert datetime.fromisoformat(meta["retrieved_utc"]).tzinfo is not None
    assert cache.sidecar("era5", "41.98_-87.90", 2020) == meta
    assert cache.sidecar("era5", "41.98_-87.90", 1999) is None


def test_atomic_write_leaves_no_temp_files_and_cleans_up_on_failure(cache, monkeypatch):
    cache.put("s", "k", 2020, b"x", {})
    assert sorted(p.name for p in (cache.root / "s" / "k").iterdir()) == ["2020.gz", "2020.json"]

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        cache.put("s", "k", 2021, b"y", {})
    monkeypatch.undo()
    assert sorted(p.name for p in (cache.root / "s" / "k").iterdir()) == ["2020.gz", "2020.json"]
    assert cache.get("s", "k", 2021, None) is None


def test_overwrite_replaces_entry(cache):
    cache.put("s", "k", 2020, b"old", {})
    cache.put("s", "k", 2020, b"new", {})
    assert cache.get("s", "k", 2020, None) == b"new"


def test_max_age_expiry(cache):
    old = (datetime.now(UTC) - timedelta(hours=30)).isoformat()
    cache.put("s", "k", 2024, b"data", {"retrieved_utc": old})
    assert cache.get("s", "k", 2024, None) == b"data"
    assert cache.get("s", "k", 2024, timedelta(days=2)) == b"data"
    assert cache.get("s", "k", 2024, timedelta(hours=24)) is None
    cache.put("s", "k", 2024, b"fresh", {})
    assert cache.get("s", "k", 2024, timedelta(hours=24)) == b"fresh"


def test_corrupt_entries_are_misses(cache):
    cache.put("s", "k", 2020, b"data", {})
    d = cache.root / "s" / "k"
    (d / "2020.gz").write_bytes(gzip.compress(b"tampered"))
    assert cache.get("s", "k", 2020, None) is None  # sha256 mismatch
    (d / "2020.gz").write_bytes(b"not gzip")
    assert cache.get("s", "k", 2020, None) is None
    cache.put("s", "k", 2021, b"data", {})
    (d / "2021.json").write_text("{not json")
    assert cache.get("s", "k", 2021, None) is None
    cache.put("s", "k", 2022, b"data", {})
    (d / "2022.json").unlink()
    assert cache.get("s", "k", 2022, None) is None


@pytest.mark.parametrize(
    "bad",
    ["..", "../x", "a/b", "a\\b", "/abs", "", ".", ".hidden", "._x", "a..b", "a\x00b", "x/../y"],
)
def test_rejects_path_traversal_keys(cache, bad):
    for args in ((bad, "k"), ("s", bad)):
        with pytest.raises(InvalidCacheKey):
            cache.put(*args, 2020, b"x", {})
        with pytest.raises(InvalidCacheKey):
            cache.get(*args, 2020, None)
    assert [p.name for p in cache.root.parent.iterdir()] == ["cache"]
    assert list(cache.root.iterdir()) == []


@pytest.mark.parametrize("bad_year", [-1, 10000, "2020", 2020.0, True, None])
def test_rejects_bad_year(cache, bad_year):
    with pytest.raises(InvalidCacheKey):
        cache.get("s", "k", bad_year, None)


def test_listing_ignores_dot_underscore_files(cache):
    cache.put("s", "k", 2020, b"a", {})
    cache.put("s", "k", 2018, b"b", {})
    d = cache.root / "s" / "k"
    for name in ("._2020.gz", "._2020.json", "._2019.gz", "._2019.json"):
        (d / name).write_bytes(b"\x00\x05\x16\x07 AppleDouble")
    (cache.root / "s" / "._k").write_bytes(b"junk")
    (cache.root / "._s").write_bytes(b"junk")
    assert cache.years("s", "k") == [2018, 2020]
    assert cache.keys("s") == ["k"]
    assert cache.years("s", "missing") == []
    assert cache.keys("missing") == []


def test_years_requires_both_files(cache):
    cache.put("s", "k", 2020, b"a", {})
    (cache.root / "s" / "k" / "2020.json").unlink()
    assert cache.years("s", "k") == []


def test_root_must_exist_and_is_never_created(tmp_path):
    missing = tmp_path / "no" / "such" / "cache"
    with pytest.raises(DataDirMissing):
        RawCache(missing)
    assert not missing.exists()
    assert not (tmp_path / "no").exists()


def test_put_creates_only_below_root(cache, tmp_path):
    cache.put("newsrc", "newkey", 2020, b"x", {})
    assert (cache.root / "newsrc" / "newkey" / "2020.gz").is_file()


def test_max_age_for_year_d10():
    now = datetime(2026, 12, 8, tzinfo=UTC)
    assert max_age_for_year(2024, now) is None
    assert max_age_for_year(2025, now) is None  # ended 2026-01-01, 341 days ago
    assert max_age_for_year(2026, now) == timedelta(hours=24)
    # boundary: year ended exactly 90 days ago is still "recent", 91 days is permanent
    end = datetime(2026, 1, 1, tzinfo=UTC)
    assert max_age_for_year(2025, end + timedelta(days=90)) == timedelta(hours=24)
    assert max_age_for_year(2025, end + timedelta(days=91)) is None


def test_put_never_recreates_missing_root(tmp_path):
    root = tmp_path / "cache"
    root.mkdir()
    c = RawCache(root)
    root.rmdir()
    with pytest.raises(DataDirMissing):
        c.put("s", "k", 2020, b"data", {})
    assert not root.exists()


def test_corrupt_deflate_body_is_a_miss(cache):
    cache.put("s", "k", 2020, b"hello world " * 200, {})
    gz = cache.root / "s" / "k" / "2020.gz"
    raw = bytearray(gz.read_bytes())
    for i in range(14, 24):  # inside the deflate stream, past the 10-byte gzip header
        raw[i] ^= 0xFF
    gz.write_bytes(bytes(raw))
    assert cache.get("s", "k", 2020, None) is None


def test_entry_max_age_is_judged_from_retrieval_not_from_now():
    from datetime import UTC, datetime, timedelta

    from meteoman.core.cache import RECENT_MAX_AGE, entry_max_age

    # year 2026 + 120 d latency is final on 2027-04-30; permanent 90 d later (2027-07-30)
    before = datetime(2027, 7, 29, tzinfo=UTC)
    after = datetime(2027, 7, 31, tzinfo=UTC)
    assert entry_max_age(2026, before, 120) == RECENT_MAX_AGE
    assert entry_max_age(2026, after, 120) is None
    assert entry_max_age(2026, after, 0) is None
    assert entry_max_age(2026, datetime(2027, 3, 1, tzinfo=UTC), 0) == RECENT_MAX_AGE
    assert entry_max_age(2026, before, 120, recent=timedelta(hours=1)) == timedelta(hours=1)
    with pytest.raises(ValueError):
        entry_max_age(2026, datetime(2027, 8, 1), 120)
