"""Tester round 1: QC band endpoint over a 0.1 K sweep, single to_lst path, docs wording."""

from __future__ import annotations

import importlib
import inspect
import re
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from meteoman import timegrid
from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.preprocess.qc import QcConfig, qc
from meteoman.timegrid import epw_fields, lst_grid, to_lst

ROOT = Path(__file__).resolve().parents[2]
SITE = Site(lat=40.0, lon=0.0, elevation_m=0.0, tz_offset_h=0.0, name="t")
# DP = DB + 0.6 must stay <= the 35 degC dew-point range limit, so the sweep ends at 34.4.
DB_TEXT = [str(Decimal(i) / 10) for i in range(-600, 345)]
SPOT = ["0.6", "31.7", "-1.1", "-8.3", "-32.2", "-0.4", "-0.8"]
CASES = [DB_TEXT, *[[t] for t in SPOT]]
IDS = ["sweep", *SPOT]


def _run(db_text: list[str], delta: str):
    n = len(db_text)
    rows = ((n + 23) // 24) * 24
    base = lst_grid("2023-03-01", "2023-03-01", 0.0)
    grid = pd.date_range(base[0], periods=rows, freq="h", tz=base.tz)
    hd = HourlyData.empty(grid, (v.DRY_BULB, v.DEW_POINT))
    db = np.full(rows, np.nan)
    dp = np.full(rows, np.nan)
    for i, t in enumerate(db_text):
        db[i] = float(t)
        dp[i] = float(Decimal(t) + Decimal(delta))
    hd.values[v.DRY_BULB] = db
    hd.values[v.DEW_POINT] = dp
    hd.flags[v.DRY_BULB] = np.uint8(Flag.OBSERVED)
    hd.flags[v.DEW_POINT] = np.uint8(Flag.OBSERVED)
    out, stats = qc(hd, SITE, QcConfig())
    return out, stats, db, n


def test_tolerance_constant():
    qcmod = importlib.import_module("meteoman.preprocess.qc")
    assert qcmod._BAND_TOL_K == 1e-9


@pytest.mark.parametrize("texts", CASES, ids=IDS)
def test_dp_plus_half_corrected(texts):
    out, stats, db, n = _run(texts, "0.5")
    np.testing.assert_array_equal(out.values[v.DEW_POINT].to_numpy()[:n], db[:n])
    assert (out.flags[v.DEW_POINT].to_numpy()[:n] == np.uint8(Flag.OBSERVED)).all()
    assert not out.qc_failed[v.DEW_POINT].to_numpy()[:n].any()
    assert stats.total("consistency_corrected") == n
    assert stats.total("consistency") == 0


@pytest.mark.parametrize("texts", CASES, ids=IDS)
def test_dp_plus_six_tenths_failed(texts):
    out, stats, db, n = _run(texts, "0.6")
    assert np.isnan(out.values[v.DEW_POINT].to_numpy()[:n]).all()
    assert out.qc_failed[v.DEW_POINT].to_numpy()[:n].all()
    assert stats.total("consistency") == n
    assert stats.total("consistency_corrected") == 0
    np.testing.assert_array_equal(out.values[v.DRY_BULB].to_numpy()[:n], db[:n])


@pytest.mark.parametrize("delta", ["0.0", "-0.3"])
def test_dp_equal_or_below_untouched(delta):
    out, stats, db, n = _run(DB_TEXT, delta)
    expected = np.array([float(Decimal(t) + Decimal(delta)) for t in DB_TEXT])
    np.testing.assert_array_equal(out.values[v.DEW_POINT].to_numpy()[:n], expected)
    np.testing.assert_array_equal(out.values[v.DRY_BULB].to_numpy()[:n], db[:n])
    assert (out.flags[v.DEW_POINT].to_numpy()[:n] == np.uint8(Flag.OBSERVED)).all()
    assert not out.qc_failed[v.DEW_POINT].to_numpy()[:n].any()
    assert stats.total("consistency") == 0
    assert stats.total("consistency_corrected") == 0


def test_epw_fields_uses_to_lst_after_check():
    src = inspect.getsource(timegrid.epw_fields)
    assert "to_lst(" in src
    assert src.index("_check_utc") < src.index("to_lst(")


@pytest.mark.parametrize("tz", [5.1, -9.3, 5.75, -3.5, 0.0])
def test_epw_fields_new_year(tz):
    g = lst_grid("2023-12-31", "2024-01-01", tz)
    y, m, d, h = epw_fields(g, tz)
    assert (to_lst(g, tz) == to_lst(g, tz).floor("h")).all()
    hits = [i for i in range(len(g)) if (y[i], m[i], d[i], h[i]) == (2024, 1, 1, 1)]
    assert len(hits) == 1


def test_stale_note_removed():
    assert "not yet merged" not in (ROOT / "src/meteoman/epw/build.py").read_text()


def test_owner_guide_wording():
    txt = (ROOT / "docs/tasks/t_835b991a/OWNER_GUIDE.md").read_text()
    assert "1434" not in txt
    assert not re.search(r"\b\d{3,5} passed", txt)
    assert "integer" not in txt.lower()
    assert "EPW-to-UTC" in txt and "fractional" in txt and "out of scope" in txt
