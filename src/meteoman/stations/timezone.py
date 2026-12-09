"""Standard-time offset of a lat/lon (PLAN D21).

``timezonefinder`` gives the IANA zone, ``zoneinfo`` the offsets. The standard offset is the
smaller of the January and July UTC offsets: that is ``utcoffset - dst`` for the date with
``dst == 0`` (D21), and it also copes with zones whose tzdata uses negative DST (Europe/Dublin).
Points outside every zone (open ocean) fall back to ``round(lon / 15)`` with a warning.
"""

from __future__ import annotations

import warnings
from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from timezonefinder import TimezoneFinder

_JAN = datetime(2024, 1, 15, 12)
_JUL = datetime(2024, 7, 15, 12)


class OceanTimeZoneWarning(UserWarning):
    """No time zone covers the point; the nominal ``round(lon / 15)`` offset is used."""


@lru_cache(maxsize=1)
def _finder() -> TimezoneFinder:
    return TimezoneFinder()


def _check_coords(lat: float, lon: float) -> None:
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise ValueError(f"lat/lon out of range: {lat}, {lon}")


def zone_name(lat: float, lon: float) -> str | None:
    """IANA zone name on land, or ``None`` for ocean (``timezone_at`` would return Etc/GMT±N)."""
    _check_coords(lat, lon)
    return _finder().timezone_at_land(lat=lat, lng=lon)


def standard_offset_h(lat: float, lon: float) -> float:
    """Standard-time offset from UTC in hours (no DST); may be fractional (+5.5, +5.75, +9.5)."""
    name = zone_name(lat, lon)
    if name is None:
        warnings.warn(
            f"no time zone at lat={lat}, lon={lon} (ocean?); using round(lon/15) = "
            f"{round(lon / 15)} h",
            OceanTimeZoneWarning,
            stacklevel=2,
        )
        return float(round(lon / 15))
    zone = ZoneInfo(name)
    seconds = [d.replace(tzinfo=zone).utcoffset().total_seconds() for d in (_JAN, _JUL)]
    return min(seconds) / 3600.0
