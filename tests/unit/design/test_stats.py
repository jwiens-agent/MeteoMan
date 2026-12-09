"""T23: design-day statistics (known-answer tests, PLAN §3.7)."""

import csv
import io

import numpy as np
import pandas as pd
import pytest

from meteoman import psychro
from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData
from meteoman.design.stats import (
    CSV_COLUMNS,
    OBSERVED_ONLY,
    DesignStats,
    _daily_range,
    compute_design_stats,
    flags_eligibility,
    pcwd,
)

SPEC_HEADER = (
    "month,type,metric,percentile,value,coincident_db_c,coincident_wb_c,coincident_dp_c,"
    "coincident_h_j_kg,wind_speed_ms,wind_dir_deg,daily_range_k,band,n_coincident_hours,"
    "n_hours,n_years,years,excluded_months"
)


def make(
    db,
    *,
    start="2020-01-01 01:00",
    tz_h=0.0,
    dp=None,
    dp_offset=-5.0,
    ws=3.0,
    wd=90.0,
    p=101325.0,
    flags=None,
) -> HourlyData:
    """Hourly data, interval ends ``start`` + k h (``start`` is UTC), all core columns."""
    db = np.asarray(db, dtype=float)
    n = len(db)
    idx = pd.date_range(start, periods=n, freq="h", tz="UTC")
    cols = {
        v.DRY_BULB: db,
        v.DEW_POINT: db + dp_offset if dp is None else np.broadcast_to(dp, n),
        v.WIND_SPEED: np.broadcast_to(ws, n).astype(float),
        v.WIND_DIR: np.broadcast_to(wd, n).astype(float),
        v.PRESSURE: np.broadcast_to(p, n).astype(float),
    }
    values = pd.DataFrame(cols, index=idx)
    fl = np.zeros(values.shape, dtype=np.uint8)
    flags_df = pd.DataFrame(fl, index=idx, columns=values.columns)
    if flags is not None:
        flags_df[:] = np.asarray(flags, dtype=np.uint8)[:, None]
    return HourlyData(
        values=values,
        flags=flags_df,
        sources={},
        qc_failed=pd.DataFrame(False, index=idx, columns=values.columns),
    )


def only(stats: DesignStats, **where):
    rows = stats.select(**where)
    assert len(rows) == 1, where
    return rows[0]


# --- percentiles -----------------------------------------------------------------------


def uniform_january():
    """Values 1..1000 on the first 1000 January hours of 2019 and 2020 (744 + 256)."""
    jan19 = pd.date_range("2019-01-01 01:00", periods=744, freq="h", tz="UTC")
    jan20 = pd.date_range("2020-01-01 01:00", periods=256, freq="h", tz="UTC")
    idx = jan19.append(jan20)
    vals = np.arange(1, 1001, dtype=float)
    data = make(vals)  # builds the frame; re-index below
    data.values.index = idx
    data.flags.index = idx
    data.qc_failed.index = idx
    return data, vals


def test_uniform_percentiles_match_numpy_quantile():
    data, vals = uniform_january()
    stats = compute_design_stats(data, 0.0)
    for p in (0.4, 1.0, 2.0):
        r = only(stats, month=1, type="cooling", metric="DB", percentile=p)
        assert r.value == pytest.approx(np.quantile(vals, 1 - p / 100, method="linear"))
    for p in (99.6, 99.0):
        r = only(stats, month=1, type="heating", metric="DB", percentile=p)
        assert r.value == pytest.approx(np.quantile(vals, (100 - p) / 100, method="linear"))
    # Hand values: 1 + 999 q
    assert only(stats, type="cooling", metric="DB", percentile=0.4).value == pytest.approx(996.004)
    assert only(stats, type="cooling", metric="DB", percentile=1.0).value == pytest.approx(990.01)
    assert only(stats, type="cooling", metric="DB", percentile=2.0).value == pytest.approx(980.02)
    assert only(stats, type="heating", metric="DB", percentile=99.6).value == pytest.approx(4.996)
    assert only(stats, type="heating", metric="DB", percentile=99.0).value == pytest.approx(10.99)
    r = only(stats, type="cooling", metric="DB", percentile=0.4)
    assert (r.n_hours, r.n_years, r.years) == (1000, 2, (2019, 2020))
    assert only(stats, month=1, type="heating", metric="DB", percentile=99.0).n_hours == 1000
    assert {row.month for row in stats} == {1}


def test_percentile_sets_are_configurable():
    data, _ = uniform_january()
    stats = compute_design_stats(
        data, 0.0, cooling_percentiles=(5.0,), heating_percentiles=(95.0, 90.0), months=[1]
    )
    keys = [(r.type, r.metric, r.percentile) for r in stats]
    assert keys == [
        ("cooling", "DB", 5.0),
        ("cooling", "Enthalpy", 5.0),
        ("heating", "DB", 95.0),
        ("heating", "DB", 90.0),
        ("heating", "Enthalpy", 95.0),
        ("heating", "Enthalpy", 90.0),
    ]
    stats = compute_design_stats(data, 0.0, cooling_percentiles=(), heating_percentiles=())
    assert len(stats) == 0


# --- coincident means --------------------------------------------------------------------


def test_coincident_means_exact_known_answer():
    # db = 0.1 .. 100.0 in steps of 0.1, dp = db - 5, speed cycles 1..4.
    db = np.round(np.arange(1, 1001) * 0.1, 1)
    ws = np.tile([1.0, 2.0, 3.0, 4.0], 250)
    data = make(db, ws=ws)
    # January has 744 hours: use a 2-month-free slice by placing 1000 hours; keep Jan only.
    stats = compute_design_stats(data, 0.0, months=[1])
    r = only(stats, type="cooling", metric="DB", percentile=0.4)
    jan = db[:744]
    t_p = np.quantile(jan, 0.996, method="linear")
    assert r.value == pytest.approx(t_p)
    # The top of the data is sparse (0.1 K steps): the +-0.5 K band holds 5 hours, so it
    # widens once to 1.0 K (13 hours).
    assert (np.abs(jan - t_p) <= 0.5).sum() < 10
    sel = np.abs(jan - t_p) <= 1.0
    assert r.band == 1.0 and r.band_widened is True
    assert r.n_coincident_hours == sel.sum()
    assert r.coincident_db_c == pytest.approx(jan[sel].mean())
    assert r.coincident_dp_c == pytest.approx(jan[sel].mean() - 5.0)
    assert r.wind_speed_ms == pytest.approx(ws[:744][sel].mean())
    wb = psychro.wet_bulb_from_dew_point(jan[sel], jan[sel] - 5.0, 101325.0)
    assert r.coincident_wb_c == pytest.approx(wb.mean())
    w = psychro.w_from_dew_point(jan[sel] - 5.0, 101325.0)
    assert r.coincident_h_j_kg == pytest.approx(psychro.enthalpy(jan[sel], w).mean())


def test_coincident_wet_bulb_hand_value():
    # 12 hours at 30 °C / dew point 20 °C and 12 hours at 31 °C / dew point 20 °C... exact set.
    db = np.array([30.0] * 12 + [20.0] * 12)
    dp = np.array([15.0] * 6 + [17.0] * 6 + [10.0] * 12)
    data = make(db, dp=dp)
    r = only(compute_design_stats(data, 0.0), type="cooling", metric="DB", percentile=0.4)
    assert r.value == pytest.approx(30.0)
    assert r.n_coincident_hours == 12
    assert r.coincident_db_c == 30.0
    assert r.coincident_dp_c == 16.0
    wb15 = psychro.wet_bulb_from_dew_point(30.0, 15.0, 101325.0)
    wb17 = psychro.wet_bulb_from_dew_point(30.0, 17.0, 101325.0)
    assert r.coincident_wb_c == pytest.approx((wb15 + wb17) / 2)
    assert 19.0 < wb15 < wb17 < 22.0  # sanity: MCWB is a plausible wet bulb


def test_band_widening_triggers_and_is_reported():
    # 100 hours spaced exactly 1 K apart: ±0.5 K catches 1, then 3, 5, 9, 17 hours.
    db = np.arange(1.0, 101.0)
    data = make(db)
    stats = compute_design_stats(data, 0.0)
    r = only(stats, type="cooling", metric="DB", percentile=2.0)
    assert r.band_widened is True
    assert r.band_widenings == 4
    assert r.band == 8.0
    assert r.n_coincident_hours >= 10
    # same data, huge hour count near the value: no widening
    dense = make(np.round(np.linspace(0, 100, 2000), 4))
    dense.values.index = pd.date_range("2020-01-01 01:00", periods=2000, freq="h", tz="UTC")
    r2 = only(
        compute_design_stats(dense, 0.0, months=[1]),
        month=1,
        type="cooling",
        percentile=0.4,
        metric="DB",
    )
    assert r2.band == 0.5 and not r2.band_widened
    assert "band" in CSV_COLUMNS
    text = stats.to_csv()
    rows = list(csv.DictReader(io.StringIO(text)))
    wide = [
        x
        for x in rows
        if x["type"] == "cooling" and x["metric"] == "DB" and x["percentile"] == "2.0"
    ]
    assert wide[0]["band"] == "8.0"


def test_band_widening_stops_after_four_doublings():
    db = np.array([0.0, 100.0] * 6)  # percentile hours far from anything else? all in two clusters
    db = np.concatenate([np.full(3, 0.0), np.full(3, 50.0), np.full(3, 100.0)])
    r = only(compute_design_stats(make(db), 0.0), type="heating", metric="DB", percentile=99.0)
    assert r.band == 8.0 and r.band_widenings == 4
    assert r.n_coincident_hours == 3  # fewer than 10 even after 4 doublings; reported as is


def test_enthalpy_band_is_1000_j_kg():
    db = np.round(np.linspace(10, 30, 2000), 5)
    data = make(db, dp=5.0)
    r = only(
        compute_design_stats(data, 0.0, months=[1]),
        month=1,
        type="cooling",
        metric="Enthalpy",
        percentile=1.0,
    )
    assert r.band == 1000.0
    w = psychro.w_from_dew_point(np.full(744, 5.0), 101325.0)
    h = psychro.enthalpy(db[:744], w)
    assert r.value == pytest.approx(np.quantile(h, 0.99))
    sel = np.abs(h - r.value) <= 1000.0
    assert r.n_coincident_hours == sel.sum()
    assert r.coincident_h_j_kg == pytest.approx(h[sel].mean())
    assert r.coincident_db_c == pytest.approx(db[:744][sel].mean())


def test_negative_enthalpy_kept():
    db = np.linspace(-40.0, -20.0, 744)
    data = make(db, dp=db - 4.0)
    stats = compute_design_stats(data, 0.0)
    w = psychro.w_from_dew_point(db - 4.0, 101325.0)
    h = psychro.enthalpy(db, w)
    assert h.max() < 0
    r = only(stats, type="heating", metric="Enthalpy", percentile=99.6)
    assert r.value == pytest.approx(np.quantile(h, 0.004))
    assert r.value < 0 and r.coincident_h_j_kg < 0
    assert f"{r.value!r}" in stats.to_csv()


# --- PCWD ---------------------------------------------------------------------------------


def test_pcwd_modal_sector():
    d = np.array([88.0, 92.0, 90.0, 270.0, 271.0, 10.0])
    s = np.full(6, 2.0)
    assert pcwd(d, s) == 90.0  # 88, 92, 90 share the 85..95 sector; 270s are two


def test_pcwd_ignores_calm_and_wraps_north():
    d = np.array([358.0, 2.0, 0.0, 180.0, 180.0, 180.0])
    s = np.array([1.0, 1.0, 1.0, 0.5, 0.0, 0.3])  # the 180° hours are calm (<= 0.5)
    assert pcwd(d, s) == 360.0
    assert np.isnan(pcwd(np.array([90.0]), np.array([0.5])))


def test_pcwd_sector_edges_and_ties():
    # 94.9 -> sector 90, 95.0 -> sector 100; tie between 90 and 100 goes to the lower.
    assert pcwd(np.array([94.9, 95.0]), np.array([1.0, 1.0])) == 90.0
    assert pcwd(np.array([95.0, 95.0, 94.0]), np.array([1.0, 1.0, 1.0])) == 100.0


def test_pcwd_from_coincident_hours_only():
    db = np.array([30.0] * 12 + [20.0] * 12)
    wd = np.array([200.0] * 4 + [210.0] * 8 + [90.0] * 12)  # 90° is the global mode
    ws = np.full(24, 2.0)
    r = only(
        compute_design_stats(make(db, wd=wd, ws=ws), 0.0),
        type="cooling",
        metric="DB",
        percentile=0.4,
    )
    assert r.wind_dir_deg == 210.0


# --- daily range ---------------------------------------------------------------------------


def crafted_days():
    """Four January days. Day 1: 10..20 (range 10); day 2: 12..18 (6); day 3: 0..30 (30),
    day 4: 10..40 but only 18 valid hours."""
    d1 = np.linspace(10, 20, 24)
    d2 = np.linspace(12, 18, 24)
    d3 = np.linspace(0, 30, 24)
    d4 = np.linspace(10, 40, 24)
    db = np.concatenate([d1, d2, d3, d4])
    flags = np.zeros(96, dtype=int)
    flags[72:78] = Flag.INTERPOLATED  # 6 non-observed hours on day 4 (incl. its min/max? no)
    return db, flags


def test_daily_range_hand_value():
    db, flags = crafted_days()
    data = make(db, flags=flags)
    hours = pd.DataFrame(
        {
            "db": db,
            "h": 0.0,
            "day_key": pd.to_datetime(
                np.repeat(["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-04"], 24)
            ),
        }
    )
    hours = hours[flags == 0]
    # exceedance >= 19.5: day 1 (20) yes, day 2 (max 18) no, day 3 yes (30), day 4 has 18 valid h.
    assert _daily_range(hours, "DB", "cooling", 19.5) == pytest.approx((10 + 30) / 2)
    # heating <= 1: only day 3 (min 0)
    assert _daily_range(hours, "DB", "heating", 1.0) == pytest.approx(30.0)
    # nothing at or above 41
    assert np.isnan(_daily_range(hours, "DB", "cooling", 41.0))
    # end to end: hours on the 3 complete days only; p such that T_p is the day-3 max region
    stats = compute_design_stats(data, 0.0, cooling_percentiles=(12.0,))
    r = only(stats, type="cooling", metric="DB", percentile=12.0)
    assert r.n_hours == 90
    # Exceedance hours are the 11 hottest: 8 on day 4 (18 valid hours: not counted) plus
    # 30.0 and 28.7 on day 3. Only day 3 qualifies: range 30 - 0 = 30.
    assert r.daily_range_k == pytest.approx(30.0)


def test_daily_range_requires_20_valid_hours():
    db = np.concatenate([np.linspace(0, 10, 24), np.linspace(0, 40, 24)])
    flags = np.zeros(48, dtype=int)
    flags[24:29] = Flag.INTERPOLATED  # 19 valid hours on day 2
    data = make(db, flags=flags)
    r = only(compute_design_stats(data, 0.0), type="cooling", metric="DB", percentile=0.4)
    # T_p is on day 2 (hot hours) which has 19 valid hours: no qualifying day
    assert np.isnan(r.daily_range_k)
    flags[24:29] = 0
    flags[24:28] = Flag.INTERPOLATED  # 20 valid hours -> qualifies
    r = only(
        compute_design_stats(make(db, flags=flags), 0.0),
        type="cooling",
        metric="DB",
        percentile=0.4,
    )
    valid = db[24:][flags[24:] == 0]
    assert r.daily_range_k == pytest.approx(valid.max() - valid.min())


# --- eligibility ----------------------------------------------------------------------------


def test_non_observed_hours_not_used_by_default():
    db = np.arange(1.0, 101.0)
    flags = np.zeros(100, dtype=int)
    flags[90:] = Flag.FILLED_REANALYSIS  # the hottest ten
    r = only(
        compute_design_stats(make(db, flags=flags), 0.0),
        type="cooling",
        metric="DB",
        percentile=0.4,
    )
    assert r.n_hours == 90
    assert r.value == pytest.approx(np.quantile(db[:90], 0.996))


def test_eligibility_is_a_parameter():
    db = np.arange(1.0, 101.0)
    flags = np.zeros(100, dtype=int)
    flags[90:] = Flag.SOURCE_GRIDDED
    data = make(db, flags=flags)
    by_flags = compute_design_stats(data, 0.0, eligibility={Flag.OBSERVED, Flag.SOURCE_GRIDDED})
    r = only(by_flags, type="cooling", metric="DB", percentile=0.4)
    assert r.n_hours == 100 and r.value == pytest.approx(np.quantile(db, 0.996))
    by_rule = compute_design_stats(data, 0.0, eligibility=lambda d: d.flags != Flag.MISSING)
    assert only(by_rule, type="cooling", metric="DB", percentile=0.4).n_hours == 100
    default = compute_design_stats(data, 0.0, eligibility=OBSERVED_ONLY)
    assert only(default, type="cooling", metric="DB", percentile=0.4).n_hours == 90
    assert flags_eligibility([0])(data).all(axis=None) is np.False_


def test_a_non_observed_core_variable_removes_the_hour():
    db = np.arange(1.0, 101.0)
    data = make(db)
    data.flags.iloc[99, data.flags.columns.get_loc(v.PRESSURE)] = Flag.INTERPOLATED
    data.values.iloc[98, data.values.columns.get_loc(v.DEW_POINT)] = np.nan
    r = only(compute_design_stats(data, 0.0), type="cooling", metric="DB", percentile=0.4)
    assert r.n_hours == 98


def test_excluded_months_and_years():
    jan19 = np.full(744, 10.0)
    jan20 = np.full(744, 30.0)
    data = make(np.concatenate([jan19, jan20]), start="2019-01-01 01:00")
    # 2019-01 + gap-free hourly run: the second block lands in Feb 2019 / Mar... so build explicit
    idx = pd.date_range("2019-01-01 01:00", periods=744, freq="h", tz="UTC").append(
        pd.date_range("2020-01-01 01:00", periods=744, freq="h", tz="UTC")
    )
    for f in (data.values, data.flags, data.qc_failed):
        f.index = idx
    full = only(
        compute_design_stats(data, 0.0), month=1, type="cooling", metric="DB", percentile=0.4
    )
    assert full.n_hours == 1488 and full.years == (2019, 2020) and full.excluded_months == ()
    ex = compute_design_stats(data, 0.0, excluded_months=[(2020, 1)])
    r = only(ex, month=1, type="cooling", metric="DB", percentile=0.4)
    assert r.n_hours == 744 and r.value == 10.0 and r.years == (2019,) and r.n_years == 1
    assert r.excluded_months == ((2020, 1),)
    assert "2020-01" in ex.to_csv()
    only_2020 = compute_design_stats(data, 0.0, years=[2020])
    assert only(only_2020, month=1, type="cooling", metric="DB", percentile=0.4).value == 30.0
    # an excluded month for another calendar month is not reported on January rows
    other = compute_design_stats(data, 0.0, excluded_months=[(2019, 7)])
    assert only(other, month=1, type="cooling", metric="DB", percentile=0.4).excluded_months == ()


def test_lst_months_follow_the_site_offset():
    # Interval ending 2020-02-01 04:00 UTC at tz -6 h covers local 21:00-22:00 on Jan 31.
    # Interval ending 2020-02-01 06:00 UTC at tz -6 h is hour 24 of Jan 31 (local 00:00 Feb 1).
    # The one ending 07:00 UTC is hour 1 of Feb 1.
    idx = pd.DatetimeIndex(["2020-02-01 05:00", "2020-02-01 06:00", "2020-02-01 07:00"], tz="UTC")
    data = make([1.0, 2.0, 3.0])
    for f in (data.values, data.flags, data.qc_failed):
        f.index = idx
    stats = compute_design_stats(data, -6.0)
    assert only(stats, month=1, type="cooling", metric="DB", percentile=0.4).n_hours == 2
    assert only(stats, month=2, type="cooling", metric="DB", percentile=0.4).n_hours == 1
    frac = compute_design_stats(data, 5.75)  # India-like fractional offsets still bucket correctly
    assert sum(r.n_hours for r in frac.select(type="cooling", metric="DB", percentile=0.4)) == 3


def test_empty_month_has_no_rows_and_missing_columns_raise():
    stats = compute_design_stats(make(np.arange(24.0)), 0.0)
    assert {r.month for r in stats} == {1}
    data = make(np.arange(24.0))
    data = HourlyData(
        values=data.values.drop(columns=[v.PRESSURE]),
        flags=data.flags.drop(columns=[v.PRESSURE]),
        sources={},
        qc_failed=data.qc_failed.drop(columns=[v.PRESSURE]),
    )
    with pytest.raises(ValueError, match="station_pressure_pa"):
        compute_design_stats(data, 0.0)


# --- CSV -----------------------------------------------------------------------------------


def test_csv_columns_exactly_as_plan():
    assert ",".join(CSV_COLUMNS) == SPEC_HEADER
    stats = compute_design_stats(make(np.arange(1.0, 101.0)), 0.0)
    text = stats.to_csv()
    assert text.splitlines()[0] == SPEC_HEADER
    rows = list(csv.DictReader(io.StringIO(text)))
    assert len(rows) == len(stats) == 2 * (3 + 2)  # DB + Enthalpy x (3 cooling + 2 heating)
    assert list(rows[0]) == list(CSV_COLUMNS)
    assert rows[0]["month"] == "1" and rows[0]["type"] == "cooling" and rows[0]["metric"] == "DB"
    assert rows[0]["years"] == "2020" and rows[0]["excluded_months"] == ""
    assert float(rows[0]["value"]) == pytest.approx(np.quantile(np.arange(1.0, 101.0), 0.996))


def test_csv_round_trip_and_file(tmp_path):
    stats = compute_design_stats(make(np.arange(1.0, 101.0), wd=0.0, ws=0.0), 0.0)
    path = tmp_path / "stats.csv"
    text = stats.to_csv(path)
    assert path.read_text() == text
    rows = list(csv.DictReader(io.StringIO(text)))
    assert rows[0]["wind_dir_deg"] == ""  # all calm: no PCWD, NaN is empty
    assert DesignStats().to_csv().strip() == SPEC_HEADER


# --- wind direction eligibility (round 1) ---------------------------------------------


def _mixed_direction_data():
    """24 h; nine at 30 C with observed core values. Four have an observed direction of
    90 degrees, five an interpolated direction of 270 degrees."""
    db = np.r_[np.full(9, 30.0), np.full(15, 10.0)]
    wd = np.r_[np.full(4, 90.0), np.full(5, 270.0), np.full(15, 90.0)]
    data = make(db, wd=wd, ws=3.0)
    data.flags.loc[data.flags.index[4:9], v.WIND_DIR] = np.uint8(Flag.INTERPOLATED)
    return data


def test_pcwd_votes_only_on_wind_dir_eligibility_through_public_api():
    data = _mixed_direction_data()
    default = only(compute_design_stats(data, 0.0), type="cooling", metric="DB", percentile=0.4)
    wide = only(
        compute_design_stats(data, 0.0, eligibility={Flag.OBSERVED, Flag.INTERPOLATED}),
        type="cooling",
        metric="DB",
        percentile=0.4,
    )
    assert default.value == pytest.approx(30.0)
    assert default.wind_dir_deg == 90.0
    assert wide.wind_dir_deg == 270.0
    assert default.n_coincident_hours == wide.n_coincident_hours == 9
    assert default.n_hours == wide.n_hours == 24
    assert default.wind_speed_ms == wide.wind_speed_ms == pytest.approx(3.0)


def test_mask_without_wind_dir_column_gives_no_votes_but_keeps_other_stats():
    data = _mixed_direction_data()
    default = only(compute_design_stats(data, 0.0), type="cooling", metric="DB", percentile=0.4)

    def core_only(d):
        return OBSERVED_ONLY(d)[[v.DRY_BULB, v.DEW_POINT, v.WIND_SPEED, v.PRESSURE]]

    r = only(
        compute_design_stats(data, 0.0, eligibility=core_only),
        type="cooling",
        metric="DB",
        percentile=0.4,
    )
    assert np.isnan(r.wind_dir_deg)
    for f in (
        "value",
        "coincident_db_c",
        "coincident_wb_c",
        "coincident_dp_c",
        "coincident_h_j_kg",
        "wind_speed_ms",
        "daily_range_k",
        "band",
        "n_coincident_hours",
        "n_hours",
    ):
        a, b = getattr(r, f), getattr(default, f)
        assert a == pytest.approx(b) or (np.isnan(a) and np.isnan(b)), f
