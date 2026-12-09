"""EPW to pipeline types: ``to_hourly(epw) -> (Site, HourlyData)`` (PLAN T6).

The inverse of :func:`meteoman.epw.build.from_hourly`. Row ``(year, month, day, hour)`` is the
interval ending at that local standard hour (PLAN D3), so its UTC interval end is the local
midnight plus ``hour`` hours minus the time-zone offset.

Provenance flags are recovered from field 6 where the file uses MeteoMan's own pairs (see
``fields.py``; several MeteoMan flags share a pair, so the first listed wins: ``E8`` reads as
``FILLED_REANALYSIS``). For a third party's flags the source letter decides: ``A`` observed,
``B`` or ``F`` interpolated, ``D`` derived, anything else modelled. A NaN value is always
``MISSING``. Columns with no flag pair (extraterrestrial radiation, precipitation) read as
``OBSERVED`` when present.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.epw import fields as f
from meteoman.epw.model import EpwFile

_GROUPS: tuple[f.FlagGroup, ...] = ("met", "rad", "ill")


def _reverse_pairs() -> dict[str, dict[str, Flag]]:
    out: dict[str, dict[str, Flag]] = {g: {} for g in _GROUPS}
    for group in _GROUPS:
        for flag in Flag:
            if flag != Flag.MISSING:
                out[group].setdefault(f.flag_pair(group, int(flag)), flag)
    return out


_LETTER = {"A": Flag.OBSERVED, "B": Flag.INTERPOLATED, "F": Flag.INTERPOLATED, "D": Flag.DERIVED}


def _flag_for_pair(group: str, pair: str, table: dict[str, dict[str, Flag]]) -> Flag:
    known = table[group].get(pair)
    if known is not None:
        return known
    return _LETTER.get(pair[:1].upper(), Flag.MODELLED)


def _utc_index(epw: EpwFile) -> pd.DatetimeIndex:
    d = epw.data
    try:
        midnight = pd.to_datetime(
            pd.DataFrame({"year": d[f.YEAR], "month": d[f.MONTH], "day": d[f.DAY]})
        )
    except (ValueError, pd.errors.OutOfBoundsDatetime) as exc:
        raise ValueError(f"cannot build timestamps from the year/month/day columns: {exc}") from exc
    end = midnight + pd.to_timedelta(d[f.HOUR].to_numpy(dtype=float), unit="h")
    end = end - pd.Timedelta(hours=epw.header.location.time_zone)
    return pd.DatetimeIndex(end.to_numpy()).tz_localize("UTC")


def to_hourly(epw: EpwFile) -> tuple[Site, HourlyData]:
    """The site and hourly values (canonical columns, UTC interval ends) held by ``epw``."""
    loc = epw.header.location
    site = Site(
        lat=loc.latitude,
        lon=loc.longitude,
        elevation_m=loc.elevation,
        tz_offset_h=loc.time_zone,
        name=loc.city,
        country=None if loc.country in ("", "-") else loc.country,
        station_id=None,
        wmo_id=None if loc.wmo in ("", "999999") else loc.wmo,
    )
    index = _utc_index(epw)
    columns = tuple(c for c in f.COLUMNS if c in v.ALL_VARIABLES)
    hourly = HourlyData.empty(index, columns)
    table = _reverse_pairs()
    n = len(index)

    flag_strings = epw.data[f.DATA_FLAGS].astype(str).tolist()
    pair_group = {col: (g, k) for k, (g, col) in enumerate(f.FLAG_LAYOUT) if col is not None}
    for col in columns:
        values = epw.data[col].to_numpy(dtype=float)
        hourly.values[col] = values
        codes = np.full(n, Flag.MISSING, dtype=np.uint8)
        present = ~np.isnan(values)
        if col in pair_group:
            group, k = pair_group[col]
            for i in np.flatnonzero(present):
                s = flag_strings[i]
                pair = s[2 * k : 2 * k + 2] if len(s) >= f.FLAGS_LENGTH else ""
                codes[i] = _flag_for_pair(group, pair, table)
        else:
            codes[present] = Flag.OBSERVED
        hourly.flags[col] = codes
    return site, hourly
