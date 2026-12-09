"""Independent tester checks for T16 gap filling (expected values recomputed by hand)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData
from meteoman.preprocess.fill import fill_gaps
from meteoman.timegrid import lst_grid

COLS = (v.DRY_BULB, v.DEW_POINT, v.PRESSURE, v.WIND_SPEED, v.WIND_DIR)


def _hd(grid, **over):
    n = len(grid)
    hd = HourlyData.empty(grid, COLS)
    base = {
        v.DRY_BULB: np.full(n, 10.0),
        v.DEW_POINT: np.full(n, 5.0),
        v.PRESSURE: np.full(n, 100000.0),
        v.WIND_SPEED: np.full(n, 4.0),
        v.WIND_DIR: np.full(n, 180.0),
    }
    base.update(over)
    for c, a in base.items():
        hd.values[c] = a
        hd.flags[c] = np.uint8(Flag.OBSERVED)
    return hd


def _gap(hd, col, start, length):
    hd.values.iloc[start : start + length, hd.values.columns.get_loc(col)] = np.nan
    hd.flags.iloc[start : start + length, hd.flags.columns.get_loc(col)] = np.uint8(Flag.MISSING)


def _flags(res, col, start, length):
    return set(res.flags[col].iloc[start : start + length].astype(int))


def test_gap_boundary_6_vs_7_and_observed_untouched():
    grid = lst_grid("2023-01-01", "2023-12-31", 0.0)
    rng = np.random.default_rng(1)
    t = 10 + rng.normal(size=len(grid))
    hd = _hd(grid, **{v.DRY_BULB: t.copy()})
    _gap(hd, v.DRY_BULB, 200, 6)
    _gap(hd, v.DRY_BULB, 400, 7)
    era = _hd(grid, **{v.DRY_BULB: np.full(len(grid), 99.0)}).values
    obs_mask = hd.flags[v.DRY_BULB].to_numpy() == Flag.OBSERVED
    before = hd.values.copy()
    res, _ = fill_gaps(hd, era, 0.0)
    assert _flags(res, v.DRY_BULB, 200, 6) == {int(Flag.INTERPOLATED)}
    assert _flags(res, v.DRY_BULB, 400, 7) == {int(Flag.FILLED_REANALYSIS)}
    # hand-computed linear interpolation
    lo, hi = t[199], t[206]
    exp = [lo + (k / 7) * (hi - lo) for k in range(1, 7)]
    assert np.allclose(res.values[v.DRY_BULB].iloc[200:206], exp)
    # observed never changed; input untouched
    assert np.array_equal(res.values[v.DRY_BULB].to_numpy()[obs_mask], t[obs_mask])
    assert before.equals(hd.values) or before.fillna(-1).equals(hd.values.fillna(-1))
    assert np.isnan(hd.values[v.DRY_BULB].iloc[200])


def test_wind_direction_wrap_350_to_10():
    grid = lst_grid("2023-01-01", "2023-01-31", 0.0)
    d = np.full(len(grid), 350.0)
    d[10:] = 10.0
    hd = _hd(grid, **{v.WIND_DIR: d})
    _gap(hd, v.WIND_DIR, 3, 4)
    d[3:7] = np.nan
    hd.values[v.WIND_DIR] = d
    hd.values.iloc[3:7, hd.values.columns.get_loc(v.WIND_DIR)] = np.nan
    # make endpoints 350 at idx 2 and 10 at idx 7
    hd.values.iloc[7:, hd.values.columns.get_loc(v.WIND_DIR)] = 10.0
    res, _ = fill_gaps(hd, None, 0.0)
    got = res.values[v.WIND_DIR].iloc[3:7].to_numpy()
    diff = np.abs((got + 180) % 360 - 180)
    assert (diff <= 10 + 1e-6).all(), got
    assert _flags(res, v.WIND_DIR, 3, 4) == {int(Flag.INTERPOLATED)}


def test_independent_bias_ratio_and_share():
    grid = lst_grid("2023-01-01", "2023-12-31", 0.0)
    n = len(grid)
    rng = np.random.default_rng(7)
    era_t = 15 + 5 * rng.normal(size=n)
    era_w = 3 + rng.random(n)
    stn_t = era_t + 1.5 + 0.1 * rng.normal(size=n)
    stn_w = era_w * 1.25
    hd = _hd(grid, **{v.DRY_BULB: stn_t.copy(), v.WIND_SPEED: stn_w.copy()})
    era = _hd(grid, **{v.DRY_BULB: era_t, v.WIND_SPEED: era_w}).values
    # gap in June (hours of year ~ 3600): 10 h in T and wind
    s = 24 * 160
    _gap(hd, v.DRY_BULB, s, 10)
    _gap(hd, v.WIND_SPEED, s, 10)
    res, st = fill_gaps(hd, era, 0.0)
    june = grid.month == 6  # hour-ending UTC; LST hour start = end - 1h
    june = (grid - pd.Timedelta(hours=1)).month == 6
    sel = june & ~np.isin(np.arange(n), np.arange(s, s + 10))
    bias = stn_t[sel].mean() - era_t[sel].mean()
    ratio = stn_w[sel].mean() / era_w[sel].mean()
    assert abs(bias - 1.5) < 0.05
    exp_t = era_t[s : s + 10] + bias
    exp_w = era_w[s : s + 10] * ratio
    assert np.allclose(res.values[v.DRY_BULB].iloc[s : s + 10], exp_t, atol=1e-9)
    assert np.allclose(res.values[v.WIND_SPEED].iloc[s : s + 10], exp_w, rtol=1e-9)
    assert abs(ratio / 1.25 - 1) < 0.02
    # exclusion share recomputed: 20 non-observed cells / (hours_in_june * 4 core vars)
    nj = int(june.sum())
    assert abs(st.month_shares[(2023, 6)] - 20 / (nj * 4)) < 1e-12


def test_exclusion_threshold_independent():
    grid = lst_grid("2023-01-01", "2023-03-31", 0.0)
    n = len(grid)
    hd = _hd(grid)
    jan = np.flatnonzero((grid - pd.Timedelta(hours=1)).month == 1)
    # 25% of January core cells: DB gap of 25%*4*N... use DB only -> need 100% of DB for 25%
    # use DB+DP fully missing (50%) in the first half of January -> 25% of core cells
    half = len(jan) // 2
    for c in (v.DRY_BULB, v.DEW_POINT):
        _gap(hd, c, int(jan[0]), half)
    era = _hd(grid).values
    _, st = fill_gaps(hd, era, 0.0)
    exp = 2 * half / (4 * len(jan))
    assert abs(st.month_shares[(2023, 1)] - exp) < 1e-12
    assert exp > 0.20 and [(e.year, e.month) for e in st.excluded_months] == [(2023, 1)]
    # now 15%
    hd2 = _hd(grid)
    k = int(0.15 * 4 * len(jan) / 2)
    for c in (v.DRY_BULB, v.DEW_POINT):
        _gap(hd2, c, int(jan[0]), k)
    _, st2 = fill_gaps(hd2, era, 0.0)
    assert 0.14 < st2.month_shares[(2023, 1)] < 0.16 and not st2.excluded_months
    assert n > 0
