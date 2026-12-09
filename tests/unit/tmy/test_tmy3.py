"""T21: TMY3 selection (FS/WS, pre-selection, ranking, persistence, exclusions, weights)."""

import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.tmy.fs import daily_indices, ecdf, fs_statistic, weighted_sum
from meteoman.tmy.method import (
    DEFAULT_WEIGHTS,
    INDEX_NAMES,
    InsufficientHistory,
    InvalidTmyConfig,
    TmyConfig,
    TypicalYearMethod,
)
from meteoman.tmy.tmy3 import RunStats, Tmy3Method, persistence_exclusions, run_stats

FIX = Path(__file__).parents[2] / "fixtures" / "tmy"


def load_handcheck() -> pd.DataFrame:
    data = json.loads((FIX / "handcheck.json").read_text())
    frames = []
    for year, cols in data["years"].items():
        idx = pd.date_range(f"{year}-{data['month']:02d}-01", periods=data["ndays"], freq="D")
        frames.append(pd.DataFrame(cols, index=idx))
    return pd.concat(frames)


def read_csv(name: str) -> list[dict[str, str]]:
    with open(FIX / name, newline="") as fh:
        return list(csv.DictReader(fh))


# --- FS basics -------------------------------------------------------------------------


def test_fs_identical_distributions_is_zero():
    x = [3.0, 1.0, 4.0, 1.5, 9.0, 2.6]
    assert fs_statistic(x, x) == 0.0
    assert fs_statistic(x, list(reversed(x)) * 3) == pytest.approx(0.0, abs=1e-12)


def test_fs_disjoint_distributions_is_one():
    # Candidate days all on one side of the long-term sample (tied or single day too).
    assert fs_statistic([1.0, 1.0, 1.0], [10.0, 11.0, 12.0]) == 1.0
    assert fs_statistic([1.0], [10.0, 11.0]) == 1.0


def test_fs_disjoint_distinct_days_is_one():
    # n distinct days wholly on one side: disjoint supports are defined as FS = 1
    assert fs_statistic([1.0, 2.0, 3.0], [10.0, 11.0, 12.0]) == 1.0
    assert fs_statistic([10.0, 11.0, 12.0], [1.0, 2.0, 3.0]) == 1.0


def test_ecdf_counts_ties_inclusively():
    assert list(ecdf([1, 2, 2, 3], [0, 1, 2, 3, 4])) == [0.0, 0.25, 0.75, 1.0, 1.0]


def test_fs_rejects_empty():
    with pytest.raises(ValueError):
        fs_statistic([], [1.0])


def test_weighted_sum():
    fs = dict.fromkeys(INDEX_NAMES, 0.5)
    assert weighted_sum(fs, DEFAULT_WEIGHTS) == pytest.approx(0.5, abs=1e-12)


# --- hand-checked fixture --------------------------------------------------------------


def test_handcheck_fs_and_ws_match_independent_csv():
    hist = load_handcheck()
    sel = Tmy3Method().select_month(hist, 6, TmyConfig())
    rows = {r["year"]: r for r in read_csv("handcheck_expected.csv")}
    assert len(rows) == 6
    for y, row in rows.items():
        year = int(y)
        for k in INDEX_NAMES:
            exp = float(row[k])
            f = hist[hist.index.year == year][k].to_numpy(float)
            assert fs_statistic(f, hist[k].to_numpy(float)) == pytest.approx(exp, abs=1e-9)
        assert sel.ws_by_year[year] == pytest.approx(float(row["ws"]), abs=1e-9)


def test_handcheck_candidates_ranking_and_choice_match_csv():
    sel = Tmy3Method().select_month(load_handcheck(), 6, TmyConfig())
    rows = read_csv("handcheck_ranking.csv")
    assert [c.year for c in sel.candidates] == [int(r["year"]) for r in rows]
    assert len(sel.candidates) == 5
    ws = sel.ws_by_year
    assert {c.year for c in sel.candidates} == set(sorted(ws, key=lambda y: (ws[y], y))[:5])
    for c, r in zip(sel.candidates, rows, strict=True):
        assert c.rank == int(r["rank"])
        assert set(c.exclusions) == set(filter(None, r["exclusions"].split(";")))
    assert sel.chosen_year == next(int(r["year"]) for r in rows if r["chosen"] == "1")
    assert not sel.fallback


def test_handcheck_ranking_differs_from_ws_order():
    sel = Tmy3Method().select_month(load_handcheck(), 6, TmyConfig())
    by_ws = sorted((c.year for c in sel.candidates), key=lambda y: sel.ws_by_year[y])
    assert by_ws != [c.year for c in sel.candidates]


def test_protocol_conformance():
    m: TypicalYearMethod = Tmy3Method()
    assert callable(m.select)


# --- persistence -----------------------------------------------------------------------


def _base() -> dict[int, dict[str, RunStats]]:
    # four candidates with distinct run counts and lengths (year y: y+1 runs, longest y+1)
    crit = ("db_hot", "db_cold", "ghi_low", "dni_low")
    return {y: dict.fromkeys(crit, RunStats(y + 1, y + 1)) for y in range(4)}


def test_persistence_excludes_longest_run():
    r = _base()
    r[1]["db_hot"] = RunStats(2, 9)  # not the most runs, but the longest run
    ex = persistence_exclusions(r)
    assert "longest_run:db_hot" in ex[1]
    assert "most_runs:db_hot" not in ex[1]
    assert not any("longest_run:db_hot" in ex[y] for y in (0, 2, 3))


def test_persistence_excludes_most_runs():
    r = _base()
    r[1]["db_cold"] = RunStats(9, 2)  # most runs, but not the longest
    ex = persistence_exclusions(r)
    assert "most_runs:db_cold" in ex[1]
    assert "longest_run:db_cold" not in ex[1]
    assert not any("most_runs:db_cold" in ex[y] for y in (0, 2, 3))


def test_persistence_excludes_zero_runs():
    r = _base()
    r[0]["ghi_low"] = RunStats(0, 0)
    ex = persistence_exclusions(r)
    assert "zero_runs:ghi_low" in ex[0]
    assert not any("zero_runs" in s for y in (1, 2, 3) for s in ex[y])
    assert ex[1] == ()  # a middling candidate survives every criterion


def test_persistence_all_zero_runs_not_longest():
    r = {
        y: dict.fromkeys(("db_hot", "db_cold", "ghi_low", "dni_low"), RunStats(0, 0))
        for y in range(2)
    }
    ex = persistence_exclusions(r)
    assert all(not any(s.startswith(("longest", "most")) for s in e) for e in ex.values())
    assert all(len(e) == 4 for e in ex.values())


def test_persistence_most_runs_tie_excludes_nobody_on_that_ground():
    # architect probe: runs (3, 3, 1); the third candidate holds the longest run
    r = _base()
    del r[3]
    r[0]["db_hot"] = RunStats(3, 1)
    r[1]["db_hot"] = RunStats(3, 1)
    r[2]["db_hot"] = RunStats(1, 5)
    ex = persistence_exclusions(r)
    assert not any("most_runs:db_hot" in ex[y] for y in r)
    assert "longest_run:db_hot" in ex[2]


def test_persistence_most_runs_unique_maximum_excluded():
    r = _base()
    r[0]["dni_low"] = RunStats(7, 1)
    r[1]["dni_low"] = RunStats(3, 1)
    r[2]["dni_low"] = RunStats(3, 1)
    r[3]["dni_low"] = RunStats(1, 1)
    ex = persistence_exclusions(r)
    assert [y for y in r if "most_runs:dni_low" in ex[y]] == [0]


def test_dni_low_persistence_alone_changes_chosen_year(monkeypatch):
    # Known answer (random.Random(8) history, 8 years x 30 June days): without the
    # dni_low criterion year 2000 is chosen; with it 2000 is excluded for its DNI runs
    # and 2005 is chosen. The other three criteria do not exclude 2000.
    import random

    from meteoman.tmy import tmy3

    rng = random.Random(8)
    frames = []
    for y in range(2000, 2008):
        d = {k: [round(rng.gauss(10, 4), 1) for _ in range(30)] for k in INDEX_NAMES}
        frames.append(pd.DataFrame(d, index=pd.date_range(f"{y}-06-01", periods=30)))
    hist = pd.concat(frames)
    full = Tmy3Method().select_month(hist, 6, TmyConfig())
    monkeypatch.setattr(tmy3, "CRITERIA", ("db_hot", "db_cold", "ghi_low"))
    without = Tmy3Method().select_month(hist, 6, TmyConfig())
    assert without.chosen_year == 2000 and not without.fallback
    assert full.chosen_year == 2005 and not full.fallback
    by = {c.year: c for c in full.candidates}
    assert any(e.endswith(":dni_low") for e in by[2000].exclusions)
    assert not any(not e.endswith(":dni_low") for e in by[2000].exclusions)


def test_run_stats_counts_consecutive_days_only():
    d = list(pd.date_range("2020-06-01", periods=8))
    flags = [True, True, False, True, True, True, False, True]
    assert run_stats(flags, d) == RunStats(3, 3)
    # a gap in the calendar breaks a run even when both days are flagged
    dates = [d[0], d[1], d[3]]
    assert run_stats([True, True, True], dates) == RunStats(2, 2)


def _synthetic_history(n_years: int = 6, days: int = 30, *, months=(6,)) -> pd.DataFrame:
    rng = np.random.default_rng(5)
    frames = []
    for yi in range(n_years):
        for m in months:
            idx = pd.date_range(f"{2000 + yi}-{m:02d}-01", periods=days)
            frames.append(
                pd.DataFrame(
                    {k: rng.normal(10 + yi * 0.1, 3, days) for k in INDEX_NAMES}, index=idx
                )
            )
    return pd.concat(frames)


def test_fallback_to_first_ranked_when_all_candidates_excluded():
    # Only 2 years: every candidate is the longest/most/zero-run holder for some criterion
    # or ties -> craft identical data so all tie on longest run and are excluded.
    idx = pd.date_range("2000-06-01", periods=10)
    flat = {k: np.arange(10.0) for k in INDEX_NAMES}
    frames = [pd.DataFrame(flat, index=idx + pd.DateOffset(years=i)) for i in range(3)]
    sel = Tmy3Method().select_month(pd.concat(frames), 6, TmyConfig())
    assert sel.fallback
    assert all(c.exclusions for c in sel.candidates)
    assert sel.chosen_year == sel.candidates[0].year
    assert sel.chosen_year == 2000  # all tie everywhere; earliest year ranks first


def test_fewer_than_five_years_uses_all_as_candidates():
    sel = Tmy3Method().select_month(_synthetic_history(3), 6, TmyConfig())
    assert len(sel.candidates) == 3


# --- excluded months -------------------------------------------------------------------


def test_excluded_month_never_candidate_nor_in_long_term():
    hist = _synthetic_history(6)
    # make 2002-06 wildly different so it would shift the long-term CDF if included
    hist.loc[hist.index.year == 2002, list(INDEX_NAMES)] += 1000
    cfg = TmyConfig(excluded_months=frozenset({(2002, 6)}))
    sel = Tmy3Method().select_month(hist, 6, cfg)
    assert 2002 not in {c.year for c in sel.candidates}
    assert 2002 not in sel.ws_by_year
    assert 2002 not in sel.long_term_years
    # identical to running on the history with that month physically removed
    ref = Tmy3Method().select_month(hist[hist.index.year != 2002], 6, TmyConfig())
    assert sel.ws_by_year == ref.ws_by_year
    assert sel.chosen_year == ref.chosen_year


def test_exclusion_is_per_month_not_per_year():
    hist = _synthetic_history(5, months=(5, 6))
    cfg = TmyConfig(excluded_months=frozenset({(2001, 5)}))
    m = Tmy3Method()
    assert 2001 not in m.select_month(hist, 5, cfg).long_term_years
    assert 2001 in m.select_month(hist, 6, cfg).long_term_years


def test_all_years_excluded_raises():
    hist = _synthetic_history(2)
    cfg = TmyConfig(excluded_months=frozenset({(2000, 6), (2001, 6)}))
    with pytest.raises(InsufficientHistory):
        Tmy3Method().select_month(hist, 6, cfg)


def test_select_all_months_and_missing_columns():
    hist = _synthetic_history(4, months=tuple(range(1, 13)), days=28)
    sel = Tmy3Method().select(hist, TmyConfig())
    assert sorted(sel.months) == list(range(1, 13))
    assert set(sel.chosen_years) == set(range(1, 13))
    with pytest.raises(InsufficientHistory):
        Tmy3Method().select(hist.drop(columns=["dni"]), TmyConfig())
    with pytest.raises(InsufficientHistory):  # month 12 missing entirely
        Tmy3Method().select(hist[hist.index.month != 12], TmyConfig())


# --- weights ---------------------------------------------------------------------------


def test_default_weights_are_tmy3_and_sum_to_one():
    w = TmyConfig().weights
    assert sum(w.values()) == pytest.approx(1.0, abs=1e-12)
    assert w["ghi"] == w["dni"] == 0.25
    assert w["db_mean"] == w["dp_mean"] == 0.10
    assert w["db_max"] == w["ws_max"] == w["ws_mean"] == 0.05


def test_custom_weights_accepted_and_change_ws():
    hist = load_handcheck()
    only_ghi = {k: 0.0 for k in INDEX_NAMES} | {"ghi": 1.0}
    sel = Tmy3Method().select_month(hist, 6, TmyConfig(weights=only_ghi))
    year = sel.candidates[0].year
    f = hist[hist.index.year == year]["ghi"].to_numpy(float)
    assert sel.ws_by_year[year] == pytest.approx(
        fs_statistic(f, hist["ghi"].to_numpy(float)), abs=1e-12
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda w: w.update(ghi=0.5),  # sum != 1
        lambda w: w.pop("dni"),  # missing
        lambda w: w.update(bogus=0.0),  # unknown
        lambda w: w.update(ghi=-0.1, dni=0.6),  # negative
        lambda w: w.update(ghi=float("nan")),
        lambda w: w.update(ghi=True),
    ],
)
def test_invalid_weights_rejected(mutate):
    w = dict(DEFAULT_WEIGHTS)
    mutate(w)
    with pytest.raises(InvalidTmyConfig):
        TmyConfig(weights=w)


def test_invalid_n_candidates():
    with pytest.raises(InvalidTmyConfig):
        TmyConfig(n_candidates=0)


# --- hourly -> daily indices -----------------------------------------------------------


def test_daily_indices_lst_days_and_totals():
    # interval-END instants: 01:00 Jun 1 .. 00:00 Jun 3 UTC is two complete days
    idx = pd.date_range("2020-06-01 01:00", periods=48, freq="h", tz="UTC")
    vals = pd.DataFrame(
        {
            v.DRY_BULB: np.arange(48.0),
            v.DEW_POINT: np.arange(48.0) - 5,
            v.WIND_SPEED: np.ones(48),
            v.GHI: np.full(48, 10.0),
            v.DNI: np.full(48, 20.0),
        },
        index=idx,
    )
    d = daily_indices(vals, tz_offset_h=0)
    assert len(d) == 2
    assert d.loc["2020-06-01", "db_max"] == 23 and d.loc["2020-06-01", "db_min"] == 0
    assert d.loc["2020-06-01", "ghi"] == 240 and d.loc["2020-06-02", "dni"] == 480
    assert d.loc["2020-06-02", "dp_mean"] == pytest.approx(35.5 - 5)
    # a -6 h offset moves the day boundary; the partial days at the ends are dropped
    d6 = daily_indices(vals, tz_offset_h=-6)
    assert list(d6.index) == [pd.Timestamp("2020-06-01")]
    assert list(d.columns) == list(INDEX_NAMES)


@pytest.mark.parametrize("tz", [0.0, 4.5, -6.0])
def test_daily_indices_hour_24_belongs_to_earlier_day(tz):
    # Two complete interval-ending days in local standard time: 01:00 LST day 1 to
    # 00:00 LST day 3. The interval ending 00:00 LST is hour 24 of the previous day.
    lst = pd.date_range("2023-06-01 01:00", periods=48, freq="h")
    utc = (lst - pd.Timedelta(hours=tz)).tz_localize("UTC")
    ghi = np.ones(48)
    ghi[23] = 1000.0  # ends 00:00 Jun 2 LST: hour 24 of Jun 1
    ghi[47] = 2000.0  # ends 00:00 Jun 3 LST: hour 24 of Jun 2
    vals = pd.DataFrame(
        {
            v.DRY_BULB: np.arange(48.0),
            v.DEW_POINT: np.arange(48.0),
            v.WIND_SPEED: np.ones(48),
            v.GHI: ghi,
            v.DNI: ghi,
        },
        index=utc,
    )
    d = daily_indices(vals, tz_offset_h=tz)
    assert list(d.index) == [pd.Timestamp("2023-06-01"), pd.Timestamp("2023-06-02")]
    assert d.loc["2023-06-01", "ghi"] == 23 + 1000.0
    assert d.loc["2023-06-02", "ghi"] == 23 + 2000.0
    assert d.loc["2023-06-01", "db_max"] == 23  # hour 24 sits with Jun 1
    assert d.loc["2023-06-02", "db_min"] == 24
