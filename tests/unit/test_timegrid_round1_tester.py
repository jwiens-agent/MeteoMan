"""Independent round-1 tester checks for T4 (valid_time keying, off-hour index, docstring)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

import meteoman.timegrid as tg
from meteoman.timegrid import align_instantaneous, align_interval, lst_grid, utc_years_needed


@pytest.mark.parametrize(
    ("tz", "margin", "expected"),
    [
        (0, 0.0, [2023, 2024]),
        (1, 0.0, [2023]),
        (1, 0.5, [2022, 2023]),
        (-6, 0.0, [2023, 2024]),
        (5.75, 0.0, [2022, 2023]),
        (0.5, 0.0, [2023, 2024]),
        (14, 0.0, [2022, 2023]),
    ],
)
def test_valid_time_expectations(tz, margin, expected):
    got = utc_years_needed([2023], tz, keyed_by="valid_time", margin_h=margin)
    assert got == expected


def test_interval_start_unchanged():
    assert utc_years_needed([2023], 0, keyed_by="interval_start") == [2023]
    assert utc_years_needed([2023], 1, keyed_by="interval_start") == [2022, 2023]
    assert utc_years_needed([2023], -6, keyed_by="interval_start") == [2023, 2024]


def test_keyed_by_required():
    with pytest.raises(TypeError):
        utc_years_needed([2023], 0)  # type: ignore[call-arg]


@pytest.mark.parametrize("bad", ["start", "", None, "VALID_TIME"])
def test_bad_keyed_by(bad):
    with pytest.raises(ValueError):
        utc_years_needed([2023], 0, keyed_by=bad)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", [-0.5, -1e-9, math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("kb", ["interval_start", "valid_time"])
def test_bad_margin(bad, kb):
    with pytest.raises(ValueError):
        utc_years_needed([2023], 0, keyed_by=kb, margin_h=bad)  # type: ignore[arg-type]


def _hourly(years):
    idx = pd.date_range(
        f"{years[0]}-01-01", f"{years[-1] + 1}-01-01", freq="h", tz="UTC", inclusive="left"
    )
    return pd.Series(np.arange(len(idx), dtype=float), index=idx)


@pytest.mark.parametrize("tz", [0, 5.75, 1, -6, 14, 0.5])
def test_end_to_end_no_nan(tz):
    grid = lst_grid("2023-01-01", "2023-12-31", tz)
    years = utc_years_needed([2023], tz, keyed_by="valid_time")
    out = align_instantaneous(_hourly(years), grid)
    assert len(out) == 8760
    assert not out.isna().any()


def test_architect_probe_old_answer_leaves_nan():
    grid = lst_grid("2023-01-01", "2023-12-31", 0)
    old = align_instantaneous(_hourly([2023]), grid)
    assert old.isna().sum() == 1 and np.isnan(old.iloc[-1])
    assert not align_instantaneous(_hourly([2023, 2024]), grid).isna().any()


@pytest.mark.parametrize("fn", [align_instantaneous, align_interval])
def test_off_hour_index_raises(fn):
    grid = lst_grid("2023-01-01", "2023-12-31", 0)
    idx = pd.date_range("2023-01-01 00:30", "2024-01-01 00:30", freq="h", tz="UTC")
    s = pd.Series(1.0, index=idx)
    with pytest.raises(ValueError, match="whole UTC hours"):
        fn(s, grid)


def test_off_grid_index_error_on_dataframe():
    grid = lst_grid("2023-01-01", "2023-12-31", 0)
    idx = pd.date_range("2023-01-01 00:15", periods=100, freq="h", tz="UTC")
    with pytest.raises(ValueError):
        align_instantaneous(pd.DataFrame({"a": 1.0}, index=idx), grid)


def test_module_docstring():
    doc = tg.__doc__ or ""
    assert "30 min" in doc and "GHCNh" in doc and "align_instantaneous" in doc
