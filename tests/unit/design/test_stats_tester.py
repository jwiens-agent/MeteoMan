"""T23 tester: independent recomputation of design-day statistics (own formulas, no psychro)."""

import math

import numpy as np
import pandas as pd

from meteoman.core import variables as v
from meteoman.core.model import HourlyData
from meteoman.design.stats import compute_design_stats

HEADER = (
    "month,type,metric,percentile,value,coincident_db_c,coincident_wb_c,coincident_dp_c,"
    "coincident_h_j_kg,wind_speed_ms,wind_dir_deg,daily_range_k,band,n_coincident_hours,"
    "n_hours,n_years,years,excluded_months"
)
P = 101325.0


def build(db, dp, start="2020-01-01 01:00", ws=3.0, wd=90.0, flags=None):
    db = np.asarray(db, float)
    n = len(db)
    idx = pd.date_range(start, periods=n, freq="h", tz="UTC")
    vals = pd.DataFrame(
        {
            v.DRY_BULB: db,
            v.DEW_POINT: np.broadcast_to(np.asarray(dp, float), n).astype(float),
            v.WIND_SPEED: np.broadcast_to(np.asarray(ws, float), n).astype(float),
            v.WIND_DIR: np.broadcast_to(np.asarray(wd, float), n).astype(float),
            v.PRESSURE: np.full(n, P),
        },
        index=idx,
    )
    fl = pd.DataFrame(0, index=idx, columns=vals.columns, dtype=np.uint8)
    if flags is not None:
        fl[:] = np.asarray(flags, np.uint8)[:, None]
    return HourlyData(
        values=vals,
        flags=fl,
        sources={},
        qc_failed=pd.DataFrame(False, index=idx, columns=vals.columns),
    )


# --- independent formulas -------------------------------------------------------------
def pws(t):  # Hyland-Wexler over water (ASHRAE 2017 eq. 6), t in C
    T = t + 273.15
    if t < 0:  # over ice (ASHRAE 2017 eq. 5)
        return math.exp(
            -5.6745359e3 / T
            + 6.3925247
            - 9.677843e-3 * T
            + 6.2215701e-7 * T**2
            + 2.0747825e-9 * T**3
            - 9.484024e-13 * T**4
            + 4.1635019 * math.log(T)
        )
    return math.exp(
        -5.8002206e3 / T
        + 1.3914993
        - 4.8640239e-2 * T
        + 4.1764768e-5 * T**2
        - 1.4452093e-8 * T**3
        + 6.5459673 * math.log(T)
    )


def w_dp(dp):
    p = pws(dp)
    return 0.621945 * p / (P - p)


def wb_of(t, dp):
    w = w_dp(dp)

    def f(twb):
        ws_ = 0.621945 * pws(twb) / (P - pws(twb))
        wcalc = ((2501 - 2.326 * twb) * ws_ - 1.006 * (t - twb)) / (2501 + 1.86 * t - 4.186 * twb)
        return wcalc - w

    lo, hi = -60.0, t
    for _ in range(100):
        mid = (lo + hi) / 2
        if f(mid) > 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def h_of(t, dp):
    return 1006.0 * t + w_dp(dp) * (2501000.0 + 1860.0 * t)


def quant(xs, q):  # linear interpolation, hand-rolled
    s = sorted(xs)
    pos = q * (len(s) - 1)
    i = int(math.floor(pos))
    j = min(i + 1, len(s) - 1)
    return s[i] + (s[j] - s[i]) * (pos - i)


def row(stats, **kw):
    r = stats.select(**kw)
    assert len(r) == 1
    return r[0]


# --- cases -----------------------------------------------------------------------------
def test_cooling_and_heating_percentiles_hand_interpolated():
    rng = np.random.default_rng(7)
    db = rng.uniform(-10, 35, 700)  # 700 hours of Jan 2020
    st = compute_design_stats(build(db, db - 6), 0.0)
    for p in (0.4, 1.0, 2.0):
        assert math.isclose(
            row(st, month=1, type="cooling", metric="DB", percentile=p).value,
            quant(db, 1 - p / 100),
            abs_tol=1e-9,
        )
    for p in (99.6, 99.0):
        assert math.isclose(
            row(st, month=1, type="heating", metric="DB", percentile=p).value,
            quant(db, (100 - p) / 100),
            abs_tol=1e-9,
        )
    # hand value for the 1..1000 example: 0.4% cooling = 996.004
    assert math.isclose(quant(range(1, 1001), 0.996), 996.004, abs_tol=1e-9)


def test_mcwb_mcdb_and_widening_independent():
    db = [30.0] * 12 + [20.0] * 12
    dp = [15.0] * 6 + [17.0] * 6 + [10.0] * 12
    st = compute_design_stats(build(db, dp), 0.0)
    r = row(st, month=1, type="cooling", metric="DB", percentile=0.4)
    assert r.value == 30.0 and r.n_coincident_hours == 12 and r.band == 0.5
    assert r.coincident_db_c == 30.0 and math.isclose(r.coincident_dp_c, 16.0)
    want = (wb_of(30, 15) + wb_of(30, 17)) / 2
    assert abs(r.coincident_wb_c - want) < 0.02, (r.coincident_wb_c, want)
    assert abs(r.coincident_h_j_kg - (h_of(30, 15) + h_of(30, 17)) / 2) < 15


def test_band_widening_hand_count():
    db = np.arange(1, 101, dtype=float)
    st = compute_design_stats(build(db, db - 5), 0.0)
    r = row(st, month=1, type="cooling", metric="DB", percentile=2.0)
    v_ = quant(db, 0.98)  # 98.02
    # hand: bands 0.5,1,2,4,8 -> count integers within band
    expected_band, n = None, 0
    b = 0.5
    for k in range(5):
        n = int(sum(abs(x - v_) <= b for x in db))
        if n >= 10 or k == 4:
            expected_band = b
            break
        b *= 2
    assert (r.band, r.n_coincident_hours, r.band_widenings) == (expected_band, n, 4)
    assert r.band_widened
    csv_lines = st.to_csv().splitlines()
    col = csv_lines[0].split(",").index("band")
    assert any(float(ln.split(",")[col]) == 8.0 for ln in csv_lines[1:])


def test_pcwd_independent():
    wd = [88, 92, 90, 270, 271, 91, 358]  # sector 90 has 4 (88,92,90,91)
    db = [25.0] * 7
    st = compute_design_stats(build(db, 10.0, wd=wd), 0.0)
    assert row(st, month=1, type="cooling", metric="DB", percentile=0.4).wind_dir_deg == 90.0
    st = compute_design_stats(build([25.0] * 3, 10.0, wd=[358, 2, 0.0], ws=[3, 3, 0.4]), 0.0)
    assert row(st, month=1, type="cooling", metric="DB", percentile=0.4).wind_dir_deg == 360.0
    st = compute_design_stats(build([25.0] * 3, 10.0, wd=[94.9, 94.9, 95.0]), 0.0)
    assert row(st, month=1, type="cooling", metric="DB", percentile=0.4).wind_dir_deg == 90.0
    st = compute_design_stats(build([25.0] * 3, 10.0, wd=[95.0, 95.0, 94.9]), 0.0)
    assert row(st, month=1, type="cooling", metric="DB", percentile=0.4).wind_dir_deg == 100.0
    st = compute_design_stats(build([25.0] * 3, 10.0, ws=0.5), 0.0)
    r = row(st, month=1, type="cooling", metric="DB", percentile=0.4)
    assert math.isnan(r.wind_dir_deg)
    assert st.to_csv().splitlines()[1].split(",")[10] == ""


def test_daily_range_hand_value():
    d1 = np.linspace(10, 20, 24)  # range 10
    d3 = np.linspace(0, 30, 24)  # range 30
    d4 = np.linspace(10, 40, 24)  # 19 valid hours -> excluded
    flags = np.zeros(96, np.uint8)
    flags[72:77] = 1  # 5 bad -> 19 valid
    db = np.concatenate([d1, np.linspace(12, 18, 24), d3, d4])
    cfg = compute_design_stats(build(db, db - 5, flags=flags), 0.0, cooling_percentiles=(12,))
    r = row(cfg, month=1, type="cooling", metric="DB", percentile=12.0)
    # hand: threshold q=0.88 of valid hours; independently compute qualifying days
    valid = [x for i, x in enumerate(db) if flags[i] == 0]
    thr = quant(valid, 0.88)
    days = [db[0:24], db[24:48], db[48:72], db[72:96]]
    dflags = [flags[0:24], flags[24:48], flags[48:72], flags[72:96]]
    rngs = []
    for d, f in zip(days, dflags, strict=True):
        ok = [x for x, ff in zip(d, f, strict=True) if ff == 0]
        if len(ok) >= 20 and any(x >= thr for x in ok):
            rngs.append(max(ok) - min(ok))
    assert rngs and math.isclose(r.daily_range_k, sum(rngs) / len(rngs), abs_tol=1e-9)


def test_negative_enthalpy_and_csv_sign():
    db = np.linspace(-40, -20, 400)
    dpv = db - 4
    st = compute_design_stats(build(db, dpv), 0.0, heating_percentiles=(99.6,))
    hs = [h_of(a, b) for a, b in zip(db, dpv, strict=True)]
    r = row(st, month=1, type="heating", metric="Enthalpy", percentile=99.6)
    want = quant(hs, 0.004)
    assert r.value < 0 and abs(r.value - want) < 5, (r.value, want)
    assert r.coincident_h_j_kg < 0
    line = [ln for ln in st.to_csv().splitlines() if ",heating,Enthalpy," in ln][0]
    assert line.split(",")[4].startswith("-")


def test_exclusions_flags_header_and_configurable():
    a = build([20.0] * 24, 10.0, start="2019-01-01 01:00")
    b = build([40.0] * 24, 10.0, start="2020-01-01 01:00")
    vals = pd.concat([a.values, b.values])
    fl = pd.concat([a.flags, b.flags])
    d = HourlyData(
        values=vals,
        flags=fl,
        sources={},
        qc_failed=pd.DataFrame(False, index=vals.index, columns=vals.columns),
    )
    st = compute_design_stats(d, 0.0, excluded_months=[(2020, 1)])
    r = row(st, month=1, type="cooling", metric="DB", percentile=0.4)
    assert r.value == 20.0 and r.years == (2019,) and r.n_hours == 24
    assert "2020-01" in st.to_csv().splitlines()[1].split(",")[-1]
    bad = build([20.0] * 24, 10.0, flags=[1] * 24)
    assert len(compute_design_stats(bad, 0.0)) == 0
    assert len(compute_design_stats(bad, 0.0, eligibility={0, 1})) == 10
    st = compute_design_stats(a, 0.0, cooling_percentiles=(5,), heating_percentiles=(95, 90))
    got = sorted((r.type, r.percentile) for r in st if r.metric == "DB")
    assert got == [("cooling", 5.0), ("heating", 90.0), ("heating", 95.0)]
    assert st.to_csv().splitlines()[0] == HEADER
