"""Tester: every LST consumer agrees with epw_fields across New Year (issue scenario)."""

from __future__ import annotations

from collections import Counter

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.design.stats import CORE_VARIABLES, _hour_table
from meteoman.epw.build import local_fields
from meteoman.preprocess.fill import _local_year_month
from meteoman.preprocess.qc import QcConfig, qc
from meteoman.timegrid import epw_fields, lst_grid, to_lst
from meteoman.tmy.fs import daily_indices

TZS = [5.1, -9.3, 5.75, -3.5]


def _hd(grid, cols, value=10.0):
    hd = HourlyData.empty(grid, cols)
    for c in cols:
        hd.values[c] = value
        hd.flags[c] = np.uint8(Flag.OBSERVED)
    return hd


def _all_ok(d: HourlyData) -> pd.DataFrame:
    return pd.DataFrame(True, index=d.values.index, columns=d.values.columns)


@pytest.mark.parametrize("tz", TZS)
def test_issue_scenario_new_year_all_consumers(tz):
    grid = lst_grid("2023-12-31", "2024-01-01", tz)
    y, m, d, h = epw_fields(grid, tz)
    pos = [i for i in range(len(grid)) if (y[i], m[i], d[i], h[i]) == (2024, 1, 1, 1)]
    assert len(pos) == 1
    i = pos[0]
    want = Counter(zip(y.tolist(), m.tolist(), strict=True))
    assert want[(2024, 1)] == 24
    assert want[(2023, 12)] == 24

    # QC: every value fails range; per-(year, month) counts equal epw_fields
    hd = _hd(grid, (v.DRY_BULB,), 999.0)
    site = Site(lat=40.0, lon=0.0, elevation_m=0.0, tz_offset_h=tz, name="t")
    _, stats = qc(hd, site, QcConfig())
    got = Counter()
    for r in stats.counts.itertuples():
        got[(r.year, r.month)] += r.count
    assert got == want

    # fill_counts and fill shares
    fc = _hd(grid, (v.DRY_BULB,)).fill_counts(tz)
    got = Counter()
    for r in fc.itertuples():
        got[(r.year, r.month)] += r.count
    assert got == want
    ys, ms = _local_year_month(grid, tz)
    assert (int(ys[i]), int(ms[i])) == (2024, 1)

    # EPW builder
    assert local_fields(grid, tz).iloc[i].tolist() == [2024, 1, 1, 1]

    # design stats
    full = _hd(grid, CORE_VARIABLES)
    full.values[v.PRESSURE] = 100000.0
    full.values[v.DEW_POINT] = 5.0
    t = _hour_table(full, tz, _all_ok)
    assert (int(t["year"].iloc[i]), int(t["month"].iloc[i])) == (2024, 1)

    # TMY FS day grouping
    tm = _hd(grid, (v.DRY_BULB, v.DEW_POINT, v.WIND_SPEED, v.GHI, v.DNI))
    days = daily_indices(tm.values, tz).index
    assert list(days) == [pd.Timestamp("2023-12-31"), pd.Timestamp("2024-01-01")]


@pytest.mark.parametrize("tz", TZS)
def test_to_lst_whole_hours(tz):
    grid = lst_grid("2023-12-31", "2024-01-01", tz)
    lst = to_lst(grid, tz)
    assert (lst == lst.floor("h")).all()


def test_qc_config_followups():
    for bad in (-0.1, float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError):
            QcConfig(dp_correction_band_k=bad)
    QcConfig(dp_correction_band_k=0.0)
    with pytest.raises(TypeError):
        QcConfig(stuck_tolerance=0)  # type: ignore[call-arg]
