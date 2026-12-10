"""TMY3 month selection: FS pre-selection, mean/median ranking, persistence.

Reference: Wilcox & Marion 2008, NREL/TP-581-43156 (TMY3 method, reusing the
steps of Marion & Urban 1995, TMY2): FS statistic eq. 1 p. 11, weights Table 2-1
p. 13, persistence criteria section 2.2 p. 14 (runs of daily mean dry bulb above the
pooled 67th and below the 33rd percentile, and of daily GHI and DNI below the 33rd
percentile) and candidate exclusion section 2.3 p. 14: a candidate is dropped if it
holds the longest run, if it has the unique maximum number of runs (a tie for the
most runs excludes nobody), or if it has zero runs.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from meteoman.tmy.fs import fs_statistic, weighted_sum
from meteoman.tmy.method import INDEX_NAMES, InsufficientHistory, TmyConfig

CRITERIA: tuple[str, ...] = ("db_hot", "db_cold", "ghi_low", "dni_low")


@dataclass(frozen=True)
class RunStats:
    """Run-length summary of one persistence criterion for one candidate."""

    n_runs: int
    longest: int


@dataclass(frozen=True)
class Candidate:
    year: int
    fs: Mapping[str, float]
    ws: float
    ghi_mean: float
    ghi_median: float
    rank: int  # 1 = best, among the pre-selected candidates
    runs: Mapping[str, RunStats]
    exclusions: tuple[str, ...]  # e.g. ("longest_run:db_hot", "zero_runs:ghi_low")


@dataclass(frozen=True)
class MonthSelection:
    month: int
    chosen_year: int
    fallback: bool  # True when every candidate was excluded; first-ranked chosen
    candidates: tuple[Candidate, ...]  # ranked, best first
    ws_by_year: Mapping[int, float]  # WS of every eligible year
    long_term_years: tuple[int, ...]  # years whose month is in the long-term CDF


@dataclass(frozen=True)
class TmySelection:
    months: Mapping[int, MonthSelection]

    @property
    def chosen_years(self) -> dict[int, int]:
        return {m: s.chosen_year for m, s in sorted(self.months.items())}


def run_stats(flags: Sequence[bool], dates: Sequence[pd.Timestamp]) -> RunStats:
    """Count runs of consecutive calendar days with ``flags`` True."""
    n_runs = longest = cur = 0
    prev: pd.Timestamp | None = None
    for flag, d in zip(flags, dates, strict=True):
        if flag:
            if cur and prev is not None and (d - prev) == pd.Timedelta(days=1):
                cur += 1
            else:
                cur = 1
                n_runs += 1
            longest = max(longest, cur)
        else:
            cur = 0
        prev = d
    return RunStats(n_runs, longest)


def persistence_exclusions(
    runs: Mapping[int, Mapping[str, RunStats]],
) -> dict[int, tuple[str, ...]]:
    """Reasons each candidate year is excluded by the persistence criteria.

    For each criterion, among the candidates (Wilcox & Marion 2008, section 2.3,
    p. 14): the one(s) with the longest run (only if > 0), the single candidate with
    strictly more runs than every other (none when several tie for the most, or when
    the maximum is 0) and any with zero runs are excluded.
    """
    out: dict[int, list[str]] = {y: [] for y in runs}
    for c in CRITERIA:
        longest = max(r[c].longest for r in runs.values())
        counts = sorted((r[c].n_runs for r in runs.values()), reverse=True)
        unique_most = counts[0] > 0 and (len(counts) == 1 or counts[0] > counts[1])
        for y, r in runs.items():
            if longest > 0 and r[c].longest == longest:
                out[y].append(f"longest_run:{c}")
            if unique_most and r[c].n_runs == counts[0]:
                out[y].append(f"most_runs:{c}")
            if r[c].n_runs == 0:
                out[y].append(f"zero_runs:{c}")
    return {y: tuple(v) for y, v in out.items()}


def _rank_by_ghi(
    ghi_mean: Mapping[int, float],
    ghi_median: Mapping[int, float],
    lt_mean: float,
    lt_median: float,
    ws: Mapping[int, float],
) -> list[int]:
    """Order years by closeness of month mean and median daily GHI to long-term.

    Score = rank by |mean diff| + rank by |median diff| (ties share the better
    rank); remaining ties broken by lower WS, then earlier year.
    """
    years = list(ghi_mean)

    def ranks(diff: dict[int, float]) -> dict[int, int]:
        order = sorted(diff.values())
        return {y: order.index(d) + 1 for y, d in diff.items()}

    r_mean = ranks({y: abs(ghi_mean[y] - lt_mean) for y in years})
    r_med = ranks({y: abs(ghi_median[y] - lt_median) for y in years})
    return sorted(years, key=lambda y: (r_mean[y] + r_med[y], ws[y], y))


def _select_month(month: int, frame: pd.DataFrame, config: TmyConfig) -> MonthSelection:
    years = sorted(frame.index.year.unique())
    if not years:
        raise InsufficientHistory(f"month {month}: no eligible years")
    by_year = {y: frame[frame.index.year == y] for y in years}
    long_term = {k: frame[k].to_numpy(dtype=float) for k in INDEX_NAMES}

    fs_by_year: dict[int, dict[str, float]] = {}
    ws_by_year: dict[int, float] = {}
    for y, f in by_year.items():
        fs_by_year[y] = {
            k: fs_statistic(f[k].to_numpy(dtype=float), long_term[k]) for k in INDEX_NAMES
        }
        ws_by_year[y] = weighted_sum(fs_by_year[y], config.weights)

    pre = sorted(years, key=lambda y: (ws_by_year[y], y))[: config.n_candidates]
    ghi_mean = {y: float(by_year[y]["ghi"].mean()) for y in pre}
    ghi_median = {y: float(by_year[y]["ghi"].median()) for y in pre}
    ranked = _rank_by_ghi(
        ghi_mean,
        ghi_median,
        float(np.mean(long_term["ghi"])),
        float(np.median(long_term["ghi"])),
        ws_by_year,
    )

    hot = float(np.quantile(long_term["db_mean"], 0.67))
    cold = float(np.quantile(long_term["db_mean"], 0.33))
    ghi_lo = float(np.quantile(long_term["ghi"], 0.33))
    dni_lo = float(np.quantile(long_term["dni"], 0.33))
    runs: dict[int, dict[str, RunStats]] = {}
    for y in pre:
        f = by_year[y]
        dates = list(f.index)
        runs[y] = {
            "db_hot": run_stats((f["db_mean"] > hot).tolist(), dates),
            "db_cold": run_stats((f["db_mean"] < cold).tolist(), dates),
            "ghi_low": run_stats((f["ghi"] < ghi_lo).tolist(), dates),
            "dni_low": run_stats((f["dni"] < dni_lo).tolist(), dates),
        }
    excl = persistence_exclusions(runs)

    survivors = [y for y in ranked if not excl[y]]
    fallback = not survivors
    chosen = ranked[0] if fallback else survivors[0]
    cands = tuple(
        Candidate(
            year=y,
            fs=fs_by_year[y],
            ws=ws_by_year[y],
            ghi_mean=ghi_mean[y],
            ghi_median=ghi_median[y],
            rank=i + 1,
            runs=runs[y],
            exclusions=excl[y],
        )
        for i, y in enumerate(ranked)
    )
    return MonthSelection(month, chosen, fallback, cands, ws_by_year, tuple(years))


class Tmy3Method:
    """TMY3 selection from a frame of daily indices (``INDEX_NAMES`` columns,
    DatetimeIndex of calendar dates)."""

    @staticmethod
    def _eligible(history: pd.DataFrame, config: TmyConfig) -> pd.DataFrame:
        missing = [k for k in INDEX_NAMES if k not in history.columns]
        if missing:
            raise InsufficientHistory(f"history lacks daily indices: {missing}")
        h = history[list(INDEX_NAMES)].dropna().sort_index()
        if config.excluded_months:
            keys = pd.Series(list(zip(h.index.year, h.index.month, strict=True)), index=h.index)
            h = h[~keys.isin(config.excluded_months)]
        return h

    def select_month(self, history: pd.DataFrame, month: int, config: TmyConfig) -> MonthSelection:
        """Select the typical year for one calendar month (1-12)."""
        sub = self._eligible(history, config)
        sub = sub[sub.index.month == month]
        if not candidate_years(history, config)[month]:
            raise InsufficientHistory(f"month {month}: no eligible years after exclusions")
        if sub.empty:
            raise InsufficientHistory(f"month {month}: no eligible years after exclusions")
        return _select_month(month, sub, config)

    def select(self, history: pd.DataFrame, config: TmyConfig) -> TmySelection:
        """Select the typical year for every calendar month."""
        return TmySelection({m: self.select_month(history, m, config) for m in range(1, 13)})


def candidate_years(history: pd.DataFrame, config: TmyConfig) -> dict[int, list[int]]:
    """For each calendar month 1-12, the sorted years that are candidates for it.

    A year is a candidate for month ``m`` when it has at least one eligible day in ``m``
    (all daily indices present, month not excluded); this is the same rule
    :meth:`Tmy3Method.select_month` selects from.
    """
    sub = Tmy3Method._eligible(history, config)
    return {m: sorted({int(y) for y in sub.index[sub.index.month == m].year}) for m in range(1, 13)}
