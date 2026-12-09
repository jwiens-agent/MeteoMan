"""Tester-written checks for T14 regularisation, using an independent brute-force oracle."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from meteoman.core.model import Flag
from meteoman.preprocess.regularise import regularise
from meteoman.timegrid import lst_grid

HALF = pd.Timedelta(minutes=30)


def _reports(rows: list[tuple]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["obs_time_utc", "report_type", "dry_bulb_c", "dew_point_c"])
    df["obs_time_utc"] = pd.to_datetime(df["obs_time_utc"], utc=True)
    return df


def _grid(*stamps: str) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(pd.to_datetime(list(stamps), utc=True))


def test_window_boundaries_exact() -> None:
    g = _grid("2024-01-01 10:00", "2024-01-01 11:00")
    df = _reports(
        [
            ("2024-01-01 09:30", "FM15", 1.0, 0.0),  # exactly t-30 of 10:00 -> 10:00
            ("2024-01-01 10:30", "FM15", 2.0, 0.5),  # exactly t+30 of 10:00 -> 11:00
        ]
    )
    r = regularise(df, g)
    assert r.data.values["dry_bulb_c"].tolist() == [1.0, 2.0]
    assert (r.data.flags["dry_bulb_c"] == Flag.OBSERVED).all()
    assert r.multi_report_hours == 0


def test_boundary_just_inside_and_outside() -> None:
    g = _grid("2024-01-01 10:00")
    df = _reports(
        [
            ("2024-01-01 09:29:59", "FM15", 1.0, 1.0),  # before window
            ("2024-01-01 10:29:59", "FM15", 2.0, 2.0),  # inside
            ("2024-01-01 10:30:00", "FM15", 3.0, 3.0),  # outside
        ]
    )
    r = regularise(df, g)
    assert r.data.values["dry_bulb_c"].tolist() == [2.0]
    assert r.multi_report_hours == 0


def test_per_variable_pick_null_in_closest() -> None:
    g = _grid("2024-01-01 12:00")
    df = _reports(
        [
            ("2024-01-01 11:58", "FM15", 10.0, math.nan),  # closest, no dew point
            ("2024-01-01 12:10", "FM16", 20.0, 5.0),
            ("2024-01-01 11:40", "FM15", 30.0, 7.0),
        ]
    )
    r = regularise(df, g)
    assert r.data.values.loc[g[0], "dry_bulb_c"] == 10.0
    assert r.data.values.loc[g[0], "dew_point_c"] == 5.0  # 12:10 (10 min) beats 11:40 (20 min)
    assert r.multi_report_hours == 1


def test_all_null_variable_is_missing() -> None:
    g = _grid("2024-01-01 12:00")
    df = _reports([("2024-01-01 12:00", "FM15", 10.0, math.nan)])
    r = regularise(df, g)
    assert r.data.flags.loc[g[0], "dew_point_c"] == Flag.MISSING
    assert np.isnan(r.data.values.loc[g[0], "dew_point_c"])


def test_plus_5_5_grid_against_oracle() -> None:
    grid = lst_grid("2024-03-01", "2024-03-01", 5.5)
    assert grid[0].minute == 30
    rng = np.random.default_rng(14)
    n = 120
    base = pd.Timestamp("2024-02-29 19:00", tz="UTC")
    mins = np.sort(rng.integers(0, 26 * 60, n))
    times = [base + pd.Timedelta(minutes=int(m)) for m in mins]
    types = rng.choice(["FM15", "FM16", "FM12", "SAO"], n)
    t = rng.normal(10, 5, n).round(1)
    d = np.where(rng.random(n) < 0.3, np.nan, rng.normal(5, 3, n).round(1))
    df = pd.DataFrame(
        {"obs_time_utc": times, "report_type": types, "dry_bulb_c": t, "dew_point_c": d}
    )
    df["obs_time_utc"] = pd.to_datetime(df["obs_time_utc"], utc=True)
    df = df.drop_duplicates().reset_index(drop=True)
    r = regularise(df, grid)

    rank = {"FM15": 0, "FM16": 1, "FM12": 2}
    multi = 0
    for i, g in enumerate(grid):
        cand = [
            (abs(row.obs_time_utc - g), rank.get(row.report_type, 3), j, row)
            for j, row in enumerate(df.itertuples())
            if g - HALF <= row.obs_time_utc < g + HALF
        ]
        multi += len(cand) > 1
        for col in ("dry_bulb_c", "dew_point_c"):
            ok = sorted(c[:3] for c in cand if not math.isnan(getattr(c[3], col)))
            if ok:
                exp = getattr(df.iloc[ok[0][2]], col)
                assert r.data.values.iloc[i][col] == exp, (g, col)
                assert r.data.flags.iloc[i][col] == Flag.OBSERVED
            else:
                assert math.isnan(r.data.values.iloc[i][col])
                assert r.data.flags.iloc[i][col] == Flag.MISSING
    assert r.multi_report_hours == multi


def test_duplicate_and_multi_counts() -> None:
    g = _grid("2024-01-01 10:00", "2024-01-01 11:00", "2024-01-01 12:00")
    df = _reports(
        [
            ("2024-01-01 10:00", "FM15", 1.0, 0.0),
            ("2024-01-01 10:00", "FM15", 1.0, 0.0),  # dup
            ("2024-01-01 10:00", "FM15", 1.0, 0.0),  # dup
            ("2024-01-01 10:20", "FM16", 2.0, 0.0),  # second distinct report in hour 10
            ("2024-01-01 11:00", "FM15", 3.0, math.nan),
            ("2024-01-01 11:00", "FM15", 3.0, math.nan),  # dup (NaN == NaN)
            ("2024-01-01 12:00", "FM15", 4.0, 1.0),
            ("2024-01-01 12:15", "FM15", 4.0, 1.0),  # distinct time, not a duplicate
            ("2024-01-01 12:40", "FM15", 9.0, 1.0),  # belongs to 13:00, off-grid
        ]
    )
    original = df.copy()
    r = regularise(df, g)
    assert r.duplicates_dropped == 3
    assert r.multi_report_hours == 2  # 10:00 and 12:00; 11:00 has one distinct report
    pd.testing.assert_frame_equal(df, original)


def test_precip_closest_hourly_total_and_6h_ignored() -> None:
    g = _grid("2024-01-01 12:00", "2024-01-01 13:00")
    df = pd.DataFrame(
        {
            "obs_time_utc": pd.to_datetime(
                ["2024-01-01 11:55", "2024-01-01 12:20", "2024-01-01 12:10", "2024-01-01 12:55"],
                utc=True,
            ),
            "report_type": ["FM15", "FM16", "FM12", "FM15"],
            "precip_mm": [0.4, 0.6, 9.0, 6.0],
            "precip_period_h": [1, 1, 6, 6],
        }
    )
    r = regularise(df, g)
    assert math.isclose(r.data.values.loc[g[0], "precip_mm"], 0.4)  # closest FM15 (11:55), no sum
    assert r.data.flags.loc[g[0], "precip_mm"] == Flag.OBSERVED
    assert np.isnan(r.data.values.loc[g[1], "precip_mm"])
    assert r.data.flags.loc[g[1], "precip_mm"] == Flag.MISSING
