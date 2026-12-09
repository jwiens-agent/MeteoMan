"""Typical-year detection (SPEC §4.5 D1 / AC6, PLAN T6).

A typical-meteorological-year file (TMY, TMYx, IWEC, CWEC ...) is not a record of real weather,
so extreme design values taken from it understate real extremes. Two independent signs:

1. ``name``: the COMMENTS 1/2 text or a data-period name contains ``TMY``, ``TMYx``, ``TMY3``,
   ``IWEC``, ``CWEC``, ``TRY`` (as a word, upper case) or ``typical`` (any case).
2. ``month_years``: the months come from different years. A real year (or a run of real
   consecutive years) has each month follow the previous one; a typical year is assembled
   from months of different years, so the year changes somewhere other than December to
   January, or goes backwards.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from meteoman.epw import fields as f
from meteoman.epw.model import EpwFile

_ACRONYM = re.compile(r"(?<![A-Za-z])(?:TMY[0-9x]*|IWEC[0-9]*|CWEC[0-9]*|TRY)(?![A-Za-z])")
_WORD = re.compile(r"typical", re.IGNORECASE)

REASON_NAME = "name"
REASON_MONTH_YEARS = "month_years"


@dataclass(frozen=True)
class TypicalVerdict:
    """``reasons`` holds human-readable sentences; ``codes`` the matching stable identifiers."""

    is_typical: bool
    reasons: tuple[str, ...] = ()
    codes: tuple[str, ...] = ()


def _name_match(epw: EpwFile) -> str | None:
    texts = [
        # Real TMYx files name the product only here ("SRC-TMYx").
        ("LOCATION source", epw.header.location.source),
        ("COMMENTS 1", epw.header.comments_1),
        ("COMMENTS 2", epw.header.comments_2),
        *[(f"data period name {p.name!r}", p.name) for p in epw.header.data_periods],
    ]
    for where, text in texts:
        m = _ACRONYM.search(text) or _WORD.search(text)
        if m:
            return f"{where} mentions {m.group(0)!r}, the name of a typical-year product"
    return None


def _month_years(epw: EpwFile) -> str | None:
    year = epw.data[f.YEAR].to_numpy(dtype=np.int64)
    month = epw.data[f.MONTH].to_numpy(dtype=np.int64)
    ordinal = year * 12 + month
    change = np.flatnonzero(np.diff(ordinal) != 0)
    for i in change:
        step = int(ordinal[i + 1] - ordinal[i])
        same_year = year[i] == year[i + 1]
        if step == 1 or (step > 1 and same_year):  # consecutive months, or a gap inside a year
            continue
        return (
            f"the months come from different years: {int(month[i])}/{int(year[i])} is followed "
            f"by {int(month[i + 1])}/{int(year[i + 1])}"
        )
    return None


def detect_typical(epw: EpwFile) -> TypicalVerdict:
    """Decide whether ``epw`` is a typical (not real, single-period) year; give the reasons."""
    found = [(REASON_NAME, _name_match(epw)), (REASON_MONTH_YEARS, _month_years(epw))]
    hits = [(c, r) for c, r in found if r]
    return TypicalVerdict(
        is_typical=bool(hits),
        reasons=tuple(r for _, r in hits),
        codes=tuple(c for c, _ in hits),
    )
