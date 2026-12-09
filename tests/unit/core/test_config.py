from pathlib import Path

import pytest

from meteoman.core.config import Settings, SettingsError
from meteoman.core.errors import DataDirMissing


def test_missing_data_dir_raises_and_is_not_created(tmp_path):
    missing = tmp_path / "Volumes" / "drive" / "MeteoMan"
    with pytest.raises(DataDirMissing) as exc:
        Settings.from_env({"METEOMAN_DATA_DIR": str(missing)}, cwd=tmp_path)
    msg = str(exc.value)
    assert str(missing) in msg
    assert "drive may be unplugged" in msg
    assert "Set METEOMAN_DATA_DIR" in msg
    assert not missing.exists()
    assert not missing.parent.exists()
    assert not (tmp_path / "Volumes").exists()


def test_no_env_and_no_external_dir_is_startup_error(tmp_path):
    with pytest.raises(DataDirMissing) as exc:
        Settings.from_env({}, cwd=tmp_path)
    assert str(tmp_path / "external") in str(exc.value)
    assert not (tmp_path / "external").exists()
    assert list(tmp_path.iterdir()) == []


def test_default_is_external_in_cwd_when_it_exists(tmp_path):
    (tmp_path / "external").mkdir()
    s = Settings.from_env({}, cwd=tmp_path)
    assert s.data_dir == tmp_path / "external"
    assert s.cache_dir == tmp_path / "external" / "cache"
    assert s.jobs_dir == tmp_path / "external" / "jobs"
    assert not s.cache_dir.exists()  # from_env never creates anything


def test_data_dir_file_not_directory(tmp_path):
    f = tmp_path / "afile"
    f.write_text("x")
    with pytest.raises(DataDirMissing):
        Settings.from_env({"METEOMAN_DATA_DIR": str(f)}, cwd=tmp_path)


def test_defaults(tmp_path):
    s = Settings.from_env({"METEOMAN_DATA_DIR": str(tmp_path)}, cwd=Path("/nonexistent"))
    assert s.data_dir == tmp_path
    assert s.retention_days == 7
    assert s.max_workers == 1
    assert s.fake_sources is False
    assert s.tile_url == "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    assert s.cds_url == "https://cds.climate.copernicus.eu/api"
    assert s.cds_key is None
    assert s.energyplus_dir is None
    assert s.external_dir == Path("/Volumes/Samsung USB/hermes/data/MeteoMan")


def test_overrides(tmp_path):
    env = {
        "METEOMAN_DATA_DIR": str(tmp_path),
        "METEOMAN_CACHE_DIR": str(tmp_path / "c2"),
        "METEOMAN_JOBS_DIR": str(tmp_path / "j2"),
        "METEOMAN_RETENTION_DAYS": "30",
        "METEOMAN_MAX_WORKERS": "4",
        "METEOMAN_FAKE_SOURCES": "1",
        "METEOMAN_TILE_URL": "https://t/{z}/{x}/{y}",
        "METEOMAN_TILE_ATTRIBUTION": "attr",
        "CDSAPI_URL": "https://cds.example/api",
        "CDSAPI_KEY": "secret-key",
        "ENERGYPLUS_DIR": "/opt/eplus",
        "METEOMAN_EXTERNAL_DIR": "/somewhere",
    }
    s = Settings.from_env(env, cwd=tmp_path)
    assert s.cache_dir == tmp_path / "c2"
    assert s.jobs_dir == tmp_path / "j2"
    assert (s.retention_days, s.max_workers, s.fake_sources) == (30, 4, True)
    assert (s.tile_url, s.tile_attribution) == ("https://t/{z}/{x}/{y}", "attr")
    assert (s.cds_url, s.cds_key) == ("https://cds.example/api", "secret-key")
    assert s.energyplus_dir == Path("/opt/eplus")
    assert s.external_dir == Path("/somewhere")
    assert "secret-key" not in repr(s)


def test_fake_sources_only_for_one(tmp_path):
    for val, expected in (("1", True), ("0", False), ("true", False), ("", False)):
        env = {"METEOMAN_DATA_DIR": str(tmp_path), "METEOMAN_FAKE_SOURCES": val}
        assert Settings.from_env(env).fake_sources is expected


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("METEOMAN_MAX_WORKERS", "0"),
        ("METEOMAN_MAX_WORKERS", "many"),
        ("METEOMAN_RETENTION_DAYS", "-1"),
    ],
)
def test_bad_numbers(tmp_path, name, value):
    with pytest.raises(SettingsError, match=name):
        Settings.from_env({"METEOMAN_DATA_DIR": str(tmp_path), name: value})


def test_relative_data_dir_resolved_against_cwd(tmp_path):
    (tmp_path / "data").mkdir()
    s = Settings.from_env({"METEOMAN_DATA_DIR": "data"}, cwd=tmp_path)
    assert s.data_dir == tmp_path / "data"


def test_from_env_reads_os_environ(tmp_path, monkeypatch):
    monkeypatch.setenv("METEOMAN_DATA_DIR", str(tmp_path))
    assert Settings.from_env().data_dir == tmp_path


def test_ensure_dirs_creates_only_cache_and_jobs(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    s = Settings.from_env({"METEOMAN_DATA_DIR": str(root)})
    s.ensure_dirs()
    s.ensure_dirs()  # idempotent
    assert sorted(p.name for p in root.iterdir()) == ["cache", "jobs"]


def test_ensure_dirs_never_creates_parents(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    s = Settings.from_env(
        {"METEOMAN_DATA_DIR": str(root), "METEOMAN_CACHE_DIR": str(tmp_path / "x" / "y" / "cache")}
    )
    with pytest.raises(DataDirMissing):
        s.ensure_dirs()
    assert not (tmp_path / "x").exists()


def test_ensure_dirs_fails_if_root_vanished(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    s = Settings.from_env({"METEOMAN_DATA_DIR": str(root)})
    root.rmdir()
    with pytest.raises(DataDirMissing):
        s.ensure_dirs()
    assert not root.exists()


def test_relative_cache_and_jobs_dirs_resolved_against_cwd(tmp_path):
    (tmp_path / "data").mkdir()
    env = {
        "METEOMAN_DATA_DIR": "data",
        "METEOMAN_CACHE_DIR": "c/raw",
        "METEOMAN_JOBS_DIR": "j",
    }
    s = Settings.from_env(env, cwd=tmp_path)
    assert s.cache_dir == tmp_path / "c" / "raw"
    assert s.jobs_dir == tmp_path / "j"
