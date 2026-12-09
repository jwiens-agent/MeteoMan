"""Tester checks for T14 round 2: duplicate dropping works by position, not index label."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from meteoman.preprocess.regularise import regularise

GRID = pd.DatetimeIndex(pd.date_range("2024-01-01 10:00", "2024-01-01 13:00", freq="h", tz="UTC"))


def _frame(rows: list[tuple]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["obs_time_utc", "report_type", "temp_c"])
    df["obs_time_utc"] = pd.to_datetime(df["obs_time_utc"], utc=True)
    return df


DUP = [("2024-01-01 12:00", "FM15", 5.0), ("2024-01-01 12:00", "FM16", 5.0)]
DISTINCT = [("2024-01-01 13:00", "FM15", 7.0), ("2024-01-01 13:10", "FM15", 8.0)]


def _run(df: pd.DataFrame) -> tuple[int, int, np.ndarray]:
    r = regularise(df, GRID)
    return r.duplicates_dropped, r.multi_report_hours, r.data.values.to_numpy()


def _probe(ignore_index: bool) -> pd.DataFrame:
    return pd.concat([_frame(DUP), _frame(DISTINCT)], ignore_index=ignore_index)


def test_architect_probe_counts_and_values_match() -> None:
    d1, m1, v1 = _run(_probe(True))
    d2, m2, v2 = _run(_probe(False))
    assert (d1, m1) == (1, 1)
    assert (d2, m2) == (1, 1)
    np.testing.assert_array_equal(v1, v2)


@pytest.mark.parametrize("kind", ["strings", "shuffled", "constant"])
def test_non_default_index_matches_default(kind: str) -> None:
    base = _probe(True)
    ref = _run(base)
    df = base.copy()
    n = len(df)
    if kind == "strings":
        df.index = [f"r{i}" for i in range(n)]
    elif kind == "shuffled":
        df.index = [3, 0, 2, 1][:n] if n == 4 else list(reversed(range(n)))
    else:
        df.index = [0] * n
    got = _run(df)
    assert got[:2] == ref[:2]
    np.testing.assert_array_equal(got[2], ref[2])


@pytest.mark.parametrize("swap", [False, True])
@pytest.mark.parametrize("ignore", [False, True])
def test_fm15_kept_regardless_of_order(swap: bool, ignore: bool) -> None:
    rows = [
        ("2024-01-01 12:00", "FM16", 5.0),
        ("2024-01-01 12:00", "FM15", 5.0),
    ]
    if swap:
        rows.reverse()
    df = pd.concat([_frame(rows), _frame(DISTINCT)], ignore_index=ignore)
    d, m, _ = _run(df)
    assert (d, m) == (1, 1)
