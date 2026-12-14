"""Cleanup 9: the AC7 gate decides on the unrounded mean centroid offset (limits included)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "validate_reference.py"


@pytest.fixture(scope="module")
def vr():
    spec = importlib.util.spec_from_file_location("validate_reference_cleanup9", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _history(offset_min: float, days: int = 20) -> pd.DataFrame:
    """``days`` clear days whose GHI centroid sits ``offset_min`` minutes after the (flat, so
    centred at 12.0 h) extraterrestrial centroid. GHI weights are linear in time of day."""
    t = np.arange(24) + 0.5
    s = float(((t - 12.0) ** 2).sum())
    k = 24.0 * (offset_min / 60.0) / s
    ghi = 1.0 + k * (t - 12.0)
    rows = []
    for d in range(days):
        for h in range(24):
            rows.append((2020, 1 + d // 28, 1 + d % 28, h + 1, ghi[h], 1.0))
    return pd.DataFrame(
        rows, columns=["year", "month", "day", "hour", "ghi_wh_m2", "etr_horiz_wh_m2"]
    )


@pytest.mark.parametrize("offset", [10.004, -10.004])
def test_just_outside_limit_fails_although_it_displays_as_limit(vr, offset):
    res = vr.ac7_centroid(_history(offset))
    assert res["evaluable"] is True
    assert res["clear_days"] == 20
    assert res["centroid_offset_min"] == pytest.approx(round(offset, 2), abs=0.0)
    assert abs(res["centroid_offset_min"]) == 10.0  # displays as the limit ...
    assert res["pass"] is False  # ... but is out of tolerance


@pytest.mark.parametrize("offset", [9.99, -9.99, 0.0])
def test_inside_limit_passes(vr, offset):
    assert vr.ac7_centroid(_history(offset))["pass"] is True


@pytest.mark.parametrize("offset", [10.0, -10.0])
def test_on_limit_passes_when_the_raw_mean_is_not_above_it(vr, offset):
    """Limits included. The synthetic mean carries float noise of ~1e-14, so build it a hair
    inside the limit and check the displayed value is the limit."""
    res = vr.ac7_centroid(_history(offset * (1 - 1e-9)))
    assert abs(res["centroid_offset_min"]) == 10.0
    assert res["pass"] is True


def test_fewer_than_20_clear_days_is_not_evaluable(vr):
    res = vr.ac7_centroid(_history(0.0, days=19))
    assert res["evaluable"] is False
    assert res["pass"] is None


def test_no_clear_days_has_no_offset(vr):
    h = _history(0.0)
    h["ghi_wh_m2"] = 0.0
    res = vr.ac7_centroid(h)
    assert res["centroid_offset_min"] is None
    assert res["pass"] is None
