"""T14 regularisation: hand-built cases for PLAN section 3.2."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.core.model import Flag
from meteoman.preprocess.regularise import _drop_duplicates, regularise
from meteoman.timegrid import lst_grid

T, D = v.DRY_BULB, v.DEW_POINT
NAN = np.nan


def reports(rows, extra=()):
    """rows: (UTC 'YYYY-MM-DD HH:MM[:SS]', type, dry_bulb[, dew_point[, precip, period]])."""
    cols = ["obs_time_utc", "report_type", T, D, v.PRECIP, "precip_period_h"]
    full = [(*r, *([NAN] * (6 - len(r)))) for r in rows]
    df = pd.DataFrame(full, columns=cols)
    df["obs_time_utc"] = pd.to_datetime(df["obs_time_utc"], utc=True)
    return df.drop(columns=list(extra))


def grid_utc(first, n):
    return pd.date_range(first, periods=n, freq="h", tz="UTC")


G = grid_utc("2023-06-21 10:00", 4)  # 10,11,12,13 UTC (tz offset 0)


def at(res, ts, col=T):
    return res.data.values.loc[pd.Timestamp(ts, tz="UTC"), col]


def flag(res, ts, col=T):
    return res.data.flags.loc[pd.Timestamp(ts, tz="UTC"), col]


def test_metar_at_51_lands_on_next_hour():
    res = regularise(reports([("2023-06-21 09:51", "FM15", 20.0)]), G)
    assert at(res, "2023-06-21 10:00") == 20.0
    assert flag(res, "2023-06-21 10:00") == Flag.OBSERVED
    assert res.data.values[T].notna().sum() == 1
    assert (res.data.flags.drop(columns=[]).loc[G[1:], T] == Flag.MISSING).all()


def test_metar_at_51_also_on_next_hour_when_previous_hour_is_in_grid():
    res = regularise(reports([("2023-06-21 10:51", "FM15", 21.0)]), G)
    assert at(res, "2023-06-21 11:00") == 21.0
    assert np.isnan(at(res, "2023-06-21 10:00"))


def test_speci_wins_only_when_closer():
    closer = regularise(
        reports([("2023-06-21 11:51", "FM15", 10.0), ("2023-06-21 12:05", "FM16", 11.0)]), G
    )
    assert at(closer, "2023-06-21 12:00") == 11.0
    farther = regularise(
        reports([("2023-06-21 11:51", "FM15", 10.0), ("2023-06-21 12:20", "FM16", 11.0)]), G
    )
    assert at(farther, "2023-06-21 12:00") == 10.0
    assert closer.multi_report_hours == 1 and farther.multi_report_hours == 1


def test_tie_goes_to_fm15_whatever_the_input_order():
    for rows in (
        [("2023-06-21 11:50", "FM16", 1.0), ("2023-06-21 12:10", "FM15", 2.0)],
        [("2023-06-21 12:10", "FM15", 2.0), ("2023-06-21 11:50", "FM16", 1.0)],
    ):
        assert at(regularise(reports(rows), G), "2023-06-21 12:00") == 2.0


def test_tie_priority_fm15_fm16_fm12_other():
    rows = [
        ("2023-06-21 11:50", "SAO", 4.0),
        ("2023-06-21 12:10", "FM12", 3.0),
        ("2023-06-21 11:50", "FM16", 2.0),
        ("2023-06-21 12:10", "fm15 ", 1.0),
    ]
    # drop the winner each time: FM15 (1.0), then FM16 (2.0), then FM12 (3.0), then other (4.0)
    for sub, want in ((rows, 1.0), (rows[:3], 2.0), (rows[:2], 3.0), (rows[:1], 4.0)):
        assert at(regularise(reports(sub), G), "2023-06-21 12:00") == want


def test_equal_distance_equal_type_first_in_input_wins():
    rows = [("2023-06-21 12:10", "FM15", 5.0), ("2023-06-21 11:50", "FM15", 6.0)]
    assert at(regularise(reports(rows), G), "2023-06-21 12:00") == 5.0


def test_synoptic_three_hourly_station_leaves_gaps():
    g = grid_utc("2023-06-21 01:00", 12)
    rows = [(f"2023-06-21 {h:02d}:00", "FM12", float(h)) for h in (3, 6, 9, 12)]
    res = regularise(reports(rows), g)
    got = res.data.values[T]
    assert got.notna().sum() == 4
    assert list(got[got.notna()]) == [3.0, 6.0, 9.0, 12.0]
    assert (res.data.flags.loc[got.isna(), T] == Flag.MISSING).all()
    assert (res.data.flags.loc[got.notna(), T] == Flag.OBSERVED).all()
    assert res.multi_report_hours == 0


def test_precip_takes_closest_hourly_total_and_ignores_multi_hour():
    rows = [
        ("2023-06-21 11:35", "FM15", NAN, NAN, 1.0, 1),
        ("2023-06-21 12:20", "FM16", NAN, NAN, 0.5, 1),
        ("2023-06-21 11:55", "FM12", NAN, NAN, 20.0, 6),
        ("2023-06-21 12:05", "FM12", NAN, NAN, 9.0, 3),
        ("2023-06-21 12:40", "FM15", NAN, NAN, 7.0, 1),  # belongs to 13:00
        ("2023-06-21 10:05", "FM12", NAN, NAN, 30.0, 6),  # only a 6 h total: stays missing
    ]
    res = regularise(reports(rows), G)
    assert at(res, "2023-06-21 12:00", v.PRECIP) == pytest.approx(1.0)  # FM15 11:35, no sum
    assert at(res, "2023-06-21 13:00", v.PRECIP) == 7.0
    assert np.isnan(at(res, "2023-06-21 10:00", v.PRECIP))
    assert flag(res, "2023-06-21 10:00", v.PRECIP) == Flag.MISSING
    assert flag(res, "2023-06-21 12:00", v.PRECIP) == Flag.OBSERVED


def test_precip_rolling_totals_are_not_summed():
    rows = [
        ("2023-06-21 11:40", "FM15", NAN, NAN, 1.0, 1),
        ("2023-06-21 12:00", "FM15", NAN, NAN, 1.1, 1),
        ("2023-06-21 12:20", "FM15", NAN, NAN, 0.9, 1),
    ]
    res = regularise(reports(rows), G)
    assert at(res, "2023-06-21 12:00", v.PRECIP) == pytest.approx(1.1)  # the 12:00 report
    assert flag(res, "2023-06-21 12:00", v.PRECIP) == Flag.OBSERVED


def test_precip_fm15_preferred_over_closer_speci():
    rows = [
        ("2023-06-21 11:52", "FM15", NAN, NAN, 1.2, 1),
        ("2023-06-21 12:03", "FM16", NAN, NAN, 0.3, 1),
    ]
    assert at(regularise(reports(rows), G), "2023-06-21 12:00", v.PRECIP) == 1.2


def test_precip_speci_only_takes_closest():
    rows = [
        ("2023-06-21 11:40", "FM16", NAN, NAN, 0.5, 1),
        ("2023-06-21 12:05", "FM16", NAN, NAN, 0.7, 1),
        ("2023-06-21 12:25", "FM16", NAN, NAN, 0.9, 1),
    ]
    assert at(regularise(reports(rows), G), "2023-06-21 12:00", v.PRECIP) == 0.7


def test_precip_multi_hour_total_does_not_beat_hourly_speci():
    rows = [
        ("2023-06-21 12:01", "FM15", NAN, NAN, 9.0, 3),
        ("2023-06-21 12:20", "FM16", NAN, NAN, 0.4, 1),
    ]
    assert at(regularise(reports(rows), G), "2023-06-21 12:00", v.PRECIP) == 0.4


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_same_observation_as_fm15_and_fm16_is_one_duplicate(order):
    rows = [
        ("2023-06-21 12:00", "FM15", 20.0, 10.0, 1.0, 1),
        ("2023-06-21 12:00", "FM16", 20.0, 10.0, 1.0, 1),
    ]
    df = reports([rows[i] for i in order])
    res = regularise(df, G)
    assert res.duplicates_dropped == 1
    assert res.multi_report_hours == 0
    assert at(res, "2023-06-21 12:00", v.PRECIP) == 1.0
    # FM15 is the kept type, whichever row came first.
    kept = _drop_duplicates(df, [T, D, v.PRECIP])
    assert list(kept["report_type"]) == ["FM15"]


def test_duplicates_by_position_when_index_labels_repeat():
    dup = reports(
        [
            ("2023-06-21 12:00", "FM15", 20.0, 10.0),
            ("2023-06-21 12:00", "FM16", 20.0, 10.0),
        ]
    )
    other = reports(
        [
            ("2023-06-21 13:00", "FM15", 21.0, 11.0),
            ("2023-06-21 13:10", "FM15", 22.0, 12.0),
        ]
    )
    plain = regularise(pd.concat([dup, other], ignore_index=True), G)
    dupe = regularise(pd.concat([dup, other]), G)  # index labels 0, 1, 0, 1
    assert dupe.duplicates_dropped == 1
    assert dupe.multi_report_hours == 1
    assert plain.duplicates_dropped == 1
    assert plain.multi_report_hours == 1
    pd.testing.assert_frame_equal(dupe.data.values, plain.data.values)


def test_duplicate_across_three_types_counts_each_dropped_row():
    rows = [
        ("2023-06-21 12:00", "FM12", 20.0, NAN, NAN, NAN),
        ("2023-06-21 12:00", "FM16", 20.0, NAN, NAN, NAN),
        ("2023-06-21 12:00", "FM15", 20.0, NAN, NAN, NAN),
    ]
    res = regularise(reports(rows), G)
    assert res.duplicates_dropped == 2
    assert res.multi_report_hours == 0


def test_empty_untyped_frame_gives_all_missing():
    df = pd.DataFrame(columns=["obs_time_utc", "report_type", T, v.PRECIP])
    res = regularise(df, G)
    assert list(res.data.values.columns) == [T, v.PRECIP]
    assert (res.data.flags == Flag.MISSING).all().all()
    assert res.data.values.isna().all().all()
    assert (res.duplicates_dropped, res.multi_report_hours) == (0, 0)


def test_empty_frame_still_needs_required_columns():
    with pytest.raises(ValueError):
        regularise(pd.DataFrame(columns=[T]), G)


def test_non_empty_untyped_frame_still_raises():
    df = pd.DataFrame({"obs_time_utc": ["2023-06-21 12:00"], "report_type": ["FM15"], T: [1.0]})
    with pytest.raises(ValueError):
        regularise(df, G)


def test_precip_missing_without_period_column():
    df = reports([("2023-06-21 12:00", "FM15", 1.0, NAN, 2.0, 1)]).drop(columns="precip_period_h")
    res = regularise(df, G)
    assert np.isnan(at(res, "2023-06-21 12:00", v.PRECIP))
    assert at(res, "2023-06-21 12:00") == 1.0


def test_plus_5_5_offset_grid():
    grid = lst_grid("2023-06-21", "2023-06-21", 5.5)  # UTC instants at :30
    assert grid[0] == pd.Timestamp("2023-06-20 19:30", tz="UTC")
    rows = [
        ("2023-06-20 19:20", "FM15", 30.0),  # 10 min before the first instant
        ("2023-06-20 20:40", "FM15", 31.0),  # 10 min after 20:30
        ("2023-06-20 20:10", "FM16", 99.0),  # 20 min before 20:30, farther than 20:40
        ("2023-06-20 22:00", "FM15", 32.0),  # exactly t+30 for 21:30 -> belongs to 22:30
    ]
    res = regularise(reports(rows), grid)
    assert at(res, "2023-06-20 19:30") == 30.0
    assert at(res, "2023-06-20 20:30") == 31.0
    assert np.isnan(at(res, "2023-06-20 21:30"))
    assert at(res, "2023-06-20 22:30") == 32.0
    assert res.data.values.shape == (24, 3)


def test_window_is_half_open():
    rows = [
        ("2023-06-21 11:30", "FM15", 1.0),  # exactly t-30 of 12:00 -> in
        ("2023-06-21 12:30", "FM15", 2.0),  # exactly t+30 of 12:00 -> next instant
    ]
    res = regularise(reports(rows), G)
    assert at(res, "2023-06-21 12:00") == 1.0
    assert at(res, "2023-06-21 13:00") == 2.0


def test_per_variable_pick_skips_null_of_closest_report():
    rows = [
        ("2023-06-21 12:02", "FM16", 5.0, NAN),  # closest, but no dew point
        ("2023-06-21 11:50", "FM15", 6.0, 3.0),
    ]
    res = regularise(reports(rows), G)
    assert at(res, "2023-06-21 12:00", T) == 5.0
    assert at(res, "2023-06-21 12:00", D) == 3.0


def test_exact_duplicates_dropped_and_counted():
    rows = [
        ("2023-06-21 11:53", "FM15", 5.0, 1.0),
        ("2023-06-21 11:53", "FM15", 5.0, 1.0),
        ("2023-06-21 11:53", "fm15", 5.0, 1.0),
        ("2023-06-21 11:53", "FM15", 5.0, NAN),  # not a duplicate (different values)
        ("2023-06-21 11:53", "FM15", 5.0, NAN),  # duplicate (NaN equals NaN)
    ]
    res = regularise(reports(rows), G)
    assert res.duplicates_dropped == 3
    assert res.multi_report_hours == 1  # two distinct reports remain


def test_multi_report_hours_counts_instants_not_reports():
    rows = [
        ("2023-06-21 10:50", "FM15", 1.0),
        ("2023-06-21 11:10", "FM16", 2.0),  # 11:00 window: 10:50 and 11:10
        ("2023-06-21 12:00", "FM15", 3.0),  # alone
        ("2023-06-21 12:55", "FM15", 4.0),
        ("2023-06-21 13:05", "FM15", 5.0),
        ("2023-06-21 13:10", "FM16", 6.0),  # 13:00 window: three reports, counted once
    ]
    res = regularise(reports(rows), G)
    assert res.multi_report_hours == 2


def test_reports_outside_grid_are_ignored_and_not_counted():
    rows = [("2023-06-21 05:00", "FM15", 1.0), ("2023-06-21 23:00", "FM15", 1.0)]
    res = regularise(reports(rows), G)
    assert res.data.values[T].isna().all()
    assert res.multi_report_hours == 0
    assert res.data.sources == {}


def test_result_structure_and_sources():
    res = regularise(reports([("2023-06-21 12:00", "FM15", 1.0)]), G, source="fake")
    d = res.data
    assert list(d.values.columns) == [T, D, v.PRECIP]
    assert d.values.index.equals(G)
    assert d.flags.dtypes.eq(np.uint8).all()
    assert not d.qc_failed.to_numpy().any()
    assert d.sources == {T: "fake"}


def test_empty_reports_give_all_missing():
    df = reports([]).astype(
        {"obs_time_utc": "datetime64[ns, UTC]", T: float, D: float, v.PRECIP: float}
    )
    res = regularise(df, G)
    assert (res.data.flags.to_numpy() == Flag.MISSING).all()
    assert res.duplicates_dropped == 0 and res.multi_report_hours == 0


def test_input_is_not_modified():
    df = reports([("2023-06-21 11:53", "fm15", 5.0), ("2023-06-21 11:53", "fm15", 5.0)])
    before = df.copy()
    regularise(df, G)
    pd.testing.assert_frame_equal(df, before)


def test_input_validation():
    ok = reports([("2023-06-21 12:00", "FM15", 1.0)])
    naive = ok.assign(obs_time_utc=ok["obs_time_utc"].dt.tz_localize(None))
    with pytest.raises(ValueError, match="tz-aware UTC"):
        regularise(naive, G)
    with pytest.raises(ValueError, match="report_type"):
        regularise(ok.drop(columns="report_type"), G)
    with pytest.raises(ValueError, match="numeric"):
        regularise(ok.assign(extra="x"), G)
    with pytest.raises(ValueError, match="grid"):
        regularise(ok, G.tz_localize(None))
    with pytest.raises(ValueError, match="spacing"):
        regularise(ok, pd.date_range("2023-06-21", periods=3, freq="30min", tz="UTC"))
    bad = ok.copy()
    bad.loc[0, "obs_time_utc"] = pd.NaT
    with pytest.raises(ValueError, match="missing"):
        regularise(bad, G)
