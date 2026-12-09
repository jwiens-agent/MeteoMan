"""Tester cases for T21: a stdlib-only oracle of the PLAN §3.6 rules vs the library."""

import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from meteoman.tmy.fs import fs_statistic
from meteoman.tmy.method import DEFAULT_WEIGHTS, INDEX_NAMES, TmyConfig
from meteoman.tmy.tmy3 import Tmy3Method

FIX = Path(__file__).parents[2] / "fixtures" / "tmy"
W = {k: n / 20 for k, n in zip(INDEX_NAMES, [1, 1, 2, 1, 1, 2, 1, 1, 5, 5], strict=True)}


def cdf(s, x):
    return sum(1 for v in s if v <= x) / len(s)


def fs(c, lt):
    return sum(abs(cdf(c, x) - cdf(lt, x)) for x in c) / len(c)


def quant(s, q):  # linear interpolation (numpy default)
    s = sorted(s)
    pos = q * (len(s) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def median(s):
    return quant(s, 0.5)


def runs(flags):
    n = longest = cur = 0
    for f in flags:
        if f:
            cur += 1
            if cur == 1:
                n += 1
            longest = max(longest, cur)
        else:
            cur = 0
    return n, longest


def oracle(per_year, weights):
    """per_year: {year: {index: [daily values, consecutive days]}} -> (chosen, ranked, excl)."""
    lt = {k: [v for y in per_year.values() for v in y[k]] for k in INDEX_NAMES}
    ws = {y: sum(weights[k] * fs(d[k], lt[k]) for k in INDEX_NAMES) for y, d in per_year.items()}
    pre = sorted(ws, key=lambda y: (ws[y], y))[:5]
    mm, md = sum(lt["ghi"]) / len(lt["ghi"]), median(lt["ghi"])
    dm = {y: abs(sum(per_year[y]["ghi"]) / len(per_year[y]["ghi"]) - mm) for y in pre}
    dd = {y: abs(median(per_year[y]["ghi"]) - md) for y in pre}
    rk = lambda d: {y: sorted(d.values()).index(v) + 1 for y, v in d.items()}  # noqa: E731
    rm, rd = rk(dm), rk(dd)
    ranked = sorted(pre, key=lambda y: (rm[y] + rd[y], ws[y], y))
    hot, cold, lo = quant(lt["db_mean"], 0.67), quant(lt["db_mean"], 0.33), quant(lt["ghi"], 0.33)
    dlo = quant(lt["dni"], 0.33)
    r = {}
    for y in pre:
        d = per_year[y]
        r[y] = {
            "hot": runs([v > hot for v in d["db_mean"]]),
            "cold": runs([v < cold for v in d["db_mean"]]),
            "ghi": runs([v < lo for v in d["ghi"]]),
            "dni": runs([v < dlo for v in d["dni"]]),
        }
    excl = {y: set() for y in pre}
    for c in ("hot", "cold", "ghi", "dni"):
        ns = sorted((r[y][c][0] for y in pre), reverse=True)
        most = ns[0] if ns[0] > 0 and (len(ns) == 1 or ns[0] > ns[1]) else None  # unique max
        longest = max(r[y][c][1] for y in pre)
        for y in pre:
            if r[y][c][0] == 0 or r[y][c][0] == most or r[y][c][1] == longest:
                excl[y].add(c)
    surv = [y for y in ranked if not excl[y]]
    return (surv[0] if surv else ranked[0]), ranked, excl, ws


def handcheck_years():
    d = json.loads((FIX / "handcheck.json").read_text())
    return d["month"], {int(y): c for y, c in d["years"].items()}


def to_frame(month, per_year):
    frames = []
    for y, c in per_year.items():
        idx = pd.date_range(f"{y}-{month:02d}-01", periods=len(next(iter(c.values()))), freq="D")
        frames.append(pd.DataFrame(c, index=idx))
    return pd.concat(frames)


def test_handcheck_matches_independent_oracle():
    month, per_year = handcheck_years()
    chosen, ranked, excl, ws = oracle(per_year, W)
    sel = Tmy3Method().select_month(to_frame(month, per_year), month, TmyConfig())
    assert [c.year for c in sel.candidates] == ranked
    assert sel.chosen_year == chosen
    for y, w in ws.items():
        assert sel.ws_by_year[y] == pytest.approx(w, abs=1e-9)
    for c in sel.candidates:
        assert bool(c.exclusions) == bool(excl[c.year]), c.year


def test_default_weights_are_the_plan_values():
    assert {k: DEFAULT_WEIGHTS[k] for k in INDEX_NAMES} == pytest.approx(W)
    assert sum(DEFAULT_WEIGHTS.values()) == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("cand", "lt"),
    [
        ([10.0], [1, 2, 3]),  # candidate wholly above the long-term sample
        ([10.0, 10.0, 10.0], [1, 2, 3]),
        ([0.0, 0.5, 0.7], [1, 2, 3]),  # distinct days wholly below
    ],
)
def test_fs_disjoint_is_one_literal_ac(cand, lt):
    assert fs_statistic(cand, lt) == pytest.approx(1.0)


def test_fs_bounds_and_endpoints():
    assert fs_statistic([1, 2, 3], [1, 2, 3]) == 0.0
    assert fs_statistic([0.0], [1, 2, 3]) == 1.0
    assert fs_statistic([0.0, 0.0, 0.0], [1, 2, 3]) == 1.0
    rng = random.Random(1)
    for _ in range(50):
        c = [rng.randint(0, 9) for _ in range(30)]
        lt = [rng.randint(0, 9) for _ in range(180)]
        assert 0.0 <= fs_statistic(c, lt) <= 1.0
        assert fs_statistic(c, lt) == pytest.approx(fs(c, lt), abs=1e-12)


@pytest.mark.parametrize("seed", range(6))
def test_random_history_matches_oracle_and_excluded_month(seed):
    rng = random.Random(seed)
    years = list(range(2000, 2009))
    start = {y: date(y, 3, 1) for y in years}
    per_year = {y: {k: [rng.gauss(10, 4) for _ in range(31)] for k in INDEX_NAMES} for y in years}
    rows = []
    for y in years:
        for i in range(31):
            rows.append(
                (
                    pd.Timestamp(start[y] + timedelta(days=i)),
                    {k: per_year[y][k][i] for k in INDEX_NAMES},
                )
            )
    hist = pd.DataFrame([r[1] for r in rows], index=pd.DatetimeIndex([r[0] for r in rows]))
    drop = years[seed % len(years)]
    cfg = TmyConfig(excluded_months=frozenset({(drop, 3)}))
    sel = Tmy3Method().select_month(hist, 3, cfg)
    kept = {y: d for y, d in per_year.items() if y != drop}
    chosen, ranked, _, ws = oracle(kept, W)
    assert drop not in sel.long_term_years
    assert drop not in sel.ws_by_year
    assert drop not in [c.year for c in sel.candidates]
    assert [c.year for c in sel.candidates] == ranked
    assert sel.chosen_year == chosen
    for y, w in ws.items():
        assert sel.ws_by_year[y] == pytest.approx(w, abs=1e-9)
