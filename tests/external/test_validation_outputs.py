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
        assert set(eq["variables"]) == set(vr._EPW_STEP)  # every observed EPW variable
        assert all(v["kept_observed_hours"] > 0 for v in eq["variables"].values())
        for core in ("dry_bulb_c", "dew_point_c", "wind_speed_ms", "station_pressure_pa"):
            assert eq["variables"][core]["kept_observed_hours"] > 8000
        assert st["ac1"]["attribution"] == {"ERA5": True, "GHCNh": True, "POWER": True}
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
    stored = st["ac2_typical"]  # the typical-year diagnostic
    for name in ("db", "dp"):
        assert again[name]["delta"] == stored[name]["delta"]
        assert again[name]["pass"] == stored[name]["pass"]
    assert again["ghi"]["annual_rel"] == stored["ghi"]["annual_rel"]
    assert again["pass"] == stored["pass"]


@pytest.mark.parametrize("key", ["chicago", "frankfurt", "singapore"])
def test_ac2_same_year_reference_side_recomputed(run, results, vr, key):
    """The TMYx side of the same-year AC2 (source year, monthly values) is recomputed from the
    TMYx file; the comparable flag follows the history years; the flags follow the stored deltas
    and the PLAN tolerances."""
    a2 = results["stations"][key]["ac2"]
    ref_path = _external() / "comparison" / f"{vr.STATIONS[key]['tmyx']}.epw"
    if not ref_path.is_file():
        pytest.skip(f"{ref_path.name} is not on the drive")
    ref = _epw(ref_path, check_rows=False).data
    lo, hi = a2["history_years"]
    assert [lo, hi] == list(vr.TMY_YEARS)
    for e in a2["months"]:
        r = ref[ref["month"] == e["month"]]
        assert e["source_year"] == int(r["year"].value_counts().index[0])
        assert e["comparable"] == (lo <= e["source_year"] <= hi)
        assert e["ref_db"] == pytest.approx(float(r["dry_bulb_c"].mean()), abs=1e-3)
        assert e["ref_ghi_kwh"] == pytest.approx(float(r["ghi_wh_m2"].sum()) / 1000, abs=0.01)
        if e["comparable"]:
            assert e["db_ok"] == (abs(e["db_delta"]) <= vr.TOL["db_month"])
            assert e["dp_ok"] == (abs(e["dp_delta"]) <= vr.TOL["dp_month"])
    comp = [e for e in a2["months"] if e["comparable"]]
    assert a2["n_comparable"] == len(comp)
    assert a2["not_comparable_months"] == [e["month"] for e in a2["months"] if not e["comparable"]]
    mean_db = sum(abs(e["db_delta"]) for e in comp) / len(comp)
    assert a2["db"]["pass"] == (all(e["db_ok"] for e in comp) and mean_db <= vr.TOL["db_mean"])


@pytest.mark.parametrize("key", ["chicago", "frankfurt", "singapore"])
def test_ac7_peak_hour_diagnostic_recomputed(run, results, vr, key):
    """The peak-hour rule (a reported diagnostic) recomputed on the stored AMY file."""
    st = results["stations"][key]
    epw = _epw(run / key / "amy" / st["files"]["amy"])
    loc = epw.header.location
    again = vr.ac7_check(epw.data, loc.longitude, loc.time_zone)
    stored = st["ac7_peak_hour"]
    assert again["days_tested"] == stored["days_tested"]
    assert again["clear_days"] == stored["clear_days"]
    assert again["share"] == stored["share"]


@pytest.mark.parametrize("key", ["chicago", "frankfurt", "singapore"])
def test_ac7_centroid_stored_result_consistent(results, vr, key):
    a7 = results["stations"][key]["ac7"]
    assert a7["limit_min"] == vr.AC7_CENTROID_MIN == 10.0
    assert a7["clear_level"] == vr.AC7_CLEAR == 0.65
    assert a7["evaluable"] == (a7["clear_days"] >= vr.AC7_MIN_CLEAR_DAYS)
    assert a7["pass"] == (abs(a7["centroid_offset_min"]) <= 10.0)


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


@pytest.mark.parametrize("key", ["chicago", "frankfurt", "singapore"])
def test_ac2_same_year_verdict_waivers_and_minimum_coverage(results, vr, key):
    """Owner decisions of 2026-12-12: >= 6 comparable months or 'not evaluable'; the Chicago
    February 2011 GHI month is waived, stays a failed month and is never a plain PASS."""
    a2 = results["stations"][key]["ac2"]
    assert a2["min_comparable"] == vr.AC2_MIN_COMPARABLE == 6
    assert a2["evaluable"] == (a2["n_comparable"] >= 6)
    waived = a2.get("waived", [])
    for w in waived:
        e = a2["months"][w["month"] - 1]
        assert e["ghi_ok"] is False and e["ghi_waived"] is True and w["owner"] == "owner 2026-12-12"
    assert [(w["month"], w["source_year"]) for w in waived] == (
        [(2, 2011)] if key == "chicago" else []
    )
    assert a2["verdict"] == ("PASS with 1 waived month" if key == "chicago" else "PASS")
    assert "meteoman_commit" not in results
