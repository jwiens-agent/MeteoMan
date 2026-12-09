"""Standard-time offset of a lat/lon (PLAN D21).

``timezonefinder`` gives the IANA zone; the offsets come from the locked ``tzdata`` package
(not the host's zoneinfo), so every machine gives the same answer. The standard offset is the
smaller of the January and July UTC offsets of the current UTC year: that is
``utcoffset - dst`` for the date with ``dst == 0`` (D21), and it also copes with zones whose
tzdata uses negative DST (Europe/Dublin). The current year is used so that zones that changed
their standard time recently (Asuncion, UTC-3 since 2025) are right.
Points outside every zone (open ocean) fall back to ``round(lon / 15)`` with a warning.
"""

from __future__ import annotations

import warnings
from datetime import UTC, datetime
from functools import cache, lru_cache
from importlib import resources
from zoneinfo import ZoneInfo

from timezonefinder import TimezoneFinder


class OceanTimeZoneWarning(UserWarning):
    """No time zone covers the point; the nominal ``round(lon / 15)`` offset is used."""


@lru_cache(maxsize=1)
def _finder() -> TimezoneFinder:
    return TimezoneFinder()


@cache
def _zone(name: str) -> ZoneInfo:
    """Zone from the ``tzdata`` package; ``reset_tzpath`` and the host TZPATH are not used."""
    path = resources.files("tzdata").joinpath("zoneinfo", *name.split("/"))
    with path.open("rb") as fh:
        return ZoneInfo.from_file(fh, key=name)


def _check_coords(lat: float, lon: float) -> None:
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise ValueError(f"lat/lon out of range: {lat}, {lon}")


def zone_name(lat: float, lon: float) -> str | None:
    """IANA zone name on land, or ``None`` for ocean (``timezone_at`` would return Etc/GMT±N)."""
    _check_coords(lat, lon)
    return _finder().timezone_at_land(lat=lat, lng=lon)


def standard_offset_h(lat: float, lon: float, *, year: int | None = None) -> float:
    """Standard-time offset from UTC in hours (no DST); may be fractional (+5.5, +5.75, +9.5).

    ``year`` (default: the current UTC year) picks the January and July dates; it is for tests.
    """
    name = zone_name(lat, lon)
    if name is None:
        warnings.warn(
            f"no time zone at lat={lat}, lon={lon} (ocean?); using round(lon/15) = "
            f"{round(lon / 15)} h",
            OceanTimeZoneWarning,
            stacklevel=2,
        )
        return float(round(lon / 15))
    y = datetime.now(UTC).year if year is None else year
    zone = _zone(name)
    dates = (datetime(y, 1, 15, 12, tzinfo=zone), datetime(y, 7, 15, 12, tzinfo=zone))
    seconds = [d.utcoffset().total_seconds() for d in dates]
    return min(seconds) / 3600.0
