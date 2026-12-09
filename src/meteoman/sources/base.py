"""Source adapter protocol (PLAN §1). T11-T13 implement it; T2 defines it only."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable

import pandas as pd

from meteoman.core.model import Site


class SourceKind(StrEnum):
    STATION = "station"
    REANALYSIS = "reanalysis"
    SOLAR = "solar"


@dataclass
class SourceData:
    source: str
    frame: pd.DataFrame  # UTC tz-aware index, canonical columns. Interval quantities are
    # labelled with the interval END; instantaneous ones with their instant.
    raw_obs: bool  # True for station reports needing regularisation (obs_time_utc, report_type)
    meta: dict  # urls, dataset id/version, grid point used, retrieved_utc, cache hit


@runtime_checkable
class SourceAdapter(Protocol):
    name: str
    kind: SourceKind
    licence: str
    attribution: str
    citation: str
    variables: frozenset[str]

    def available_years(self, site: Site) -> range | None: ...

    def fetch_year(
        self, site: Site, year: int, variables: frozenset[str]
    ) -> SourceData:  # one UTC year
        ...
