"""Tester round 3 (T33): raw vs waiver-adjusted GHI months, wording, centroid gate boundary."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "validate_reference.py"
EXT = Path(os.environ.get("METEOMAN_EXTERNAL_DIR", "/Volumes/Samsung USB/hermes/data/MeteoMan"))
STORED = EXT / "validation" / "2026-12-11" / "results.json"
VALIDATION_MD = ROOT / "docs" / "VALIDATION.md"


@pytest.fixture(scope="module")
def vr():
    spec = importlib.util.spec_from_file_location("validate_reference_tester_r3", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def stored():
    if not STORED.exists():
        pytest.skip(f"stored run not available at {STORED}")
    return json.loads(STORED.read_text(encoding="utf-8"))


def test_stored_chicago_ghi_raw_false_adjusted_true(stored):
    ghi = stored["stations"]["chicago"]["ac2"]["ghi"]
    assert ghi["pass_months"] is False
    assert ghi["pass_months_after_waivers"] is True
    assert ghi["pass"] is True
    assert stored["stations"]["chicago"]["ac2"]["verdict"] == "PASS with 1 waived month"
    assert stored["stations"]["chicago"]["ac2"]["failed_months"]["ghi"] == [2]


@pytest.mark.parametrize("station", ["frankfurt", "singapore"])
def test_stored_other_stations_raw_and_adjusted_true(stored, station):
    ghi = stored["stations"][station]["ac2"]["ghi"]
    assert ghi["pass_months"] is True and ghi["pass_months_after_waivers"] is True
    assert stored["stations"][station]["ac2"]["verdict"] == "PASS"


def test_stored_waiver_reason_wording(stored):
    waived = stored["stations"]["chicago"]["ac2"]["waived"]
    assert len(waived) == 1
    reason = json.dumps(waived[0], ensure_ascii=False)
    assert "about 5 %" in reason
    assert "within 5 %" not in reason


def test_validation_md_chicago_waived_wording():
    text = VALIDATION_MD.read_text(encoding="utf-8")
    assert "PASS with 1 waived month" in text
    assert "within 5 %" not in text
    ghi_lines = [ln for ln in text.splitlines() if "GHI: months" in ln]
    assert len(ghi_lines) == 3
    waived = [ln for ln in ghi_lines if "waived by owner" in ln]
    assert len(waived) == 1  # Chicago only
    assert "GHI: months PASS" not in waived[0]
    assert "GHI: months **FAIL**" in waived[0]
    # the other two stations have no waiver and still read PASS
    assert sum("GHI: months PASS" in ln for ln in ghi_lines) == 2


@pytest.mark.parametrize("v", [10.0, -10.0, 0.0, 9.99])
def test_centroid_ok_inside_and_on_limit(vr, v):
    assert vr._centroid_ok(v) is True


@pytest.mark.parametrize("v", [10.01, -10.01, 25.0])
def test_centroid_ok_outside(vr, v):
    assert vr._centroid_ok(v) is False


def test_external_skip_helper_fails_on_invalid_cache_key(monkeypatch):
    """The external round-1 module must re-raise InvalidCacheKey, not skip."""
    from meteoman.core.errors import (
        DataDirMissing,
        InvalidCacheKey,
        MeteoManError,
        SourceUnavailable,
    )
    from meteoman.pipeline import history
    from meteoman.sources.era5 import CdsRequestError, CredentialsMissing, Era5FormatError

    path = ROOT / "tests" / "external" / "test_validation_round1_tester.py"
    spec = importlib.util.spec_from_file_location("ext_round1_probe", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def raiser(exc):
        def _r(*a, **k):
            raise exc

        return _r

    monkeypatch.setattr(history, "build_history", raiser(InvalidCacheKey("bad key")))
    with pytest.raises(InvalidCacheKey):
        mod._build_history()
    monkeypatch.setattr(history, "build_history", raiser(MeteoManError("other")))
    with pytest.raises(MeteoManError):
        mod._build_history()
    for exc in (SourceUnavailable("n"), Era5FormatError("malformed cached CSV")):
        monkeypatch.setattr(history, "build_history", raiser(exc))
        with pytest.raises(type(exc)):
            mod._build_history()
    for exc in (CredentialsMissing("k"), DataDirMissing("/x"), CdsRequestError("miss")):
        monkeypatch.setattr(history, "build_history", raiser(exc))
        with pytest.raises(pytest.skip.Exception):
            mod._build_history()
