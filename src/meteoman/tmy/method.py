"""Typical-year method interface and configuration (PLAN §3.6, T21)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from meteoman.core.errors import MeteoManError

if TYPE_CHECKING:
    import pandas as pd

    from meteoman.tmy.tmy3 import TmySelection

# Daily index names, in the order of Wilcox & Marion 2008, Table 2 (p. 5).
INDEX_NAMES: tuple[str, ...] = (
    "db_max",
    "db_min",
    "db_mean",
    "dp_max",
    "dp_min",
    "dp_mean",
    "ws_max",
    "ws_mean",
    "ghi",
    "dni",
)

# Default TMY3 weights (Wilcox & Marion 2008, Table 2): sum 1.
DEFAULT_WEIGHTS: Mapping[str, float] = {
    "db_max": 1 / 20,
    "db_min": 1 / 20,
    "db_mean": 2 / 20,
    "dp_max": 1 / 20,
    "dp_min": 1 / 20,
    "dp_mean": 2 / 20,
    "ws_max": 1 / 20,
    "ws_mean": 1 / 20,
    "ghi": 5 / 20,
    "dni": 5 / 20,
}

WEIGHT_SUM_TOLERANCE = 1e-9


class TmyError(MeteoManError):
    """Base class for typical-year selection errors."""


class InvalidTmyConfig(TmyError, ValueError):
    """The TMY configuration (weights etc.) is invalid."""


class InsufficientHistory(TmyError):
    """A calendar month has no usable candidate year."""


@dataclass(frozen=True)
class TmyConfig:
    """Selection settings.

    ``weights``: one non-negative weight per daily index, summing to 1.
    ``excluded_months``: (year, month) pairs that are neither candidates nor part
    of the long-term distribution.
    ``n_candidates``: size of the FS pre-selection (TMY3: 5).
    """

    weights: Mapping[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    excluded_months: frozenset[tuple[int, int]] = frozenset()
    n_candidates: int = 5

    def __post_init__(self) -> None:
        w = dict(self.weights)
        if set(w) != set(INDEX_NAMES):
            missing = sorted(set(INDEX_NAMES) - set(w))
            extra = sorted(set(w) - set(INDEX_NAMES))
            raise InvalidTmyConfig(
                f"weights must name exactly the daily indices; missing={missing} unknown={extra}"
            )
        for k, v in w.items():
            if (
                not isinstance(v, (int, float))
                or isinstance(v, bool)
                or not math.isfinite(v)
                or v < 0
            ):
                raise InvalidTmyConfig(f"weight {k!r} must be a finite number >= 0, got {v!r}")
        total = math.fsum(w.values())
        if abs(total - 1.0) > WEIGHT_SUM_TOLERANCE:
            raise InvalidTmyConfig(f"weights must sum to 1, got {total!r}")
        if self.n_candidates < 1:
            raise InvalidTmyConfig("n_candidates must be >= 1")
        object.__setattr__(self, "weights", w)
        object.__setattr__(self, "excluded_months", frozenset(self.excluded_months))


class TypicalYearMethod(Protocol):
    """A typical-year selection method (ISO 15927-4 can be added later)."""

    def select(self, history: pd.DataFrame, config: TmyConfig) -> TmySelection:
        """Choose one source year per calendar month from daily indices."""
        ...
