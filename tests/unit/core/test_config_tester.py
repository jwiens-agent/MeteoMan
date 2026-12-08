"""Tester: independent checks of the T2 data-dir rule (never create, message content)."""

from pathlib import Path

import pytest

from meteoman.core.config import Settings
from meteoman.core.errors import DataDirMissing


def test_missing_data_dir_message_and_not_created(tmp_path: Path) -> None:
    target = tmp_path / "unplugged" / "MeteoMan"
    with pytest.raises(DataDirMissing) as ei:
        Settings.from_env({"METEOMAN_DATA_DIR": str(target)}, cwd=tmp_path)
    assert str(target) in str(ei.value)
    assert "drive may be unplugged" in str(ei.value)
    assert not target.exists()
    assert not target.parent.exists()
    assert list(tmp_path.iterdir()) == []


def test_default_external_missing_does_not_create(tmp_path: Path) -> None:
    with pytest.raises(DataDirMissing) as ei:
        Settings.from_env({}, cwd=tmp_path)
    assert str(tmp_path / "external") in str(ei.value)
    assert list(tmp_path.iterdir()) == []


def test_existing_root_does_not_create_subdirs(tmp_path: Path) -> None:
    s = Settings.from_env({"METEOMAN_DATA_DIR": str(tmp_path)}, cwd=tmp_path)
    assert s.cache_dir == tmp_path / "cache" and s.jobs_dir == tmp_path / "jobs"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "env",
    [
        {"METEOMAN_MAX_WORKERS": "0"},
        {"METEOMAN_MAX_WORKERS": "x"},
        {"METEOMAN_RETENTION_DAYS": "-1"},
    ],
)
def test_bad_numbers_rejected(tmp_path: Path, env: dict) -> None:
    with pytest.raises(ValueError):
        Settings.from_env({"METEOMAN_DATA_DIR": str(tmp_path), **env}, cwd=tmp_path)


def test_secret_not_in_repr(tmp_path: Path) -> None:
    s = Settings.from_env({"METEOMAN_DATA_DIR": str(tmp_path), "CDSAPI_KEY": "sekret123"})
    assert "sekret123" not in repr(s)
    assert s.cds_key == "sekret123"
