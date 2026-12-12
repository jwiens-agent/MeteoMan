"""Re-check a stored reference-station validation run (PLAN T33).

Needs the external drive (``METEOMAN_EXTERNAL_DIR``, default the owner's drive) with a run made by
``scripts/validate_reference.py`` under ``validation/<date>/`` and the TMYx files under
``comparison/``. Skips cleanly when either is missing. Never uses the network. Select with
``pytest -m external`` (the default run excludes this marker).

Set ``METEOMAN_VALIDATION_RUN`` to a run folder to check a specific run instead of the newest one.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.external

DEFAULT_EXTERNAL = "/Volumes/Samsung USB/hermes/data/MeteoMan"
SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "validate_reference.py"


def _files(folder: Path, pattern: str) -> list[Path]:
    """Matching files, ignoring the hidden ``._*`` files macOS leaves on the drive."""
    return sorted(p for p in folder.glob(pattern) if not p.name.startswith("."))


def _external() -> Path:
    path = Path(os.environ.get("METEOMAN_EXTERNAL_DIR") or DEFAULT_EXTERNAL)
    if not path.is_dir():
        pytest.skip(f"external folder {path} not available (drive unplugged?)")
    return path


def _run_dir() -> Path:
    override = os.environ.get("METEOMAN_VALIDATION_RUN")
    if override:
        run = Path(override)
    else:
        root = _external() / "validation"
        runs = (
            sorted(p for p in root.glob("*") if p.is_dir() and (p / "results.json").is_file())
            if root.is_dir()
            else []
        )
        if not runs:
            pytest.skip(f"no stored validation run with results.json under {root}")
        run = runs[-1]
    if not (run / "results.json").is_file():
        pytest.skip(f"{run} has no results.json")
    return run


@pytest.fixture(scope="module")
def vr():
    spec = importlib.util.spec_from_file_location("validate_reference", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def run():
    return _run_dir()


@pytest.fixture(scope="module")
def results(run):
    return json.loads((run / "results.json").read_text(encoding="utf-8"))


def _epw(path: Path, check_rows: bool = True):
    from meteoman.epw.reader import read_epw_file

    return read_epw_file(path, check_rows=check_rows)


def test_all_three_stations_stored(results, vr):
    assert set(results["stations"]) == set(vr.ORDER)


def test_modes_follow_the_us_only_rule(results):
    modes = {k: v["mode"] for k, v in results["stations"].items()}
    assert modes["chicago"] == "station"
    assert modes["frankfurt"] == "reanalysis"
    assert modes["singapore"] == "reanalysis"


@pytest.mark.parametrize("key", ["chicago", "frankfurt", "singapore"])
def test_ac1_recheck(run, results, vr, key):
    """Parse, rows, no missing core fields, re-read from the stored AMY file."""
    st = results["stations"][key]
    basic, _ = vr.ac1_basic(run / key / "amy" / st["files"]["amy"], results["amy_year"])
    assert basic["rows_ok"], basic["rows"]
    assert basic["core_complete"], basic["missing_core"]
    assert st["ac1"]["pass"]
    if key == "chicago":
        eq = st["ac1"]["equality"]
        assert eq["applicable"]
        assert all(v["mismatches"] == 0 for v in eq["variables"].values())
        assert all(v["kept_observed_hours"] > 8000 for v in eq["variables"].values())
    else:
        assert not st["ac1"]["equality"]["applicable"]


@pytest.mark.parametrize("key", ["chicago", "frankfurt", "singapore"])
def test_ac2_recomputed_from_stored_files(run, results, vr, key):
    """AC2 is recomputed from the stored TMY and the TMYx file and must equal the stored numbers;
    the tolerances are the PLAN values."""
    st = results["stations"][key]
    assert vr.TOL == {
        "db_month": 1.5,
        "db_mean": 0.8,
        "dp_month": 2.0,
        "dp_mean": 1.0,
        "ghi_month_rel": 0.15,
        "ghi_month_min_kwh": 20.0,
        "ghi_month_abs_kwh": 3.0,
        "ghi_annual_rel": 0.08,
    }
    tmy = _epw(run / key / "tmy" / st["files"]["tmy"]).data
    ref_path = _external() / "comparison" / f"{vr.STATIONS[key]['tmyx']}.epw"
    if not ref_path.is_file():
        pytest.skip(f"{ref_path.name} is not on the drive")
    ref = _epw(ref_path, check_rows=False).data
    again = vr.ac2_compare(tmy, ref)
    stored = st["ac2"]
    for name in ("db", "dp"):
        assert again[name]["delta"] == stored[name]["delta"]
        assert again[name]["pass"] == stored[name]["pass"]
    assert again["ghi"]["annual_rel"] == stored["ghi"]["annual_rel"]
    assert again["pass"] == stored["pass"]


@pytest.mark.parametrize("key", ["chicago", "frankfurt", "singapore"])
def test_ac7_recomputed(run, results, vr, key):
    st = results["stations"][key]
    epw = _epw(run / key / "amy" / st["files"]["amy"])
    loc = epw.header.location
    again = vr.ac7_check(epw.data, loc.longitude, loc.time_zone)
    assert again["days_tested"] == st["ac7"]["days_tested"]
    assert again["clear_days"] == st["ac7"]["clear_days"]
    if again["days_tested"]:
        assert again["share"] == st["ac7"]["share"]
    assert again["days_tested"] == st["ac7"]["days_tested"]


def test_ac5_csv(run):
    path = run / "chicago" / "chicago_monthly_cooling_db_0.4pct.csv"
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 13  # header + 12 months
    assert [ln.split(",")[0] for ln in lines[1:]] == [str(m) for m in range(1, 13)]


@pytest.mark.parametrize("key", ["chicago", "frankfurt", "singapore"])
def test_products_stored_and_readable(run, key):
    assert _files(run / key / "amy", "*.epw")
    assert _files(run / key / "tmy", "*.epw")
    assert _files(run / key / "ddy", "*.ddy")
    for folder in ("amy", "tmy"):
        for p in _files(run / key / folder, "*.epw"):
            assert len(_epw(p).data) in (8760, 8784)


def test_no_secret_in_stored_outputs(run):
    key = os.environ.get("CDSAPI_KEY", "")
    if len(key) < 8:
        pytest.skip("CDSAPI_KEY not set; nothing to look for")
    secret = key.split(":")[-1]
    for p in run.rglob("*"):
        if p.is_file() and p.suffix in {".json", ".md", ".csv", ".log", ".txt", ".ddy", ".epw"}:
            assert secret not in p.read_text(encoding="utf-8", errors="ignore"), p
