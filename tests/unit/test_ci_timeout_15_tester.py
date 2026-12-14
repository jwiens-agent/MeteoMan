"""Tester checks for card t_31f21eb0: CI job timeout raised to 15 minutes."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_ci_job_timeout_is_15():
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    assert re.findall(r"timeout-minutes:\s*(\d+)", ci) == ["15"]


def test_ci_still_single_job_no_matrix():
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    assert "matrix" not in ci
    assert len(re.findall(r"^  [A-Za-z0-9_-]+:\s*$", ci.split("jobs:", 1)[1], re.M)) == 1


def test_plan_has_no_stale_10_minute_ci_limit():
    plan = (ROOT / "docs/PLAN.md").read_text()
    assert "timeout-minutes: 10" not in plan
    assert "under 10 min" not in plan
    assert "≤ 10 min" not in plan
    assert "timeout-minutes: 15" in plan
    assert "CI timeout raised to 15 min (owner, 2026-12-12)" in plan
