"""Independent round-1 tester checks for T16 (architect's four required changes)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData
from meteoman.preprocess.fill import fill_gaps
from meteoman.timegrid import lst_grid

COLS = (v.DRY_BULB, v.DEW_POINT, v.PRESSURE, v.WIND_SPEED, v.WIND_DIR)
BASE = {
    v.DRY_BULB: 10.0,
    v.DEW_POINT: 5.0,
    v.PRESSURE: 100000.0,
    v.WIND_SPEED: 4.0,
    v.WIND_DIR: 180.0,
}


def _hd(grid, **over):
    hd = HourlyData.empty(grid, COLS)
    for c in COLS:
        hd.values[c] = over.get(c, np.full(len(grid), BASE[c]))
        hd.flags[c] = np.uint8(Flag.OBSERVED)
    return hd


def _gap(hd, col, start, length):
    hd.values.iloc[start : start + length, hd.values.columns.get_loc(col)] = np.nan
    hd.flags.iloc[start : start + length, hd.flags.columns.get_loc(col)] = np.uint8(Flag.MISSING)


def _era(grid, **over):
    return pd.DataFrame({c: over.get(c, np.full(len(grid), BASE[c])) for c in COLS}, index=grid)


def test_item1_absent_vs_all_missing_pressure_same_share_and_excluded():
    grid = lst_grid("2023-01-01", "2023-01-31", 0.0)
    absent = _hd(grid)
    absent = HourlyData(
        values=absent.values.drop(columns=v.PRESSURE),
        flags=absent.flags.drop(columns=v.PRESSURE),
        sources=dict(absent.sources),
        qc_failed=absent.qc_failed.drop(columns=v.PRESSURE),
    )
    missing = _hd(grid)
    _gap(missing, v.PRESSURE, 0, len(grid))
    res = []
    for hd in (absent, missing):
        _, st = fill_gaps(hd, None, 0.0)
        res.append((st.month_shares[(2023, 1)], [(e.year, e.month) for e in st.excluded_months]))
    assert res[0] == res[1]
    assert res[0][0] == pytest.approx(0.25)
    assert res[0][1] == [(2023, 1)]


@pytest.mark.parametrize("bad", [np.inf, -np.inf])
def test_item2_3_4_nonfinite_era5(bad):
    grid = lst_grid("2023-01-01", "2023-01-31", 0.0)
    hd = _hd(grid)
    _gap(hd, v.DRY_BULB, 0, 504)  # 240 observed remain
    e = np.full(len(grid), 8.0)
    e[600] = bad  # on an observed hour
    e[100] = bad  # in the gap
    out, st = fill_gaps(hd, _era(grid, **{v.DRY_BULB: e}), 0.0)
    m = st.bias_models[(v.DRY_BULB, 1)]
    assert m.n_overlap == 239
    assert m.corrected is False
    db = out.values[v.DRY_BULB].to_numpy()
    fl = out.flags[v.DRY_BULB].to_numpy()
    assert np.isnan(db[100]) and fl[100] == Flag.MISSING
    rest = np.delete(np.arange(504), 100)
    assert (db[rest] == 8.0).all()
    assert (fl[rest] == Flag.FILLED_REANALYSIS).all()
    assert "FILL_UNCORRECTED_REANALYSIS" in {w.code for w in st.warnings}
    # observed hours untouched
    assert (db[504:] == 10.0).all()


def test_nan_only_era5_gap_stays_missing_and_neighbours_fill():
    grid = lst_grid("2023-01-01", "2023-01-31", 0.0)
    hd = _hd(grid)
    _gap(hd, v.DRY_BULB, 100, 30)
    e = np.full(len(grid), 9.0)
    e[100:115] = np.nan
    out, _ = fill_gaps(hd, _era(grid, **{v.DRY_BULB: e}), 0.0)
    fl = out.flags[v.DRY_BULB].to_numpy()
    assert np.isnan(out.values[v.DRY_BULB].to_numpy()[100:115]).all()
    assert (fl[100:115] == Flag.MISSING).all()
    assert (fl[115:130] == Flag.FILLED_REANALYSIS).all()


def test_overflowing_ratio_not_written():
    grid = lst_grid("2023-01-01", "2023-01-31", 0.0)
    hd = _hd(grid, **{v.WIND_SPEED: np.full(len(grid), 1e300)})
    _gap(hd, v.WIND_SPEED, 0, 20)
    e = np.full(len(grid), 1e-10)
    e[:20] = 1e100
    out, st = fill_gaps(hd, _era(grid, **{v.WIND_SPEED: e}), 0.0)
    assert st.bias_models[(v.WIND_SPEED, 1)].corrected
    ws = out.values[v.WIND_SPEED].to_numpy()[:20]
    assert np.isnan(ws).all()
    assert (out.flags[v.WIND_SPEED].to_numpy()[:20] == Flag.MISSING).all()
