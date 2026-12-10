"""T22 round 1: the public ``candidate_years`` helper shared with ``select_month``."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from meteoman.tmy.method import INDEX_NAMES, InsufficientHistory, TmyConfig
from meteoman.tmy.tmy3 import Tmy3Method, candidate_years


def _daily(years, days_per_month=3, seed=1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = [
        pd.Timestamp(year=y, month=m, day=d)
        for y in years
        for m in range(1, 13)
        for d in range(1, days_per_month + 1)
    ]
    return pd.DataFrame(rng.normal(size=(len(idx), len(INDEX_NAMES))), idx, list(INDEX_NAMES))


def test_every_month_lists_every_year_when_nothing_is_missing_or_excluded():
    cand = candidate_years(_daily([2019, 2020, 2021]), TmyConfig())
    assert cand == dict.fromkeys(range(1, 13), [2019, 2020, 2021])


def test_excluded_months_and_nan_days_drop_a_year_from_that_month_only():
    daily = _daily([2019, 2020, 2021])
    daily.loc["2020-05-01":"2020-05-03", INDEX_NAMES[0]] = np.nan  # every May 2020 day invalid
    cfg = TmyConfig(excluded_months=frozenset({(2021, 7)}))
    cand = candidate_years(daily, cfg)
    assert cand[5] == [2019, 2021] and cand[7] == [2019, 2020]
    assert all(cand[m] == [2019, 2020, 2021] for m in (1, 2, 3, 4, 6, 8, 9, 10, 11, 12))


def test_a_year_with_one_eligible_day_is_a_candidate():
    daily = _daily([2019, 2020, 2021])
    daily.loc["2020-05-02":"2020-05-03", INDEX_NAMES[0]] = np.nan  # one valid day left
    assert candidate_years(daily, TmyConfig())[5] == [2019, 2020, 2021]


def test_select_month_selects_from_exactly_the_candidate_years():
    daily = _daily([2019, 2020, 2021, 2022])
    cfg = TmyConfig(excluded_months=frozenset({(2020, 3), (2021, 3)}))
    cand = candidate_years(daily, cfg)[3]
    assert cand == [2019, 2022]
    sel = Tmy3Method().select_month(daily, 3, cfg)
    assert sorted(c.year for c in sel.candidates) == cand


def test_select_month_without_candidates_is_insufficient_history():
    daily = _daily([2019, 2020, 2021])
    cfg = TmyConfig(excluded_months=frozenset((y, 3) for y in (2019, 2020, 2021)))
    assert candidate_years(daily, cfg)[3] == []
    with pytest.raises(InsufficientHistory):
        Tmy3Method().select_month(daily, 3, cfg)
