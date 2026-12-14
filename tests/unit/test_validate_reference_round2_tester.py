"""Tester round 2 (T33): waiver, minimum coverage, Feb 29 and limit boundaries (synthetic data)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "validate_reference.py"
STORED = Path("/Volumes/Samsung USB/hermes/data/MeteoMan/validation/2026-12-11/results.json")
SRC_YEAR = 2011
LOW = 48 / 0.737  # ref Feb kWh so that mine/ref - 1 = -26.3 %


@pytest.fixture(scope="module")
def vr():
    spec = importlib.util.spec_from_file_location("validate_reference_tester_r2", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _hist(db=10.0, dp=5.0, year=SRC_YEAR, months=range(1, 13), feb29=None):
    """One year, 2 days per month, 24 h each; 1000 Wh/m2 per hour = 48 kWh per month."""
    rows = [(year, m, d, h, db, dp, 1000.0) for m in months for d in (1, 2) for h in range(1, 25)]
    if feb29 is not None:
        rows += [(year, 2, 29, h, feb29, feb29, 0.0) for h in range(1, 25)]
    df = pd.DataFrame(
        rows, columns=["year", "month", "day", "hour", "dry_bulb_c", "dew_point_c", "ghi_wh_m2"]
    )
    df["etr_horiz_wh_m2"] = 0.0
    return df


def _ref(year=SRC_YEAR, ghi_month_kwh=48.0, ghi_override=None):
    rows = []
    for m in range(1, 13):
        kwh = (ghi_override or {}).get(m, ghi_month_kwh)
        rows += [(year, m, 10.0, 5.0, kwh * 1000.0 / 48)] * 48
    return pd.DataFrame(rows, columns=["year", "month", "dry_bulb_c", "dew_point_c", "ghi_wh_m2"])


def test_waiver_is_fail_but_station_passes(vr):
    res = vr.ac2_same_year(_hist(), _ref(ghi_override={2: LOW}), station="chicago")
    feb = res["months"][1]
    assert feb["ghi_ok"] is False and feb["ghi_waived"] is True
    assert res["failed_months"]["ghi"] == [2]
    assert res["pass"] is True
    assert res["verdict"] == "PASS with 1 waived month"
    assert [w["month"] for w in res["waived"]] == [1 + 1]
    assert res["waived"][0]["owner"] == "owner 2026-12-12"


def test_waiver_rendered_as_fail_waived_not_pass(vr):
    if not STORED.exists():
        pytest.skip("stored run not available")
    md = vr.render_generated(json.loads(STORED.read_text()))
    assert "FAIL (waived by owner)" in md
    assert "PASS with 1 waived month" in md
    line = next(x for x in md.splitlines() if x.startswith("**Waived month:**"))
    assert "FAIL (waived by owner)" in line and "**PASS" not in line


@pytest.mark.parametrize(
    "station,year", [("frankfurt", SRC_YEAR), ("chicago", 2012), (None, SRC_YEAR)]
)
def test_waiver_is_narrow(vr, station, year):
    res = vr.ac2_same_year(
        _hist(year=year), _ref(year=year, ghi_override={2: LOW}), station=station
    )
    assert res["months"][1]["ghi_waived"] is False
    assert res["pass"] is False and res["verdict"] == "FAIL"


def test_waiver_does_not_cover_dry_bulb_or_other_months(vr):
    assert vr.ac2_same_year(_hist(db=13.0), _ref(), station="chicago")["verdict"] == "FAIL"
    res = vr.ac2_same_year(_hist(), _ref(ghi_override={2: LOW, 3: 48 / 0.7}), station="chicago")
    assert res["verdict"] == "FAIL"


@pytest.mark.parametrize("n,evaluable", [(5, False), (6, True), (12, True)])
def test_min_comparable_months(vr, n, evaluable):
    res = vr.ac2_same_year(_hist(months=range(1, n + 1)), _ref(), station="frankfurt")
    assert res["n_comparable"] == n
    assert res["evaluable"] is evaluable
    if evaluable:
        assert res["pass"] is True
    else:
        assert res["pass"] is None and res["verdict"] == "not evaluable"


def test_feb29_dropped(vr):
    res = vr.ac2_same_year(_hist(feb29=40.0), _ref(), station="frankfurt")
    assert res["months"][1]["hist_hours"] == 48
    assert res["months"][1]["db_delta"] == pytest.approx(0.0)
    assert res["pass"] is True


@pytest.mark.parametrize("key,base,limit", [("db", 10.0, 1.5), ("dp", 5.0, 2.0)])
def test_month_limits_boundary(vr, key, base, limit):
    at = vr.ac2_same_year(_hist(**{key: base + limit}), _ref(), station="x")
    over = vr.ac2_same_year(_hist(**{key: base + limit + 0.2}), _ref(), station="x")
    assert at["months"][0][f"{key}_ok"] is True
    assert over["months"][0][f"{key}_ok"] is False


def test_db_mean_limit_boundary(vr):
    def run(k):
        h = _hist()
        h.loc[h["month"] <= k, "dry_bulb_c"] += 1.5
        return vr.ac2_same_year(h, _ref(), station="x")["db"]

    ok, bad = run(6), run(7)  # mean |d| 0.75 vs 0.875 (limit 0.8)
    assert ok["pass_mean"] is True and ok["pass_months"] is True
    assert bad["pass_mean"] is False and bad["pass_months"] is True


def test_dp_mean_limit_boundary(vr):
    def run(k):
        h = _hist()
        h.loc[h["month"] <= k, "dew_point_c"] += 2.0
        return vr.ac2_same_year(h, _ref(), station="x")["dp"]

    ok, bad = run(6), run(7)  # mean |d| 1.0 (limit 1.0) vs 1.167
    assert ok["pass_mean"] is True and bad["pass_mean"] is False
    assert bad["pass_months"] is True


def test_annual_ghi_boundary(vr):
    def run(f):
        return vr.ac2_same_year(_hist(), _ref(ghi_month_kwh=48 / f), station="x")["ghi"]

    assert run(1.07)["pass_annual"] is True
    assert run(1.09)["pass_annual"] is False


def test_ghi_month_basis(vr):
    assert vr._ghi_month_ok(17.0, 20.0)[:2] == ("rel", True)  # -15 %
    assert vr._ghi_month_ok(16.8, 20.0)[:2] == ("rel", False)  # -16 %
    assert vr._ghi_month_ok(16.99, 19.99)[:2] == ("abs", True)  # 3.0 kWh
    assert vr._ghi_month_ok(16.7, 19.99)[:2] == ("abs", False)  # 3.29 kWh
    assert vr._ghi_month_ok(10.0, 12.5)[:2] == ("abs", True)  # -20 % but 2.5 kWh
