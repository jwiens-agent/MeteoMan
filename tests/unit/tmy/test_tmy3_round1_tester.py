"""Tester cases for T21 round 1: hour-24 day assignment, dni_low, unique-max most-runs."""

import math
import random

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.tmy import tmy3
from meteoman.tmy.fs import daily_indices
from meteoman.tmy.method import INDEX_NAMES, TmyConfig
from meteoman.tmy.tmy3 import RunStats, Tmy3Method, persistence_exclusions


def _frame(index, ghi):
    n = len(index)
    return pd.DataFrame(
        {
            v.DRY_BULB: np.arange(float(n)),
            v.DEW_POINT: np.arange(float(n)),
            v.WIND_SPEED: np.ones(n),
            v.GHI: ghi,
            v.DNI: ghi,
        },
        index=index,
    )


def test_probe1_utc_two_days_hour24_on_june_1():
    idx = pd.date_range("2023-06-01 01:00", "2023-06-03 00:00", freq="h", tz="UTC")
    assert len(idx) == 48
    ghi = np.ones(48)
    ghi[23] = 500.0  # interval ending 2023-06-02 00:00
    d = daily_indices(_frame(idx, ghi), tz_offset_h=0)
    assert [str(x.date()) for x in d.index] == ["2023-06-01", "2023-06-02"]
    assert d.loc["2023-06-01", "ghi"] == 23 + 500.0
    assert d.loc["2023-06-02", "ghi"] == 24.0


@pytest.mark.parametrize("tz", [0.0, 4.5, -6.0])
def test_old_midnight_start_grid_drops_a_day(tz):
    # An interval-end grid starting 00:00 LST has hour 24 of the previous day first and
    # ends one hour short: the second day is incomplete and must be dropped.
    lst = pd.date_range("2023-06-01 00:00", periods=48, freq="h")
    utc = (lst - pd.Timedelta(hours=tz)).tz_localize("UTC")
    d = daily_indices(_frame(utc, np.ones(48)), tz_offset_h=tz)
    assert [str(x.date()) for x in d.index] == ["2023-06-01"]


def test_probe2_tied_runs_exclude_nobody_on_most_runs():
    def base(a, b):
        return {c: RunStats(a, b) for c in tmy3.CRITERIA}

    r = {0: base(3, 1), 1: base(3, 1), 2: base(1, 5)}
    ex = persistence_exclusions(r)
    assert all(not any(e.startswith("most_runs") for e in ex[y]) for y in r)
    assert all("longest_run:dni_low" in ex[2] for _ in [0])
    assert not any(e.startswith("longest_run") for e in ex[0] + ex[1])


def test_criteria_contains_dni_low_and_rules_apply():
    assert "dni_low" in tmy3.CRITERIA
    r = {y: {c: RunStats(2, 2) for c in tmy3.CRITERIA} for y in range(3)}
    r[0]["dni_low"] = RunStats(0, 0)
    r[1]["dni_low"] = RunStats(5, 4)
    ex = persistence_exclusions(r)
    assert "zero_runs:dni_low" in ex[0]
    assert "longest_run:dni_low" in ex[1] and "most_runs:dni_low" in ex[1]
    assert not any(e.endswith(":dni_low") for e in ex[2])


def _q33(values):  # linear-interpolation quantile written independently of numpy
    s = sorted(values)
    pos = 0.33 * (len(s) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _runs(flags):
    n = longest = cur = 0
    for f in flags:
        cur = cur + 1 if f else 0
        n += 1 if cur == 1 else 0
        longest = max(longest, cur)
    return n, longest


@pytest.mark.parametrize("seed", [8, 1, 2, 3, 4, 5])
def test_dni_low_decision_recomputed_independently(seed):
    rng = random.Random(seed)
    per_year, frames = {}, []
    for y in range(2000, 2008):
        d = {k: [round(rng.gauss(10, 4), 1) for _ in range(30)] for k in INDEX_NAMES}
        per_year[y] = d
        frames.append(pd.DataFrame(d, index=pd.date_range(f"{y}-06-01", periods=30)))
    sel = Tmy3Method().select_month(pd.concat(frames), 6, TmyConfig())
    thr = _q33([x for d in per_year.values() for x in d["dni"]])
    cands = [c.year for c in sel.candidates]
    st = {y: _runs([x < thr for x in per_year[y]["dni"]]) for y in cands}
    mx_l = max(s[1] for s in st.values())
    ns = sorted((s[0] for s in st.values()), reverse=True)
    uniq = ns[0] > 0 and (len(ns) == 1 or ns[0] > ns[1])
    for c in sel.candidates:
        want = set()
        if mx_l > 0 and st[c.year][1] == mx_l:
            want.add("longest_run:dni_low")
        if uniq and st[c.year][0] == ns[0]:
            want.add("most_runs:dni_low")
        if st[c.year][0] == 0:
            want.add("zero_runs:dni_low")
        got = {e for e in c.exclusions if e.endswith(":dni_low")}
        assert got == want, (seed, c.year)
