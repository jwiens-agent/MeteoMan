"""Tester checks for T14 round 1: single hourly precip total, type-blind duplicates, empty input."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from meteoman.core.model import Flag
from meteoman.preprocess.regularise import regularise


def _g(*s: str) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(pd.to_datetime(list(s), utc=True))


def _p(rows: list[tuple]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["obs_time_utc", "report_type", "precip_mm", "precip_period_h"])
    df["obs_time_utc"] = pd.to_datetime(df["obs_time_utc"], utc=True)
    return df


G = _g("2024-01-01 12:00")


def _precip(rows: list[tuple]) -> tuple[float, int]:
    r = regularise(_p(rows), G)
    return r.data.values.loc[G[0], "precip_mm"], r.data.flags.loc[G[0], "precip_mm"]


def test_rolling_totals_probe_gives_one_not_three() -> None:
    val, flag = _precip(
        [
            ("2024-01-01 11:40", "FM15", 1.0, 1),
            ("2024-01-01 12:00", "FM15", 1.0, 1),
            ("2024-01-01 12:20", "FM15", 1.0, 1),
        ]
    )
    assert math.isclose(val, 1.0)
    assert flag == Flag.OBSERVED


def test_rolling_totals_taken_from_closest_report() -> None:
    val, _ = _precip(
        [
            ("2024-01-01 11:40", "FM15", 0.9, 1),
            ("2024-01-01 12:00", "FM15", 1.1, 1),
            ("2024-01-01 12:20", "FM15", 1.3, 1),
        ]
    )
    assert math.isclose(val, 1.1)


def test_fm15_beats_closer_speci() -> None:
    val, _ = _precip([("2024-01-01 11:52", "FM15", 1.2, 1), ("2024-01-01 12:03", "FM16", 0.3, 1)])
    assert math.isclose(val, 1.2)


def test_speci_only_takes_closest() -> None:
    val, _ = _precip(
        [
            ("2024-01-01 11:40", "FM16", 0.1, 1),
            ("2024-01-01 12:05", "FM16", 0.7, 1),
            ("2024-01-01 12:25", "FM16", 0.2, 1),
        ]
    )
    assert math.isclose(val, 0.7)


def test_two_hour_total_next_to_closer_hourly_speci_speci_wins() -> None:
    val, flag = _precip(
        [("2024-01-01 12:00", "FM15", 5.0, 2), ("2024-01-01 12:20", "FM16", 0.4, 1)]
    )
    assert math.isclose(val, 0.4)
    assert flag == Flag.OBSERVED


def test_only_multi_hour_totals_is_missing() -> None:
    val, flag = _precip([("2024-01-01 12:00", "FM15", 5.0, 3)])
    assert np.isnan(val)
    assert flag == Flag.MISSING


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_identical_fm15_fm16_one_dropped_no_multi(order: tuple[int, int]) -> None:
    rows = [("2024-01-01 12:00", "FM15", 1.0, 1), ("2024-01-01 12:00", "FM16", 1.0, 1)]
    df = _p([rows[i] for i in order])
    df["dry_bulb_c"] = 5.0
    r = regularise(df, G)
    assert r.duplicates_dropped == 1
    assert r.multi_report_hours == 0
    assert r.data.values.loc[G[0], "dry_bulb_c"] == 5.0


def test_differing_values_not_duplicates() -> None:
    df = _p([("2024-01-01 12:00", "FM15", 1.0, 1), ("2024-01-01 12:00", "FM16", 1.0, 1)])
    df["dry_bulb_c"] = [5.0, 6.0]
    r = regularise(df, G)
    assert r.duplicates_dropped == 0
    assert r.multi_report_hours == 1


def test_duplicates_with_nan_precip_period_are_duplicates() -> None:
    df = pd.DataFrame(
        {
            "obs_time_utc": pd.to_datetime(["2024-01-01 12:00"] * 2, utc=True),
            "report_type": ["FM16", "FM15"],
            "dry_bulb_c": [5.0, 5.0],
            "precip_mm": [np.nan, np.nan],
            "precip_period_h": [np.nan, np.nan],
        }
    )
    assert regularise(df, G).duplicates_dropped == 1


def test_empty_object_dtype_frame_all_missing() -> None:
    df = pd.DataFrame(columns=["obs_time_utc", "report_type", "dry_bulb_c", "precip_mm"])
    assert all(str(t) == "object" for t in df.dtypes)
    r = regularise(df, G)
    assert list(r.data.values.columns) == ["dry_bulb_c", "precip_mm"]
    assert np.isnan(r.data.values.to_numpy()).all()
    assert (r.data.flags.to_numpy() == Flag.MISSING).all()
    assert (r.duplicates_dropped, r.multi_report_hours) == (0, 0)


def test_empty_frame_missing_required_column_raises() -> None:
    with pytest.raises(ValueError):
        regularise(pd.DataFrame(columns=["report_type", "dry_bulb_c"]), G)


def test_non_empty_untyped_frame_still_raises() -> None:
    df = pd.DataFrame(
        {"obs_time_utc": ["2024-01-01 12:00"], "report_type": ["FM15"], "dry_bulb_c": [1.0]}
    )
    with pytest.raises(ValueError):
        regularise(df, G)
