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
