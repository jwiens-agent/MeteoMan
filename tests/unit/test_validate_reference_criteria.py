"""Unit tests of the pass criteria in scripts/validate_reference.py (synthetic data, no drive)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "validate_reference.py"


@pytest.fixture(scope="module")
def vr():
    spec = importlib.util.spec_from_file_location("validate_reference_unit", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _frame(years: list[int], db: float, dp: float, ghi: float, hours: int = 24) -> pd.DataFrame:
    """One day (24 rows) per month and year, constant values."""
    rows = [
        {
            "year": y,
            "month": m,
            "day": 1,
            "hour": h,
            "dry_bulb_c": db,
            "dew_point_c": dp,
            "ghi_wh_m2": ghi,
            "etr_horiz_wh_m2": 0.0,
        }
        for y in years
        for m in range(1, 13)
        for h in range(1, hours + 1)
    ]
    return pd.DataFrame(rows)


def test_same_year_pass_and_not_comparable(vr):
    hist = _frame([2010, 2011], db=10.0, dp=5.0, ghi=100.0)
    ref = _frame([2010], db=10.2, dp=5.1, ghi=100.0)
    # months 3 and 4 come from 2024 (outside the history): not comparable, neither pass nor fail
    ref.loc[ref["month"].isin([3, 4]), "year"] = 2024
    ref.loc[ref["month"].isin([3, 4]), "dry_bulb_c"] = 30.0  # would fail if it were compared
    res = vr.ac2_same_year(hist, ref)
    assert res["n_comparable"] == 10
    assert res["not_comparable_months"] == [3, 4]
    assert res["pass"] is True
    assert res["db"]["max_abs"] == pytest.approx(0.2)
    m3 = res["months"][2]
    assert m3["source_year"] == 2024 and not m3["comparable"] and "db_delta" not in m3


def test_same_year_uses_the_source_year_not_the_mean(vr):
    hist = pd.concat([_frame([2010], 10.0, 5.0, 100.0), _frame([2011], 14.0, 5.0, 100.0)])
    ref_2011 = _frame([2011], db=14.0, dp=5.0, ghi=100.0)
    assert vr.ac2_same_year(hist, ref_2011)["db"]["max_abs"] == pytest.approx(0.0)
    ref_2010 = _frame([2010], db=14.0, dp=5.0, ghi=100.0)  # 4 K off 2010
    res = vr.ac2_same_year(hist, ref_2010)
    assert res["db"]["pass"] is False and res["failed_months"]["db"] == list(range(1, 13))


def test_same_year_tolerances_are_the_plan_values(vr):
    hist = _frame([2010], db=10.0, dp=5.0, ghi=1000.0)
    ref = _frame([2010], db=10.0, dp=5.0, ghi=1000.0)
    ref.loc[ref["month"] == 1, "dry_bulb_c"] = 11.4  # delta -1.4 K: inside 1.5 K per month
    ref.loc[ref["month"] == 2, "ghi_wh_m2"] = 1000.0 * 1.16  # -13.8 % : inside 15 %
    res = vr.ac2_same_year(hist, ref)
    assert res["failed_months"] == {"db": [], "dp": [], "ghi": []}
    ref.loc[ref["month"] == 1, "dry_bulb_c"] = 11.6  # -1.6 K: outside
    ref.loc[ref["month"] == 2, "ghi_wh_m2"] = 1000.0 * 1.2  # -16.7 %: outside
    res = vr.ac2_same_year(hist, ref)
    assert res["failed_months"]["db"] == [1] and res["failed_months"]["ghi"] == [2]
    assert res["pass"] is False


def test_same_year_nothing_comparable_is_not_evaluable(vr):
    hist = _frame([2010], 10.0, 5.0, 100.0)
    ref = _frame([2024], 10.0, 5.0, 100.0)
    res = vr.ac2_same_year(hist, ref)
    assert res["evaluable"] is False and res["pass"] is None


def _sun_days(n_days: int, shift_h: float, level: float) -> pd.DataFrame:
    hours = np.arange(1, 25)
    etr = np.clip(np.sin((hours - 0.5 - 6) / 12 * np.pi), 0, None) * 1000
    t = hours - 0.5
    ghi = np.clip(np.sin((t - shift_h - 6) / 12 * np.pi), 0, None) * 1000 * level
    rows = []
    for d in range(n_days):
        for h, g, e in zip(hours, ghi, etr, strict=True):
            rows.append(
                {
                    "year": 2010,
                    "month": 1 + d // 28,
                    "day": 1 + d % 28,
                    "hour": int(h),
                    "dry_bulb_c": 0.0,
                    "dew_point_c": 0.0,
                    "ghi_wh_m2": float(g),
                    "etr_horiz_wh_m2": float(e),
                }
            )
    return pd.DataFrame(rows)


def test_centroid_aligned_passes(vr):
    res = vr.ac7_centroid(_sun_days(30, 0.0, 0.8))
    assert res["clear_days"] == 30 and res["evaluable"]
    assert abs(res["centroid_offset_min"]) < 0.5 and res["pass"] is True


def test_centroid_shifted_by_one_hour_fails(vr):
    res = vr.ac7_centroid(_sun_days(30, 1.0, 0.8))
    assert res["centroid_offset_min"] == pytest.approx(60.0, abs=1.0)
    assert res["pass"] is False


def test_centroid_needs_enough_clear_days(vr):
    res = vr.ac7_centroid(_sun_days(30, 0.0, 0.4))  # never clear
    assert res["clear_days"] == 0 and res["evaluable"] is False and res["pass"] is None
    few = vr.ac7_centroid(_sun_days(10, 0.0, 0.8))
    assert few["clear_days"] == 10 and few["pass"] is None


def test_ac1_covers_every_observed_variable_and_documents_exclusions(vr):
    assert {
        "wind_dir_deg",
        "total_sky_cover_tenths",
        "opaque_sky_cover_tenths",
        "visibility_km",
        "ceiling_height_m",
        "precip_mm",
    } <= set(vr._EPW_STEP)
    assert vr.AC1_EXCLUDED and all(reason for reason in vr.AC1_EXCLUDED.values())


def test_render_marks_not_comparable_and_not_evaluable(vr):
    assert vr._pf(None) == "**NOT EVALUABLE**"
    assert vr._pf(True) == "PASS" and vr._pf(False) == "**FAIL**"
