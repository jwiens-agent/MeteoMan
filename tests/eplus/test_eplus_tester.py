"""Tester cases for T8 (EnergyPlus check): the CLI as a real process, edge cases, CI wiring.

Cases that run EnergyPlus use the ``eplus`` marker and skip, naming ENERGYPLUS_DIR, without an
install. The rest need no EnergyPlus.
"""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "eplus_check.py"

_spec = importlib.util.spec_from_file_location(
    "t8_tester_dev_tests", Path(__file__).parent / "test_energyplus.py"
)
dev = importlib.util.module_from_spec(_spec)
sys.modules["t8_tester_dev_tests"] = dev
_spec.loader.exec_module(dev)
chk = dev.chk

generated = dev.generated  # re-export the module-scoped fixture
eplus_dir = dev.eplus_dir


def _run(args, env_dir):
    env = {k: v for k, v in os.environ.items() if k != "ENERGYPLUS_DIR"}
    if env_dir is not None:
        env["ENERGYPLUS_DIR"] = str(env_dir)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *map(str, args)],
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
    )


# ---- no EnergyPlus needed ------------------------------------------------------------------


def test_cli_without_env_var_exits_2_naming_variable(tmp_path):
    f = tmp_path / "x"
    f.write_text("")
    r = _run([f, f], None)
    assert r.returncode == 2
    assert "ENERGYPLUS_DIR" in r.stderr


def test_cli_with_dir_lacking_executable_exits_2(tmp_path):
    f = tmp_path / "x"
    f.write_text("")
    r = _run([f, f], tmp_path)
    assert r.returncode == 2
    assert "energyplus" in (r.stderr + r.stdout).lower()


def test_parse_err_multiline_severe_and_fatal_without_completion():
    err = "   ** Severe  ** a\n   **   ~~~   ** b\n   ** Fatal  ** c\n"
    severe, fatal, warnings, completed = chk.parse_err(err)
    assert severe == ["a | b"] and fatal == ["c"] and warnings == [] and not completed


def test_run_result_not_ok_when_severe_or_incomplete(tmp_path):
    ok = chk.RunResult("r", 0, tmp_path, completed=True)
    assert ok.ok
    assert not chk.RunResult("r", 0, tmp_path, severe=["x"], completed=True).ok
    assert not chk.RunResult("r", 0, tmp_path, completed=False).ok
    assert not chk.RunResult("r", 1, tmp_path, completed=True).ok


def test_eplus_marker_registered_and_tests_marked():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'"eplus:', text)
    src = (ROOT / "tests" / "eplus" / "test_energyplus.py").read_text(encoding="utf-8")
    assert src.count("@needs_eplus") == 3


def test_minimal_idf_has_required_objects():
    idf = (ROOT / "tests" / "eplus" / "minimal.idf").read_text(encoding="utf-8")
    for obj in (
        "Version",
        "Zone",
        "Sizing:Zone",
        "RunPeriod",
        "SimulationControl",
    ):
        assert re.search(rf"^\s*{re.escape(obj)},", idf, re.M | re.I), obj
    assert re.search(r"^\s*Version,\s*26\.2", idf, re.M | re.I)
    assert "ZoneHVAC:IdealLoadsAirSystem" in idf
    assert re.search(r"Yes,\s*!- Do Zone Sizing Calculation", idf)
    assert re.search(r"Yes,\s*!- Do System Sizing Calculation", idf)
    assert re.search(r"1,\s*!- Begin Month", idf) and re.search(r"12,\s*!- End Month", idf)


def test_ci_yaml_wiring():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "skip ci" not in ci.lower()
    assert "matrix" not in ci
    assert "EnergyPlus-26.2.0-4bd7a1f26f-Linux-Ubuntu24.04-x86_64.tar.gz" in ci
    assert re.search(r"key:\s*energyplus-\$\{\{ env\.ENERGYPLUS_VERSION \}\}", ci)
    assert "steps.eplus-cache.outputs.cache-hit != 'true'" in ci
    assert "ENERGYPLUS_DIR" in ci and "pytest -m eplus" in ci
    assert re.search(r"timeout-minutes:\s*15\b", ci)
    # PLAN §17.4 refresh route: EnergyPlus steps still run after a failed Tests step
    keep = "if: ${{ !cancelled() && steps.tests.outcome != 'skipped' }}"
    steps = ci.split("\n      - ")
    by_name = {s.split("\n")[0].removeprefix("name: "): s for s in steps}
    assert "id: tests" in by_name["Tests"]
    assert keep in by_name["Cache EnergyPlus"]
    assert keep in by_name["EnergyPlus check"]
    dl = by_name["Download EnergyPlus"]
    assert "!cancelled() && steps.tests.outcome != 'skipped'" in dl
    assert "steps.eplus-cache.outputs.cache-hit != 'true'" in dl
    assert "if: failure()" in by_name["Upload fresh EnergyPlus references"]


def test_readme_documents_local_check():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "ENERGYPLUS_DIR" in readme and "arm64" in readme and "eplus_check.py" in readme


# ---- need EnergyPlus -----------------------------------------------------------------------


@pytest.mark.eplus
def test_cli_process_exit_0_on_generated_files(generated, eplus_dir):
    r = _run(generated, eplus_dir)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "sizing run (DDY): OK" in r.stdout and "annual run (EPW): OK" in r.stdout


@pytest.mark.eplus
def test_cli_process_exit_1_on_broken_ddy_prints_severe(generated, eplus_dir, tmp_path):
    epw, ddy = generated
    text = ddy.read_text(encoding="utf-8")
    broken = re.sub(
        r"^(\s*)[\d.]+(,\s*!- Wind Speed \{m/s\})", r"\g<1>999\2", text, count=1, flags=re.M
    )
    assert broken != text
    bad = tmp_path / "broken.ddy"
    bad.write_text(broken, encoding="utf-8")
    r = _run([epw, bad], eplus_dir)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "FAILED" in r.stdout and "SEVERE" in r.stdout


@pytest.mark.eplus
def test_cli_exit_1_on_ddy_without_site_location(generated, eplus_dir, tmp_path):
    epw, ddy = generated
    text = ddy.read_text(encoding="utf-8")
    stripped = re.sub(r"Site:Location,.*?;", "", text, count=1, flags=re.S | re.I)
    assert stripped != text
    bad = tmp_path / "nosite.ddy"
    bad.write_text(stripped, encoding="utf-8")
    r = _run([epw, bad], eplus_dir)
    assert r.returncode == 1, r.stdout + r.stderr


@pytest.mark.eplus
def test_cli_exit_1_on_malformed_ddy_object(generated, eplus_dir, tmp_path):
    epw, _ = generated
    bad = tmp_path / "malformed.ddy"
    bad.write_text("SizingPeriod:DesignDay,\n  OnlyName;\n", encoding="utf-8")
    r = _run([epw, bad], eplus_dir)
    assert r.returncode == 1, r.stdout + r.stderr


@pytest.mark.eplus
def test_both_enthalpy_encodings_accepted_zero_severe(generated, eplus_dir, tmp_path):
    epw, ddy = generated
    results = chk.run_check(epw, ddy, eplus_dir, tmp_path)
    assert all(not r.severe and not r.fatal for r in results)
    text = ddy.read_text(encoding="utf-8")
    assert re.search(r"^\s*Enthalpy,\s*!- Humidity Condition Type", text, re.M)
    assert re.search(r"^\s*HumidityRatio,\s*!- Humidity Condition Type", text, re.M)
