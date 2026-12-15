"""Independent round-1 tester checks for T36 (AC11 harness). Offline, no EnergyPlus."""

from __future__ import annotations

import copy
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "ddy_profile_check_r1", ROOT / "scripts" / "ddy_profile_check.py"
)
dpc = importlib.util.module_from_spec(_spec)
sys.modules["ddy_profile_check_r1"] = dpc
_spec.loader.exec_module(dpc)

REFS = ROOT / "tests/fixtures/ddy/eplus_reference"
CI = ROOT / ".github/workflows/ci.yml"


def _swap_rows_hours(src: Path, dst: Path, i: int, j: int) -> None:
    lines = src.read_text().splitlines()
    a, b = lines[i].split(","), lines[j].split(",")
    a[1], b[1] = b[1], a[1]
    lines[i], lines[j] = ",".join(a), ",".join(b)
    dst.write_text("\n".join(lines) + "\n")


def test_committed_references_load():
    for f in sorted(REFS.glob("*_ts*.csv")):
        days = dpc.read_reference_csv(f)
        assert days and all(len(v) == 24 for d in days.values() for v in d.values())


def test_swapped_hour_labels_rejected(tmp_path):
    out = tmp_path / "north_ts1.csv"
    _swap_rows_hours(REFS / "north_ts1.csv", out, 2, 3)  # file lines 3 and 4 = rows 2,3 of data
    with pytest.raises(ValueError, match=r"north_ts1\.csv.*row \d+"):
        dpc.read_reference_csv(out)


def test_whole_rows_swapped_rejected(tmp_path):
    lines = (REFS / "south_ts4.csv").read_text().splitlines()
    lines[2], lines[3] = lines[3], lines[2]
    out = tmp_path / "south_ts4.csv"
    out.write_text("\n".join(lines) + "\n")
    with pytest.raises(ValueError):
        dpc.read_reference_csv(out)


def test_gate_fails_on_5e5_pa_change():
    ref = dpc.read_reference_csv(REFS / "north_ts1.csv")
    env = sorted(ref)[0]
    fresh = copy.deepcopy(ref)
    fresh[env]["pressure"][0] += 0.00005
    assert dpc.compare_days(ref, fresh, "x") != []
    assert len(dpc.compare_days(ref, fresh, "x")) == 1


def test_gate_passes_on_5e10_change_and_identity():
    ref = dpc.read_reference_csv(REFS / "north_ts1.csv")
    assert dpc.compare_days(ref, copy.deepcopy(ref), "x") == []
    env = sorted(ref)[0]
    fresh = copy.deepcopy(ref)
    fresh[env]["pressure"][0] += 5e-10
    assert dpc.compare_days(ref, fresh, "x") == []


def test_gate_absolute_not_relative_for_large_values():
    # pressure ~83400 Pa: a relative 1e-9 would allow 8e-5; absolute must not.
    ref = dpc.read_reference_csv(REFS / "north_ts1.csv")
    env = sorted(ref)[0]
    fresh = copy.deepcopy(ref)
    fresh[env]["pressure"][5] += 8e-5
    assert dpc.INTEGRITY_TOLERANCE == 1e-9
    assert dpc.compare_days(ref, fresh, "x")


def _step(text: str, name: str) -> str:
    m = re.search(rf"- name: {re.escape(name)}\n(.*?)(?=\n      - name: |\Z)", text, re.S)
    assert m, name
    return m.group(1)


def test_ci_eplus_steps_run_after_failed_tests():
    text = CI.read_text()
    assert "id: tests" in _step(text, "Tests")
    for name in ("Cache EnergyPlus", "Download EnergyPlus", "EnergyPlus check"):
        cond = re.search(r"if: (.*)", _step(text, name)).group(1)
        assert "!cancelled()" in cond, name
        assert "steps.tests.outcome != 'skipped'" in cond, name
        assert "success()" not in cond
    assert "failure()" in re.search(
        r"if: (.*)", _step(text, "Upload fresh EnergyPlus references")
    ).group(1)
    assert len(re.findall(r"^  ci:", text, re.M)) == 1
    assert "timeout-minutes: 15" in text


def test_readme_unchanged_against_main():
    r = subprocess.run(
        ["git", "diff", "--quiet", "origin/main...HEAD", "--", "README.md"], cwd=ROOT
    )
    if r.returncode not in (0, 1):
        pytest.skip("origin/main not available")
    assert r.returncode == 0
