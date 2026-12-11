"""Shared pytest configuration.

Markers (live, external, eplus) are registered in pyproject.toml; tests carrying
`live` or `external` are deselected by default through `addopts`.
"""

import pytest


def pytest_sessionfinish(session, exitstatus):
    # Until the first live/external/eplus tests exist, `pytest -m live` selects nothing.
    # That is expected, not a failure, so do not exit with pytest's "no tests" status 5.
    if exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED and session.config.option.markexpr:
        session.exitstatus = pytest.ExitCode.OK


def pytest_configure(config):
    # Third-party deprecations we cannot fix, filtered narrowly by message and module.
    # pvlib still reads DatetimeIndex.dayofyear (renamed day_of_year in Pandas 3).
    config.addinivalue_line(
        "filterwarnings",
        r"ignore:DatetimeIndex\.dayofyear is deprecated:pandas.errors.Pandas4Warning:pvlib\.",
    )
    # importing the legacy `multipart` name (test_smoke) triggers python_multipart's notice;
    # it is attributed to importlib.
    config.addinivalue_line(
        "filterwarnings",
        r"ignore:Please use `import python_multipart` instead\.:"
        r"PendingDeprecationWarning:importlib",
    )


@pytest.fixture
def t32_rules(tmp_path, monkeypatch):
    """The T32 rules: ``restrictions.toml`` with ``non_us_station_mode = true`` (the one TOML edit
    that undoes the v1 "no non-US GHCNh data" decision). For tests of the per-value source-code
    rules and of non-US stations that run in station mode."""
    import re

    from meteoman.stations import restrictions

    text = restrictions.DEFAULT_PATH.read_text(encoding="utf-8")
    flipped, n = re.subn(
        r"(?m)^non_us_station_mode\s*=\s*false\s*$", "non_us_station_mode = true", text
    )
    assert n == 1, "restrictions.toml must hold exactly one non_us_station_mode line"
    path = tmp_path / "restrictions_t32.toml"
    path.write_text(flipped, encoding="utf-8")
    monkeypatch.setattr(restrictions, "DEFAULT_PATH", path)
    return path
