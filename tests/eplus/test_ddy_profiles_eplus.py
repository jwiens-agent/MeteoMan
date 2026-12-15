"""EnergyPlus references for the AC11 case files (PLAN §17, T36).

Runs ``tests/fixtures/ddy/ac11/{north,south}.ddy`` at 1 and 4 timesteps per hour through
``scripts/ddy_profile_check.py`` and checks:

* 0 severe and 0 fatal errors and a completed run for each;
* every design day is an environment with 24 hourly values of every PLAN §17.2 variable, and every
  variable is listed in ``eplusout.rdd``;
* the committed references (``tests/fixtures/ddy/eplus_reference/``) equal the fresh capture to
  within 1e-9, and the version in ``manifest.json`` is the installed one.

When ``$METEOMAN_EPLUS_REF_OUT`` is set, the fresh references and manifest are written there
(CI uploads that folder when the step fails). The test also lists the ``WeatherData/*.ddy`` files
the install ships. Needs EnergyPlus 26.2 in ``ENERGYPLUS_DIR``; skips with a message otherwise.
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "ddy_profile_check", ROOT / "scripts" / "ddy_profile_check.py"
)
dpc = importlib.util.module_from_spec(_spec)
sys.modules["ddy_profile_check"] = dpc
_spec.loader.exec_module(dpc)
chk = dpc.chk

pytestmark = pytest.mark.eplus
TOLERANCE = 1e-9


@pytest.fixture(scope="module")
def eplus_dir() -> str:
    path = os.environ.get(chk.ENV_VAR)
    if not path:
        pytest.skip(f"{chk.ENV_VAR} is not set: point it at an EnergyPlus 26.2 install to run this")
    if not (Path(path) / "energyplus").is_file():
        pytest.skip(f"{chk.ENV_VAR}={path} has no energyplus executable")
    return path


@pytest.fixture(scope="module")
def captures(eplus_dir, tmp_path_factory):
    out = os.environ.get(dpc.REF_OUT_ENV)
    start = time.monotonic()
    caps = dpc.capture_all(eplus_dir, tmp_path_factory.mktemp("ac11"), Path(out) if out else None)
    print(f"\nAC11 capture: {len(caps)} EnergyPlus runs in {time.monotonic() - start:.1f} s")
    return caps


@pytest.mark.parametrize("index", range(len(dpc.case_files()) * len(dpc.TIMESTEPS)))
def test_case_runs_with_no_severe_or_fatal_errors(captures, index):
    cap = captures[index]
    r = cap.result
    report = chk.summary([r])
    assert r.severe == [] and r.fatal == [], report
    assert r.completed and r.returncode == 0, report


@pytest.mark.parametrize("index", range(len(dpc.case_files()) * len(dpc.TIMESTEPS)))
def test_every_case_day_has_24_hourly_values_of_every_variable(captures, index):
    cap = captures[index]
    names = dpc.design_day_names(cap.ddy.read_text(encoding="utf-8"))
    assert len(names) >= 4
    for name in names:
        day = cap.days.get(name.lower())
        assert day is not None, f"no environment {name!r}; found {sorted(cap.names.values())}"
        for key, (var, _unit) in dpc.VARIABLES.items():
            assert len(day.get(key, [])) == 24, f"{cap.reference_name} / {name}: {var}"


def test_variable_names_are_listed_in_the_rdd(captures):
    cap = captures[0]
    rdd = cap.result.out_dir / "eplusout.rdd"
    assert rdd.is_file(), f"no eplusout.rdd in {cap.result.out_dir}"
    lines = [
        ln.strip()
        for ln in rdd.read_text(encoding="utf-8", errors="replace").splitlines()
        if "Site Outdoor Air" in ln
        or "Site Direct Solar" in ln
        or "Site Diffuse Solar" in ln
        or "Site Solar Altitude" in ln
    ]
    print("\nVariable names in eplusout.rdd:\n" + "\n".join(lines))
    assert cap.rdd_variables, "no Output:Variable lines parsed from eplusout.rdd"
    assert dpc.missing_variables(cap.rdd_variables) == []


def test_committed_references_equal_fresh_capture(captures, eplus_dir):
    ref_dir = dpc.REFERENCE_DIR
    manifest_path = ref_dir / dpc.MANIFEST_NAME
    hint = (
        f"fresh references are in ${dpc.REF_OUT_ENV} (the CI artifact 'eplus-references'): "
        "commit them to tests/fixtures/ddy/eplus_reference/"
    )
    assert manifest_path.is_file(), f"no manifest.json; {hint}"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    version = chk.version_line(eplus_dir)
    assert manifest["energyplus_version"] == version, (
        f"{manifest['energyplus_version']!r} != {version!r}; {hint}"
    )
    assert manifest["references"] == sorted(c.reference_name for c in captures), hint
    for cap in captures:
        path = ref_dir / cap.reference_name
        assert path.is_file(), f"missing {path.name}; {hint}"
        committed = dpc.read_reference_csv(path)
        names = dpc.design_day_names(cap.ddy.read_text(encoding="utf-8"))
        assert sorted(committed) == sorted(n.lower() for n in names), f"{path.name}: days differ"
        for name in names:
            for key in dpc.VARIABLES:
                ref, now = committed[name.lower()][key], cap.days[name.lower()][key]
                assert len(ref) == len(now) == 24, f"{path.name} / {name} / {key}"
                for h, (a, b) in enumerate(zip(ref, now, strict=True), start=1):
                    assert math.isclose(a, b, rel_tol=TOLERANCE, abs_tol=TOLERANCE), (
                        f"{path.name} / {name} / {key} hour {h}: "
                        f"committed {a!r}, fresh {b!r}; {hint}"
                    )


def test_lists_weatherdata_ddy_files_of_the_install(eplus_dir):
    folder = Path(eplus_dir) / "WeatherData"
    files = sorted(folder.glob("*.ddy")) if folder.is_dir() else []
    print(f"\nWeatherData folder exists: {folder.is_dir()}; *.ddy files: {len(files)}")
    for f in files:
        print(f"  {f.name}")
    if not files:
        print("  (the install ships no WeatherData/*.ddy)")
