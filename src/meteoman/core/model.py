"""Core data model: provenance flags, site and hourly data (PLAN §1, D3, D5)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

import numpy as np
import pandas as pd

from meteoman.core import variables as v
from meteoman.timegrid import to_lst


class Flag(IntEnum):
    """Per-value provenance code, stored as uint8 in ``HourlyData.flags``."""

    OBSERVED = 0
    INTERPOLATED = 1
    FILLED_REANALYSIS = 2
    MODELLED = 3  # e.g. GHI decomposition
    DERIVED = 4
    SOURCE_GRIDDED = 5
    MISSING = 9


@dataclass(frozen=True)
class Site:
    lat: float
    lon: float
    elevation_m: float
    tz_offset_h: float  # standard time, no DST; may be fractional
    name: str
    country: str | None = None
    station_id: str | None = None
    wmo_id: str | None = None


def _check_utc_index(index: pd.Index) -> None:
    if not isinstance(index, pd.DatetimeIndex) or index.tz is None:
        raise ValueError("index must be a tz-aware DatetimeIndex")
    if str(index.tz) != "UTC":
        raise ValueError(f"index must be in UTC, got {index.tz}")


@dataclass
class HourlyData:
    """Hourly values on the site's LST grid plus per-value provenance.

    ``values`` is indexed by the tz-aware UTC instants of hour-interval ENDS (D3).
    ``flags`` and ``qc_failed`` have the same index and columns.
    """

    values: pd.DataFrame
    flags: pd.DataFrame  # uint8 Flag codes
    sources: dict[str, str]  # column -> source name of the majority of values
    qc_failed: pd.DataFrame  # bool: value failed QC before filling

    def __post_init__(self) -> None:
        _check_utc_index(self.values.index)
        for name, frame in (("flags", self.flags), ("qc_failed", self.qc_failed)):
            if not frame.index.equals(self.values.index) or not frame.columns.equals(
                self.values.columns
            ):
                raise ValueError(f"{name} must have the same index and columns as values")

    @classmethod
    def empty(cls, grid: pd.DatetimeIndex, columns: tuple[str, ...] | None = None) -> HourlyData:
        """All values NaN, flagged MISSING, QC-clean, on ``grid`` (UTC interval ends)."""
        _check_utc_index(grid)
        cols = list(v.ALL_VARIABLES if columns is None else columns)
        shape = (len(grid), len(cols))
        return cls(
            values=pd.DataFrame(np.full(shape, np.nan), index=grid, columns=cols),
            flags=pd.DataFrame(
                np.full(shape, Flag.MISSING, dtype=np.uint8), index=grid, columns=cols
            ),
            sources={},
            qc_failed=pd.DataFrame(np.zeros(shape, dtype=bool), index=grid, columns=cols),
        )

    def fill_counts(self, tz_offset_h: float) -> pd.DataFrame:
        """Count values per variable x (year, month) x flag.

        A value belongs to the (year, month) of the hour it covers, in local standard time:
        the interval END shifted by ``tz_offset_h`` and back one hour, so hour 24 of the last
        day of a month counts in that month (EPW convention). ``tz_offset_h`` is required
        (pass the site's offset; 0.0 gives UTC months).

        Returns a long DataFrame with columns ``variable, year, month, flag, count`` (flag is the
        integer code), sorted by those keys and containing only combinations that occur.
        """
        cols = ["variable", "year", "month", "flag", "count"]
        if self.flags.shape[1] == 0 or len(self.flags) == 0:
            return pd.DataFrame({c: pd.Series(dtype="int64") for c in cols}).astype(
                {"variable": object}
            )
        local = to_lst(self.flags.index, tz_offset_h) - pd.Timedelta(hours=1)
        long = pd.DataFrame(
            {
                "year": np.repeat(local.year.to_numpy(), self.flags.shape[1]),
                "month": np.repeat(local.month.to_numpy(), self.flags.shape[1]),
                "variable": np.tile(self.flags.columns.to_numpy(dtype=object), len(self.flags)),
                "flag": self.flags.to_numpy().ravel().astype("int64"),
            }
        )
        out = (
            long.groupby(["variable", "year", "month", "flag"], sort=True)
            .size()
            .rename("count")
            .reset_index()
        )
        out["year"] = out["year"].astype("int64")
        out["month"] = out["month"].astype("int64")
        return out[cols]
