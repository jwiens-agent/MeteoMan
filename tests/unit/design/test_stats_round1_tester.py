"""T23 round 1 tester: wind direction votes only on its own eligibility flag."""

import math

import numpy as np
import pandas as pd

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData
from meteoman.design.stats import compute_design_stats

CORE = [v.DRY_BULB, v.DEW_POINT, v.WIND_SPEED, v.PRESSURE]


def build(wd, dir_flags=None, db=None):
    n = 24
    idx = pd.date_range("2020-01-01 01:00", periods=n, freq="h", tz="UTC")
    db = np.full(n, 30.0) if db is None else np.asarray(db, float)
    vals = pd.DataFrame(
        {
            v.DRY_BULB: db,
            v.DEW_POINT: np.full(n, 10.0),
            v.WIND_SPEED: np.full(n, 3.0),
            v.WIND_DIR: np.asarray(wd, float),
            v.PRESSURE: np.full(n, 101325.0),
        },
        index=idx,
    )
    fl = pd.DataFrame(0, index=idx, columns=vals.columns, dtype=np.uint8)
    if dir_flags is not None:
        fl[v.WIND_DIR] = np.asarray(dir_flags, np.uint8)
    return HourlyData(
        values=vals,
        flags=fl,
        sources={},
        qc_failed=pd.DataFrame(False, index=idx, columns=vals.columns),
    )


def mixed_probe():
    wd = np.full(24, 0.0)
    fl = np.zeros(24, np.uint8)
    db = np.full(24, 10.0)
    db[:9] = 30.0
    wd[:4] = 90.0
    wd[4:9] = 270.0
    fl[4:9] = Flag.INTERPOLATED
    # hours 9+ are cold with speed 3 and direction 0: never in the cooling pool band
    return build(wd, fl, db=db)


def cool(st):
    r = st.select(month=1, type="cooling", metric="DB", percentile=0.4)
    assert len(r) == 1
    return r[0]


def test_mixed_provenance_probe_public_api():
    data = mixed_probe()
    a = cool(compute_design_stats(data, 0.0))
    b = cool(compute_design_stats(data, 0.0, eligibility={Flag.OBSERVED, Flag.INTERPOLATED}))
    assert a.wind_dir_deg == 90.0
    assert b.wind_dir_deg == 270.0
    assert a.n_coincident_hours == b.n_coincident_hours
    assert a.n_hours == b.n_hours == 24
    assert a.wind_speed_ms == b.wind_speed_ms == 3.0
    assert a.value == b.value == 30.0
    assert a.band == b.band


def test_mask_without_wind_dir_column_no_votes_others_unchanged():
    data = mixed_probe()
    default = compute_design_stats(data, 0.0)

    def core_only(d):
        return d.flags[CORE].eq(0)  # no wind_dir column at all

    st = compute_design_stats(data, 0.0, eligibility=core_only)
    assert math.isnan(cool(st).wind_dir_deg)
    d_lines = default.to_csv().splitlines()
    s_lines = st.to_csv().splitlines()
    assert len(d_lines) == len(s_lines)
    for dl, sl in zip(d_lines, s_lines, strict=True):
        dc, sc = dl.split(","), sl.split(",")
        dc[10] = sc[10] = ""  # wind_dir_deg column
        assert dc == sc
    # hours not dropped from the pool
    assert cool(st).n_hours == cool(default).n_hours == 24
    assert cool(st).n_coincident_hours == cool(default).n_coincident_hours


def test_core_hours_eligible_even_when_direction_ineligible():
    # every direction interpolated: default run has no vote, but the means/counts are the same
    wd = np.full(24, 90.0)
    data = build(wd, np.full(24, Flag.INTERPOLATED))
    st = compute_design_stats(data, 0.0)
    r = cool(st)
    assert math.isnan(r.wind_dir_deg)
    assert r.n_hours == 24 and r.n_coincident_hours > 0
    assert r.wind_speed_ms == 3.0


def test_non_finite_direction_casts_no_vote_but_hour_counts():
    wd = np.full(24, 90.0)
    wd[0] = np.nan
    ref = cool(compute_design_stats(build(np.full(24, 90.0)), 0.0))
    r = cool(compute_design_stats(build(wd), 0.0))
    assert r.wind_dir_deg == 90.0
    assert r.n_hours == ref.n_hours
    assert r.n_coincident_hours == ref.n_coincident_hours
    assert r.wind_speed_ms == ref.wind_speed_ms


def test_custom_rule_can_make_direction_eligible_independently():
    data = mixed_probe()

    def rule(d):
        m = d.flags.eq(0)
        m[v.WIND_DIR] = True  # direction eligible regardless of its flag
        return m

    r = cool(compute_design_stats(data, 0.0, eligibility=rule))
    assert r.wind_dir_deg == 270.0
