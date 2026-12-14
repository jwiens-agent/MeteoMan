"""Tester checks for T33 (independent of the developer's test and script).

Recomputes headline numbers of docs/VALIDATION.md from the stored run and the TMYx files, spot
checks AC1 equality, and checks repository hygiene. Skips without the drive. No network.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.external

DEFAULT_EXTERNAL = "/Volumes/Samsung USB/hermes/data/MeteoMan"
ROOT = Path(__file__).resolve().parents[2]
RUN = "2026-12-11"


def _ext() -> Path:
    p = Path(os.environ.get("METEOMAN_EXTERNAL_DIR") or DEFAULT_EXTERNAL)
    if not (p / "validation" / RUN).is_dir():
        pytest.skip(f"stored run {RUN} not available under {p}")
    return p


def _epw(path: Path, check_rows: bool = True):
    from meteoman.epw.reader import read_epw_file

    r = read_epw_file(path, check_rows=check_rows)
    return getattr(r, "data", r)


def _first(folder: Path, pattern: str) -> Path:
    files = sorted(p for p in folder.glob(pattern) if not p.name.startswith("."))
    if not files:
        pytest.skip(f"no {pattern} in {folder}")
    return files[0]


def _tmyx(ext: Path, key: str) -> Path:
    return _first(ext / "comparison", f"*{key}*TMYx*.epw")


def _monthly(df, col):
    return df.groupby("month")[col].mean()


@pytest.mark.parametrize(
    ("station", "key", "col", "mean_abs", "max_abs"),
    [
        ("chicago", "Chicago", "dry_bulb_c", 0.84, 3.66),
        ("chicago", "Chicago", "dew_point_c", 0.71, 1.69),
        ("frankfurt", "Frankfurt", "dew_point_c", 1.29, 2.82),
        ("singapore", "Singapore", "dew_point_c", 0.37, 0.70),
        ("frankfurt", "Frankfurt", "dry_bulb_c", 1.12, 2.66),
    ],
)
def test_monthly_deltas_match_validation_md(station, key, col, mean_abs, max_abs):
    ext = _ext()
    mine = _epw(_first(ext / "validation" / RUN / station / "tmy", "*.epw"))
    ref = _epw(_tmyx(ext, key), check_rows=False)
    d = (_monthly(mine, col) - _monthly(ref, col)).abs()
    assert d.mean() == pytest.approx(mean_abs, abs=0.01)
    assert d.max() == pytest.approx(max_abs, abs=0.01)


def test_chicago_ghi_annual_and_march():
    ext = _ext()
    mine = _epw(_first(ext / "validation" / RUN / "chicago" / "tmy", "*.epw"))
    ref = _epw(_tmyx(ext, "Chicago"), check_rows=False)
    annual = (mine.ghi_wh_m2.sum() / ref.ghi_wh_m2.sum() - 1) * 100
    assert annual == pytest.approx(-5.0, abs=0.1)
    m = mine.groupby("month").ghi_wh_m2.sum() / ref.groupby("month").ghi_wh_m2.sum() - 1
    assert (m * 100).round(1)[3] == pytest.approx(-10.1, abs=0.1)


def test_chicago_march_dry_bulb_fails_ac2_as_documented():
    """Typical-year diagnostic (not the pass criterion): March outside 1.5 K, mean outside 0.8 K."""
    ext = _ext()
    mine = _epw(_first(ext / "validation" / RUN / "chicago" / "tmy", "*.epw"))
    ref = _epw(_tmyx(ext, "Chicago"), check_rows=False)
    d = _monthly(mine, "dry_bulb_c") - _monthly(ref, "dry_bulb_c")
    assert abs(d[3]) > 1.5
    assert d.abs().mean() > 0.8


def test_ac1_random_observed_hours_equal():
    import pandas as pd

    ext = _ext()
    a = pd.read_csv(ext / "validation" / RUN / "chicago" / "ac1_observed_hours.csv.gz")
    assert len(a) > 30000
    for var in ("dry_bulb_c", "dew_point_c"):
        s = a[a.variable == var]
        if s.empty:
            continue
        s = s.sample(20, random_state=2026)
        assert ((s.regularised - s.epw).abs() <= 0.05).all()


def test_ac7_chicago_stored_result():
    ext = _ext()
    res = json.loads((ext / "validation" / RUN / "results.json").read_text())
    ac7 = res["stations"]["chicago"].get("ac7_peak_hour")
    if ac7 is None:
        pytest.skip("results.json layout has no chicago.ac7_peak_hour")
    assert ac7["days_tested"] == 45
    assert ac7["offsets"]["0"] == 39
    assert 39 / 45 < 0.90  # the peak-hour rule is a reported diagnostic; below 90 % at Chicago


def test_ac5_csv_has_twelve_months():
    ext = _ext()
    p = ext / "validation" / RUN / "chicago" / "chicago_monthly_cooling_db_0.4pct.csv"
    lines = p.read_text().strip().splitlines()
    assert len(lines) == 13


def test_no_tmyx_data_or_key_in_git_or_docs():
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    # pre-existing small fixtures are allowed; nothing from the TMYx run folders
    assert not [t for t in tracked if "comparison/" in t or t.startswith("validation/")]
    text = (ROOT / "docs" / "VALIDATION.md").read_text()
    assert "climate.onebuilding.org" in text
    assert not re.search(r"CDSAPI_KEY\s*=", text)
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", text)
    for f in (ROOT / "scripts" / "validate_reference.py", ROOT / "tests" / "external"):
        paths = [f] if f.is_file() else list(f.glob("*.py"))
        for p in paths:
            assert not re.search(r"CDSAPI_KEY\s*=\s*['\"]\w", p.read_text())


def test_stored_files_do_not_contain_key():
    ext = _ext()
    env = ROOT / ".env"
    if not env.exists():
        pytest.skip("no .env to read the key from")
    m = re.search(r"CDSAPI_KEY\s*=\s*['\"]?([^'\"\s]+)", env.read_text())
    if not m or len(m.group(1)) < 8:
        pytest.skip("no key in .env")
    key = m.group(1).encode()
    for p in (ext / "validation" / RUN).rglob("*"):
        if p.is_file() and not p.name.startswith("."):
            data = gzip.open(p).read() if p.suffix == ".gz" else p.read_bytes()
            assert key not in data, p.name
    assert key not in (ROOT / "docs" / "VALIDATION.md").read_bytes()


def test_skips_without_drive(tmp_path):
    env = {**os.environ, "METEOMAN_EXTERNAL_DIR": "/nonexistent"}
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-m",
            "external",
            "-q",
            "-p",
            "no:cacheprovider",
            "tests/external/test_validation_outputs.py",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert "skipped" in r.stdout and "failed" not in r.stdout
