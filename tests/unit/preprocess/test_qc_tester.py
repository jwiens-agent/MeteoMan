"""Independent tester checks for T15 QC (PLAN 3.3). Written without reusing test_qc helpers."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.preprocess.qc import QcConfig, qc
from meteoman.solar.position import interval_sun
from meteoman.timegrid import lst_grid

SITE = Site(lat=45.0, lon=10.0, elevation_m=100.0, tz_offset_h=1.0, name="tester")
N = 24 * 10


def make(cols, **series) -> HourlyData:
    grid = lst_grid("2022-07-01", "2022-07-10", 1.0)
    hd = HourlyData.empty(grid, tuple(cols))
    n = len(grid)
    for c in cols:
        hd.values[c] = series.get(c, np.zeros(n))
        hd.flags[c] = np.uint8(Flag.OBSERVED)
    return hd


def wiggle(base: float, n: int = N, amp: float = 0.4) -> np.ndarray:
    return base + amp * np.sin(np.arange(n) * 0.7 + 0.3)  # never repeats exactly


def test_defaults_match_plan_3_3():
    c = QcConfig()
    assert c.dry_bulb_range_c == (-90.0, 60.0)
    assert c.dew_point_range_c == (-90.0, 35.0)
    assert c.pressure_range_pa == (30000.0, 110000.0)
    assert c.wind_speed_range_ms == (0.0, 60.0)
    assert c.wind_dir_range_deg == (0.0, 360.0)
    assert c.sky_cover_range_tenths == (0.0, 10.0)
    assert (c.ghi_etr_factor, c.ghi_margin_wm2) == (1.1, 50.0)
    assert (c.step_dry_bulb_k, c.step_dew_point_k, c.step_pressure_pa) == (10.0, 10.0, 1000.0)
    assert c.stuck_hours == 12
    assert c.stuck_excluded_wind_speed == 0.0
    assert c.dp_correction_band_k == 0.5


@pytest.mark.parametrize(
    ("col", "delta", "fails"),
    [
        (v.DRY_BULB, 10.0, False),
        (v.DRY_BULB, 10.5, True),
        (v.DEW_POINT, 10.5, True),
        (v.PRESSURE, 1000.0, False),
        (v.PRESSURE, 1001.0, True),
    ],
)
def test_step_threshold(col, delta, fails):
    base = {v.DRY_BULB: 20.0, v.DEW_POINT: 5.0, v.PRESSURE: 95000.0}[col]
    s = wiggle(base, amp=0.1 if col != v.PRESSURE else 5.0)
    s[100] += delta
    hd = make([col], **{col: s})
    out, stats = qc(hd, SITE)
    assert out.qc_failed[col].to_numpy().nonzero()[0].tolist() == ([100] if fails else [])
    assert stats.n_failed == int(fails)


def test_downward_spike_flags_only_spike_and_sets_missing():
    s = wiggle(20.0)
    s[50] -= 15
    out, stats = qc(make([v.DRY_BULB], **{v.DRY_BULB: s}), SITE)
    assert out.qc_failed[v.DRY_BULB].to_numpy().nonzero()[0].tolist() == [50]
    assert np.isnan(out.values[v.DRY_BULB].iloc[50])
    assert out.flags[v.DRY_BULB].iloc[50] == Flag.MISSING
    assert out.values[v.DRY_BULB].iloc[49] == pytest.approx(s[49])
    assert stats.total("step") == 1


def test_sustained_step_not_flagged():
    s = wiggle(10.0)
    s[100:] += 12
    out, _ = qc(make([v.DRY_BULB], **{v.DRY_BULB: s}), SITE)
    assert not out.qc_failed[v.DRY_BULB].any()


@pytest.mark.parametrize(("hours", "fails"), [(11, False), (12, True), (20, True)])
def test_stuck_run_length(hours, fails):
    s = wiggle(12.0)
    s[30 : 30 + hours] = 12.0
    out, stats = qc(make([v.DRY_BULB], **{v.DRY_BULB: s}), SITE)
    assert out.qc_failed[v.DRY_BULB].sum() == (hours if fails else 0)
    assert stats.total("stuck") == (hours if fails else 0)


def test_stuck_wind_speed_nonzero_fails_but_calm_20h_does_not():
    w = wiggle(4.0)
    w[10:22] = 4.0  # stuck at 4 m/s, 12 h
    w[100:120] = 0.0  # 20 h calm
    out, stats = qc(make([v.WIND_SPEED], **{v.WIND_SPEED: w}), SITE)
    assert out.qc_failed[v.WIND_SPEED].to_numpy().nonzero()[0].tolist() == list(range(10, 22))
    assert (out.values[v.WIND_SPEED].iloc[100:120] == 0.0).all()
    assert stats.total("stuck") == 12


def test_dp_consistency_cases():
    db = wiggle(10.0)
    dp = db - 3.0
    dp[20] = db[20] + 0.3
    dp[40] = db[40] + 2.0
    dp[60] = db[60] + 0.5
    out, stats = qc(make([v.DRY_BULB, v.DEW_POINT], **{v.DRY_BULB: db, v.DEW_POINT: dp}), SITE)
    assert out.values[v.DEW_POINT].iloc[20] == pytest.approx(db[20])
    assert not out.qc_failed[v.DEW_POINT].iloc[20]
    assert out.values[v.DEW_POINT].iloc[60] == pytest.approx(db[60])
    assert np.isnan(out.values[v.DEW_POINT].iloc[40]) and out.qc_failed[v.DEW_POINT].iloc[40]
    assert stats.total("consistency_corrected") == 2
    assert stats.total("consistency") == 1
    assert not out.qc_failed[v.DRY_BULB].any()


def test_ghi_limit_from_solar_etr():
    grid = lst_grid("2022-07-01", "2022-07-02", 1.0)
    sun = interval_sun(grid, SITE.lat, SITE.lon, SITE.elevation_m)
    i = int(np.argmax(sun["etr_horiz"].to_numpy()))
    lim = 1.1 * float(sun["etr_horiz"].iloc[i]) + 50.0
    dni_lim = float(sun["etr_dni"].iloc[i])
    hd = make([v.GHI, v.DNI])
    hd.values.loc[:, v.GHI] = 0.0
    hd.values.iloc[i, hd.values.columns.get_loc(v.GHI)] = lim + 1
    j = i + 24
    hd.values.iloc[j, hd.values.columns.get_loc(v.GHI)] = lim - 1 if j < len(grid) else 0
    hd.values.iloc[i, hd.values.columns.get_loc(v.DNI)] = dni_lim + 1
    out, stats = qc(hd, SITE)
    assert out.qc_failed[v.GHI].to_numpy().nonzero()[0].tolist() == [i]
    assert out.qc_failed[v.DNI].to_numpy().nonzero()[0].tolist() == [i]
    assert stats.total("range", v.GHI) == 1


def test_input_unchanged_and_missing_columns_ok():
    s = wiggle(20.0)
    s[50] += 30
    hd = make([v.DRY_BULB], **{v.DRY_BULB: s})
    before = hd.values.copy()
    qc(hd, SITE)
    pd.testing.assert_frame_equal(hd.values, before)
    assert not hd.qc_failed.any().any()


def test_counts_use_lst_month():
    # UTC grid; site UTC+1: a failure at LST Aug 1 00:xx belongs to August.
    grid = lst_grid("2022-07-30", "2022-08-02", 1.0)
    hd = HourlyData.empty(grid, (v.WIND_DIR,))
    hd.values[v.WIND_DIR] = 100.0
    hd.flags[v.WIND_DIR] = np.uint8(Flag.OBSERVED)
    local = grid.tz_convert(None) + pd.Timedelta(hours=1 - 1)
    k = int(np.flatnonzero((local.month == 8) & (local.day == 1))[0])
    hd.values.iloc[k, 0] = 400.0
    _, stats = qc(hd, SITE)
    row = stats.counts.iloc[0]
    assert (row["variable"], row["month"], row["check"], row["count"]) == (
        v.WIND_DIR,
        8,
        "range",
        1,
    )
