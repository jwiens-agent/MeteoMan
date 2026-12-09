"""Daily indices, empirical CDFs, Finkelstein-Schafer statistic and weighted sum.

Reference: Wilcox & Marion 2008, NREL/TP-581-43156: the FS statistic (eq. 1, p. 11),
the daily indices and weights (Table 2-1, p. 13). The FS statistic is from
Finkelstein & Schafer 1971 as used by Marion & Urban 1995 (TMY2).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd

from meteoman.core import variables as v
from meteoman.timegrid import to_lst
from meteoman.tmy.method import INDEX_NAMES


def daily_indices(values: pd.DataFrame, tz_offset_h: float) -> pd.DataFrame:
    """Daily indices per local standard-time day from hourly values.

    ``values`` has a UTC DatetimeIndex of interval-END instants and the core variable
    columns. The interval ending 00:00 LST is hour 24 of the previous day, so days are
    grouped by ``(lst_index - 1 h).normalize()``, the rule of ``timegrid.epw_fields``.
    Days with fewer than 24 hours are dropped. Returns a frame indexed by naive dates.
    (Wilcox & Marion 2008, Table 2-1, p. 13: the daily indices.)
    """
    lst = values.copy()
    lst.index = to_lst(values.index, tz_offset_h)
    day = (lst.index - pd.Timedelta(hours=1)).normalize()
    g = lst.groupby(day)
    n = g[v.DRY_BULB].count()
    out = pd.DataFrame(
        {
            "db_max": g[v.DRY_BULB].max(),
            "db_min": g[v.DRY_BULB].min(),
            "db_mean": g[v.DRY_BULB].mean(),
            "dp_max": g[v.DEW_POINT].max(),
            "dp_min": g[v.DEW_POINT].min(),
            "dp_mean": g[v.DEW_POINT].mean(),
            "ws_max": g[v.WIND_SPEED].max(),
            "ws_mean": g[v.WIND_SPEED].mean(),
            "ghi": g[v.GHI].sum(min_count=1),
            "dni": g[v.DNI].sum(min_count=1),
        }
    )
    out = out[n == 24]
    out.index.name = "date"
    return out[list(INDEX_NAMES)]


def ecdf(sample: Sequence[float] | np.ndarray, x: float | np.ndarray) -> np.ndarray:
    """Empirical CDF of ``sample`` at ``x``: fraction of sample values <= x."""
    s = np.sort(np.asarray(sample, dtype=float))
    if s.size == 0:
        raise ValueError("empty sample")
    return np.searchsorted(s, np.asarray(x, dtype=float), side="right") / s.size


def fs_statistic(candidate: Sequence[float], long_term: Sequence[float]) -> float:
    """FS = mean over the candidate's days of |CDF_cand(x_i) - CDF_long(x_i)|.

    Finkelstein-Schafer statistic (Wilcox & Marion 2008, eq. 1, p. 11). 0 for
    identical distributions. Distributions with disjoint supports (every candidate
    day below the smallest, or above the largest, long-term value) are defined to
    have FS = 1, the maximum: the literal formula would give (n+1)/2n, (n-1)/2n or
    even 0 there, because the candidate's own CDF steps from 1/n up to 1.
    """
    x = np.asarray(candidate, dtype=float)
    if x.size == 0:
        raise ValueError("empty candidate")
    lt = np.asarray(long_term, dtype=float)
    if lt.size and (x.max() < lt.min() or x.min() > lt.max()):
        return 1.0
    return float(np.mean(np.abs(ecdf(x, x) - ecdf(long_term, x))))


def weighted_sum(fs: Mapping[str, float], weights: Mapping[str, float]) -> float:
    """WS = sum of weight * FS over the daily indices (Wilcox & Marion 2008, Table 2-1, p. 13)."""
    return float(sum(weights[k] * fs[k] for k in INDEX_NAMES))
