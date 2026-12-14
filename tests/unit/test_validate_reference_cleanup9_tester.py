"""Tester (Cleanup 9): independent checks of the AC7 unrounded gate, the narrowed external
skip, the stored-run render and the PLAN / doc text."""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "validate_reference.py"
EXT = Path(os.environ.get("METEOMAN_EXTERNAL_DIR") or "/Volumes/Samsung USB/hermes/data/MeteoMan")
RUN = EXT / "validation" / "2026-12-11"


@pytest.fixture(scope="module")
def vr():
    spec = importlib.util.spec_from_file_location("vr_cleanup9_tester", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _weights_history(w: np.ndarray, days: int = 20) -> pd.DataFrame:
    rows = [
        (2020, 1 + d // 28, 1 + d % 28, h + 1, w[h], 1.0) for d in range(days) for h in range(24)
    ]
    return pd.DataFrame(
        rows, columns=["year", "month", "day", "hour", "ghi_wh_m2", "etr_horiz_wh_m2"]
    )


def _linear(offset_min: float, days: int = 20) -> pd.DataFrame:
    t = np.arange(24) + 0.5
    k = 24.0 * (offset_min / 60.0) / float(((t - 12.0) ** 2).sum())
    return _weights_history(1.0 + k * (t - 12.0), days)


def _exact(sign: int) -> pd.DataFrame:
    """Weights 8 @ 11.5 h and 16 @ 12.5 h (or swapped): centroid is exactly 12 +- 1/6 h."""
    w = np.zeros(24)
    a, b = (8.0, 16.0) if sign > 0 else (16.0, 8.0)
    w[11], w[12] = a, b
    return _weights_history(w)


@pytest.mark.parametrize("off", [10.004, -10.004, 10.0051, -10.0051])
def test_t1_just_outside_fails_but_displays_limit(vr, off):
    r = vr.ac7_centroid(_linear(off))
    assert r["evaluable"] and r["clear_days"] == 20
    assert r["pass"] is False
    if abs(off) < 10.005:
        assert abs(r["centroid_offset_min"]) == 10.0


@pytest.mark.parametrize("sign", [1, -1])
def test_t2_exactly_on_limit_passes(vr, sign):
    r = vr.ac7_centroid(_exact(sign))
    assert r["centroid_offset_min"] == sign * 10.0
    assert r["pass"] is True


@pytest.mark.parametrize("off", [9.99, -9.99, 9.9999, 0.0])
def test_t3_inside_passes(vr, off):
    assert vr.ac7_centroid(_linear(off))["pass"] is True


def test_t4_not_evaluable_under_20_days(vr):
    assert vr.ac7_centroid(_linear(5.0, days=19))["pass"] is None


@pytest.mark.skipif(not (RUN / "results.json").exists(), reason="stored run not on the drive")
def test_t5_stored_run_render_is_byte_identical_and_offsets_unchanged(tmp_path):
    import json

    doc = tmp_path / "VALIDATION.md"
    doc.write_bytes((ROOT / "docs" / "VALIDATION.md").read_bytes())  # the stage re-renders in place
    env = {k: v for k, v in os.environ.items() if k != "CDSAPI_KEY"}
    p = subprocess.run(
        [sys.executable, str(SCRIPT), "doc", "--out", str(RUN), "--doc", str(doc)],
        capture_output=True,
        text=True,
        env=env,
        cwd=ROOT,
        check=False,
    )
    assert p.returncode == 0, p.stderr[-500:]
    assert doc.read_bytes() == (ROOT / "docs" / "VALIDATION.md").read_bytes()
    txt = json.dumps(json.loads((RUN / "results.json").read_text()))
    offs = sorted(float(x) for x in re.findall(r'"centroid_offset_min": (-?[\d.]+)', txt))
    assert offs == [-2.02, 1.58, 3.5]


def _skip_module():
    spec = importlib.util.spec_from_file_location(
        "ext_round1_cleanup9_tester", ROOT / "tests/external/test_validation_round1_tester.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_t6_malformed_cached_era5_csv_is_a_failure_not_a_skip(monkeypatch):
    """Real parse_csv on garbage, routed through the helper, must raise Era5FormatError."""
    from meteoman.pipeline import history
    from meteoman.sources.era5 import Era5FormatError, parse_csv

    mod = _skip_module()

    def build(*a, **k):
        parse_csv(b"time,t2m\nnot-a-date,xx\n")

    monkeypatch.setattr(history, "build_history", build)
    with pytest.raises(Era5FormatError):
        mod._build_history()


def test_t7_missing_key_drive_and_cache_miss_skip(monkeypatch):
    from meteoman.core.errors import DataDirMissing
    from meteoman.pipeline import history
    from meteoman.sources.era5 import CdsRequestError, CredentialsMissing

    mod = _skip_module()
    for exc in (CredentialsMissing("no key"), DataDirMissing("/nope"), CdsRequestError("401")):

        def boom(*a, _e=exc, **k):
            raise _e

        monkeypatch.setattr(history, "build_history", boom)
        with pytest.raises(pytest.skip.Exception):
            mod._build_history()


@pytest.mark.parametrize("env_dir", ["/nonexistent-meteoman-dir"])
def test_t8_missing_drive_skips_stored_run_tests(env_dir):
    env = {k: v for k, v in os.environ.items() if k != "CDSAPI_KEY"}
    env["METEOMAN_EXTERNAL_DIR"] = env_dir
    p = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-m",
            "external",
            "-p",
            "no:cacheprovider",
            "tests/external/test_validation_round1_tester.py",
            "-n",
            "0",
        ],
        capture_output=True,
        text=True,
        env=env,
        cwd=ROOT,
        check=False,
    )
    out = p.stdout[-600:]
    assert p.returncode == 0, out
    assert "failed" not in out and "skipped" in out


def _plan() -> str:
    return (ROOT / "docs" / "PLAN.md").read_text()


def test_t9_plan_text_matches_owner_decisions():
    plan = _plan()
    for needle in map(
        str.lower,
        (
            "same-year criterion",
            "at least 6 of the 12 months",
            "named waiver list",
            "Chicago GHI February 2011",
            "PASS with N waived month",
            "pass_months_after_waivers",
            "owner decision B2",
            "±10 min",
            "at least 20 clear days",
            "diagnostic only",
            "reanalysis mode",
            "placeholder works only when the ERA5 cache is complete",
            "| 22 |",
        ),
    ):
        assert needle in plan.lower(), needle
    assert "A2/B2" in plan and "Q-D" in plan and "C1" in plan and "2026-12-11/12" in plan


def test_t10_ci_timeout_lines_still_15():
    plan = _plan()
    assert "timeout-minutes: 15" in (ROOT / ".github/workflows/ci.yml").read_text()
    assert "| 21 |" in plan and "raised to 15 min" in plan
    assert "10 min" not in " ".join(
        ln for ln in plan.splitlines() if "timeout" in ln.lower() and "| 21 |" not in ln
    )


def test_t11_doc_fixes():
    guide = (ROOT / "docs/tasks/t_fbb231d3/OWNER_GUIDE.md").read_text()
    assert "COMPLETE" in guide and "rejects a placeholder" in guide
    rep = (ROOT / "docs/tasks/t_fbb231d3/TEST_REPORT.md").read_text()
    assert "predecessor" in rep and "49358565008" in rep and "104049c" in rep
    assert "49359955396" in rep and "e98728f" in rep
