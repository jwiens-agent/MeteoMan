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


# --- round 2: waiver, minimum coverage, Feb 29, boundaries -------------------------------------


def _same(vr, hist_kw=None, ref_edit=None, station=None, years=(2010,)):
    hist = _frame(list(years), **{"db": 10.0, "dp": 5.0, "ghi": 1000.0, **(hist_kw or {})})
    ref = _frame([years[0]], db=10.0, dp=5.0, ghi=1000.0)
    if ref_edit:
        ref_edit(ref)
    return vr.ac2_same_year(hist, ref, station)


def test_waived_month_is_a_failed_month_but_the_station_passes_with_a_note(vr):
    hist = pd.concat([_frame([2010], 10.0, 5.0, 1000.0), _frame([2011], 10.0, 5.0, 1000.0)])
    ref = _frame([2010], 10.0, 5.0, 1000.0)
    ref.loc[ref["month"] == 2, "year"] = 2011
    ref.loc[ref["month"] == 2, "ghi_wh_m2"] = 1000.0 / 0.737  # MeteoMan -26.3 %
    res = vr.ac2_same_year(hist, ref, "chicago")
    feb = res["months"][1]
    assert feb["ghi_ok"] is False and feb["ghi_waived"] is True
    assert res["failed_months"]["ghi"] == [2]  # still listed as failed
    assert res["pass"] is True and res["verdict"] == "PASS with 1 waived month"
    assert res["waived"][0]["owner"] == "owner 2026-12-12" and res["waived"][0]["month"] == 2
    # the same data at another station, or another source year, is not waived
    assert vr.ac2_same_year(hist, ref, "frankfurt")["pass"] is False
    assert vr.ac2_same_year(hist, ref)["verdict"] == "FAIL"
    ref.loc[ref["month"] == 2, "year"] = 2010
    assert vr.ac2_same_year(hist, ref, "chicago")["pass"] is False


def test_waiver_does_not_cover_other_variables_or_months(vr):
    hist = pd.concat([_frame([2010], 10.0, 5.0, 1000.0), _frame([2011], 10.0, 5.0, 1000.0)])
    ref = _frame([2010], 10.0, 5.0, 1000.0)
    ref.loc[ref["month"] == 2, "year"] = 2011
    ref.loc[ref["month"] == 2, "dry_bulb_c"] = 14.0  # a DB failure in the waived month
    assert vr.ac2_same_year(hist, ref, "chicago")["pass"] is False
    ref.loc[ref["month"] == 2, "dry_bulb_c"] = 10.0
    ref.loc[ref["month"] == 3, "ghi_wh_m2"] = 2000.0  # another GHI month fails
    assert vr.ac2_same_year(hist, ref, "chicago")["pass"] is False


def test_waiver_rendered_as_fail_waived_by_owner_never_pass(vr):
    hist = pd.concat([_frame([2010], 10.0, 5.0, 1000.0), _frame([2011], 10.0, 5.0, 1000.0)])
    ref = _frame([2010], 10.0, 5.0, 1000.0)
    ref.loc[ref["month"] == 2, "year"] = 2011
    ref.loc[ref["month"] == 2, "ghi_wh_m2"] = 1000.0 / 0.737
    a2 = vr.ac2_same_year(hist, ref, "chicago")
    assert vr._ac2_verdict(a2) == "PASS with 1 waived month"
    assert vr._ac2_verdict(a2, "ghi") == "PASS with 1 waived month"
    assert vr._ac2_verdict(a2, "db") == "PASS"
    assert vr.AC2_WAIVERS[0]["station"] == "chicago" and vr.AC2_WAIVERS[0]["month"] == 2


def test_same_year_needs_six_comparable_months(vr):
    def with_comparable(n):
        ref = _frame([2010], 10.0, 5.0, 1000.0)
        ref.loc[ref["month"] > n, "year"] = 2024
        return vr.ac2_same_year(_frame([2010], 10.0, 5.0, 1000.0), ref)

    five = with_comparable(5)
    assert five["n_comparable"] == 5 and five["evaluable"] is False
    assert five["pass"] is None and five["verdict"] == "not evaluable"
    assert "db" not in five  # no partial verdict
    six = with_comparable(6)
    assert six["n_comparable"] == 6 and six["evaluable"] is True and six["pass"] is True
    assert vr.AC2_MIN_COMPARABLE == 6
    a2 = {"evaluable": False}
    assert vr._ac2_verdict(a2) == "**NOT EVALUABLE**"


def test_feb_29_is_dropped_from_the_history(vr):
    # source February 2012 is a leap February: 29 days in the history, 28 in TMYx (672 h)
    rows = []
    for m in range(1, 13):
        days = 29 if m == 2 else 28
        for d in range(1, days + 1):
            for h in range(1, 25):
                big = m == 2 and d == 29
                rows.append(
                    {
                        "year": 2012,
                        "month": m,
                        "day": d,
                        "hour": h,
                        "dry_bulb_c": 40.0 if big else 10.0,
                        "dew_point_c": 5.0,
                        "ghi_wh_m2": 50000.0 if big else 100.0,
                        "etr_horiz_wh_m2": 0.0,
                    }
                )
    hist = pd.DataFrame(rows)
    ref = hist[~((hist["month"] == 2) & (hist["day"] == 29))].assign(dry_bulb_c=10.0)
    ref = ref.assign(ghi_wh_m2=100.0)
    res = vr.ac2_same_year(hist, ref)
    feb = res["months"][1]
    assert feb["hist_hours"] == 28 * 24
    assert feb["db"] == pytest.approx(10.0)  # the 40 C leap day is gone
    assert feb["ghi_kwh"] == pytest.approx(28 * 24 * 100 / 1000)
    assert res["pass"] is True and feb["ghi_delta_rel"] == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("delta", "name", "ok"),
    [(1.5, "db", True), (1.51, "db", False), (2.0, "dp", True), (2.01, "dp", False)],
)
def test_per_month_db_dp_limits(vr, delta, name, ok):
    col = {"db": "dry_bulb_c", "dp": "dew_point_c"}[name]

    def edit(ref):
        ref.loc[ref["month"] == 1, col] += -delta

    res = _same(vr, ref_edit=edit)
    assert res["months"][0][f"{name}_ok"] is ok


@pytest.mark.parametrize(
    ("per_month", "name", "ok"),
    [(0.79, "db", True), (0.81, "db", False), (0.99, "dp", True), (1.01, "dp", False)],
)
def test_mean_limits_db_dp(vr, per_month, name, ok):
    col = {"db": "dry_bulb_c", "dp": "dew_point_c"}[name]

    def edit(ref):
        ref[col] = ref[col] - per_month  # every month off by the same amount, inside month limits

    res = _same(vr, ref_edit=edit)
    assert res[name]["pass_months"] is True
    assert res[name]["pass_mean"] is ok and res[name]["pass"] is ok


@pytest.mark.parametrize(("rel", "ok"), [(0.079, True), (0.081, False)])
def test_annual_ghi_limit(vr, rel, ok):
    def edit(ref):
        ref["ghi_wh_m2"] = 1000.0 / (1 + rel)  # MeteoMan = +rel against TMYx, every month

    res = _same(vr, ref_edit=edit)
    assert res["ghi"]["pass_months"] is True  # 8 % is inside the 15 % month limit
    assert res["ghi"]["pass_annual"] is ok
    assert res["ghi"]["annual_rel"] == pytest.approx(rel, abs=1e-3)


def test_ghi_month_limits_relative_and_absolute_basis(vr):
    # relative basis (TMYx month >= 20 kWh/m2): +-15 %
    assert vr._ghi_month_ok(115.0, 100.0)[:2] == ("rel", True)
    assert vr._ghi_month_ok(115.5, 100.0)[:2] == ("rel", False)
    assert vr._ghi_month_ok(85.0, 100.0)[:2] == ("rel", True)
    assert vr._ghi_month_ok(84.5, 100.0)[:2] == ("rel", False)
    # exactly 20 kWh/m2 is still relative; 3 kWh would be 15 % of 20 and passes both ways
    assert vr._ghi_month_ok(23.0, 20.0)[:2] == ("rel", True)
    assert vr._ghi_month_ok(23.5, 20.0)[:2] == ("rel", False)
    # absolute basis (below 20 kWh/m2): +-3 kWh/m2, even where that is far above 15 %
    assert vr._ghi_month_ok(14.0, 12.0)[:2] == ("abs", True)  # +16.7 %: fails 15 %, passes 3 kWh
    assert vr._ghi_month_ok(15.0, 12.0)[:2] == ("abs", True)  # exactly 3 kWh
    assert vr._ghi_month_ok(15.1, 12.0)[:2] == ("abs", False)
    assert vr._ghi_month_ok(9.0, 12.0)[:2] == ("abs", True)
    assert vr._ghi_month_ok(8.9, 12.0)[:2] == ("abs", False)
    assert vr._ghi_month_ok(19.9, 19.99)[0] == "abs"


def test_ac2_ghi_basis_is_recorded_per_month(vr):
    hist = _frame([2010], 10.0, 5.0, 10.0)  # 0.24 kWh per month: absolute basis everywhere
    ref = _frame([2010], 10.0, 5.0, 10.0)
    res = vr.ac2_same_year(hist, ref)
    assert {e["ghi_basis"] for e in res["months"]} == {"abs"}
    hist = _frame([2010], 10.0, 5.0, 1000.0)
    ref = _frame([2010], 10.0, 5.0, 1000.0)
    assert {e["ghi_basis"] for e in vr.ac2_same_year(hist, ref)["months"]} == {"rel"}


@pytest.mark.parametrize(
    ("shift_min", "ok"), [(9.7, True), (10.3, False), (-9.7, True), (-10.3, False)]
)
def test_centroid_limit_is_ten_minutes(vr, shift_min, ok):
    res = vr.ac7_centroid(_sun_days(30, shift_min / 60.0, 0.8))
    assert res["centroid_offset_min"] == pytest.approx(shift_min, abs=0.3)
    assert res["pass"] is ok


def test_centroid_clear_day_count_boundary(vr):
    assert vr.ac7_centroid(_sun_days(19, 0.0, 0.8))["pass"] is None
    assert vr.ac7_centroid(_sun_days(20, 0.0, 0.8))["pass"] is True


def test_check_without_a_key_is_blocked_not_a_traceback(vr, monkeypatch, tmp_path):
    monkeypatch.delenv("CDSAPI_KEY", raising=False)
    monkeypatch.setattr(vr, "external_dir", lambda: tmp_path)
    monkeypatch.setattr(vr, "load_env_file", lambda: None)
    with pytest.raises(vr.Blocked) as exc:
        vr.stage_check(tmp_path / "run", ["chicago"])
    assert exc.value.kind == "capability" and "CDSAPI_KEY" in str(exc.value)
    assert "no download" in str(exc.value)


# --- round 3: raw versus waiver-adjusted result, rendering, centroid gate ----------------------


def _chicago_style(vr, station="chicago"):
    hist = pd.concat([_frame([2010], 10.0, 5.0, 1000.0), _frame([2011], 10.0, 5.0, 1000.0)])
    ref = _frame([2010], 10.0, 5.0, 1000.0)
    ref.loc[ref["month"] == 2, "year"] = 2011
    ref.loc[ref["month"] == 2, "ghi_wh_m2"] = 1000.0 / 0.737  # MeteoMan -26.3 %
    return vr.ac2_same_year(hist, ref, station)


def test_raw_and_waiver_adjusted_ghi_months_are_separate_fields(vr):
    a2 = _chicago_style(vr)
    ghi = a2["ghi"]
    assert ghi["pass_months"] is False  # raw: February is outside 15 %
    assert ghi["pass_months_after_waivers"] is True
    assert ghi["pass"] is True  # driven by the adjusted field
    assert a2["failed_months"]["ghi"] == [2]
    assert a2["verdict"] == "PASS with 1 waived month"


def test_without_the_waiver_entry_the_same_month_fails_the_station(vr, monkeypatch):
    a2 = _chicago_style(vr, station=None)
    assert a2["verdict"] == "FAIL" and a2["pass"] is False
    assert a2["ghi"]["pass_months"] is False and a2["ghi"]["pass_months_after_waivers"] is False
    monkeypatch.setattr(vr, "AC2_WAIVERS", ())
    a2 = _chicago_style(vr)
    assert a2["verdict"] == "FAIL" and a2["ghi"]["pass"] is False


def test_unwaived_stations_keep_both_fields_equal(vr):
    ghi = _same(vr)["ghi"]
    assert ghi["pass_months"] is True and ghi["pass_months_after_waivers"] is True


def test_render_never_says_months_pass_for_a_waived_month(vr):
    text = vr._ghi_months_text(_chicago_style(vr))
    assert "months PASS" not in text
    assert text.startswith("months **FAIL**") and "Feb" in text and "waived by owner" in text
    assert vr._ghi_months_text(_same(vr)) == "months PASS"


def test_waiver_reason_says_about_5_percent_with_the_real_range(vr):
    reason = vr.AC2_WAIVERS[0]["reason"]
    assert "within 5 %" not in reason
    assert "about 5 % (\u22125.2 % to +4.3 % on Feb 4, 10, 18 and 19)" in reason


@pytest.mark.parametrize(
    ("offset", "ok"),
    [(10.0, True), (-10.0, True), (10.01, False), (-10.01, False), (0.0, True)],
)
def test_centroid_ok_boundary_is_inclusive_at_ten_minutes(vr, offset, ok):
    assert vr._centroid_ok(offset) is ok
