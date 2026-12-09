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
