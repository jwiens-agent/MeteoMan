"""Tester checks for T1 acceptance criteria (workflow, deps, markers, GPL end to end)."""

import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())

SECTION5_RUNTIME = {
    "fastapi",
    "starlette",
    "pydantic",
    "uvicorn",
    "python-multipart",
    "httpx",
    "numpy",
    "pandas",
    "pvlib",
    "cdsapi",
    "timezonefinder",
    "tzdata",  # T10 round 1: direct dependency for reproducible D21 zone rules
}
SECTION5_DEV = {"pytest", "ruff", "psychrolib", "pytest-xdist"}  # xdist: T27 round 1 (CI time)


def _names(specs):
    return {re.split(r"[<>=!~\[; ]", s, maxsplit=1)[0].lower() for s in specs}


def test_triggers_only_pull_request_and_workflow_dispatch():
    on_block = re.search(r"^on:\n((?:[ \t]+.*\n|\n)+)", CI, re.M).group(1)
    top_keys = re.findall(r"^  ([a-z_]+):", on_block, re.M)
    assert top_keys == ["pull_request", "workflow_dispatch"]
    assert "push" not in top_keys and "schedule" not in top_keys


def test_paths_ignore_on_pull_request():
    assert re.search(r'paths-ignore:\n\s+- "\*\*/\*\.md"\n\s+- "docs/\*\*"', CI)


def test_concurrency_group_and_cancel():
    assert 'group: "ci-${{ github.event.pull_request.number || github.ref }}"' in CI
    assert "cancel-in-progress: true" in CI


def test_single_job_ci_ubuntu_timeout_no_matrix():
    jobs = CI.split("\njobs:\n", 1)[1]
    assert re.findall(r"^  ([A-Za-z0-9_-]+):", jobs, re.M) == ["ci"]
    assert "runs-on: ubuntu-latest" in jobs
    assert "timeout-minutes: 10" in jobs
    assert "matrix" not in CI


def test_steps_in_required_order():
    order = [
        "actions/checkout",
        "actions/setup-python",
        'python-version: "3.12"',
        "astral-sh/setup-uv",
        "enable-cache: true",
        "cache-dependency-glob: uv.lock",
        "uv sync --locked",
        "ruff check",
        "ruff format --check",
        "scripts/check_licenses.py",
        "uv run pytest",
    ]
    pos = [CI.index(token) for token in order]
    assert pos == sorted(pos)


def test_no_skip_ci_in_workflow():
    # T8 added the EnergyPlus steps on purpose, so only the [skip ci] rule remains.
    assert "[skip ci]" not in CI


def test_runtime_dependencies_exactly_section5():
    assert _names(PYPROJECT["project"]["dependencies"]) == SECTION5_RUNTIME


def test_dev_dependencies_exactly_section5():
    assert _names(PYPROJECT["dependency-groups"]["dev"]) == SECTION5_DEV


def test_python_pin_and_requirement():
    assert (ROOT / ".python-version").read_text().strip() == "3.12"
    assert PYPROJECT["project"]["requires-python"] == ">=3.12"


def test_markers_registered_and_addopts():
    ini = PYPROJECT["tool"]["pytest"]["ini_options"]
    assert ini["addopts"] == "-m 'not live and not external'"
    declared = {m.split(":")[0] for m in ini["markers"]}
    assert declared == {"live", "external", "eplus"}


def test_ruff_config():
    ruff = PYPROJECT["tool"]["ruff"]
    assert ruff["line-length"] == 100
    assert set(ruff["lint"]["select"]) == {"E", "F", "I", "B", "UP"}


def _collect(*extra):
    """Collect only (never executes a test, so no network or EnergyPlus runs)."""
    return subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *extra],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


def test_marked_tests_are_collect_only_and_registered():
    # --strict-markers proves the marker is registered; exit 5 means nothing collected.
    for marker in ("live", "external", "eplus"):
        proc = _collect("-m", marker, "--strict-markers")
        assert proc.returncode in (0, 5), proc.stdout + proc.stderr
        assert " passed" not in proc.stdout and " failed" not in proc.stdout


def test_default_collection_deselects_live_and_external_tests():
    live = _collect("-m", "live", "--strict-markers").stdout
    live_ids = [ln for ln in live.splitlines() if "::" in ln]
    default = _collect()
    assert default.returncode == 0, default.stdout + default.stderr
    assert "deselected" in default.stdout
    default_ids = {ln for ln in default.stdout.splitlines() if "::" in ln}
    assert live_ids, "expected at least one live test to exist"
    assert not default_ids.intersection(live_ids)


def test_real_gpl_dist_info_makes_script_exit_nonzero(tmp_path):
    """End to end: a real (fake) installed GPL distribution on sys.path, no monkeypatching."""
    dist = tmp_path / "evilgpl-1.0.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: evilgpl\nVersion: 1.0\n"
        "License: GPL-3.0-only\n"
        "Classifier: License :: OSI Approved :: GNU General Public License v3 (GPLv3)\n"
    )
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_licenses.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={"PYTHONPATH": str(tmp_path), "PATH": "/usr/bin:/bin"},
    )
    assert proc.returncode != 0
    assert "evilgpl" in proc.stdout + proc.stderr


def test_clean_environment_script_exits_zero_and_lists_packages():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_licenses.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "pytest" in proc.stdout and "numpy" in proc.stdout
    assert re.search(r"OK: \d+ packages checked", proc.stdout)
