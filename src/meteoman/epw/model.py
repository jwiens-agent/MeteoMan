"""EPW data model: header records and the 35-field data table.

Missing values are NaN in memory; the writer turns them into the standard EPW missing codes
(``fields.py``, PLAN D15). Header free text is sanitised on construction of the written line
(see ``writer.sanitise``), not here, so the model keeps what the caller supplied.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field

import pandas as pd

from meteoman.epw import fields as f

WEEKDAYS: tuple[str, ...] = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)


@dataclass(frozen=True)
class EpwLocation:
    """LOCATION record: city, state/province/region, country, source, WMO, lat, lon, tz, elev."""

    city: str
    region: str = "-"
    country: str = "-"
    source: str = "MeteoMan"
    wmo: str = "999999"
    latitude: float = 0.0
    longitude: float = 0.0
    time_zone: float = 0.0  # hours relative to GMT (standard time)
    elevation: float = 0.0  # m


@dataclass(frozen=True)
class GroundTemperatureLayer:
    """One depth of the GROUND TEMPERATURES record (12 monthly means, January first)."""

    depth_m: float
    conductivity: float | None  # W/m-K; None when the file leaves it blank
    density: float | None  # kg/m3
    specific_heat: float | None  # J/kg-K
    monthly_c: tuple[float, ...]

    def __post_init__(self) -> None:
        if len(self.monthly_c) != 12:
            raise ValueError("a ground temperature layer needs 12 monthly values")


@dataclass(frozen=True)
class DataPeriod:
    """One DATA PERIODS entry. Dates are (month, day)."""

    start: tuple[int, int]
    end: tuple[int, int]
    start_weekday: str
    name: str = "Data"
    records_per_hour: int = 1

    def __post_init__(self) -> None:
        if self.start_weekday not in WEEKDAYS:
            raise ValueError(f"bad weekday {self.start_weekday!r}")
        if self.start > self.end:
            raise ValueError("a data period may not cross the year end; split it")

    def n_days(self, leap: bool) -> int:
        """Days covered, in a leap or non-leap calendar (Feb 29 excluded when not leap)."""
        year = 2000 if leap else 2001  # fixed reference calendars
        first = pd.Timestamp(year, *self.start)
        last = pd.Timestamp(year, *self.end)
        return (last - first).days + 1


@dataclass
class EpwHeader:
    location: EpwLocation
    data_periods: list[DataPeriod]
    leap_year_observed: bool = False  # HOLIDAYS/DAYLIGHT SAVINGS first field: Yes/No
    comments_1: str = ""
    comments_2: str = ""
    #: Text after "DESIGN CONDITIONS," and "TYPICAL/EXTREME PERIODS,"; "0" is the valid empty form.
    design_conditions_raw: str = "0"
    typical_extreme_raw: str = "0"
    ground_temperatures: list[GroundTemperatureLayer] = field(default_factory=list)


@dataclass
class EpwFile:
    """A header and one row per hour. ``data`` has exactly ``fields.COLUMNS`` (35 columns)."""

    header: EpwHeader
    data: pd.DataFrame

    def __post_init__(self) -> None:
        if list(self.data.columns) != list(f.COLUMNS):
            raise ValueError("EpwFile.data columns must be exactly fields.COLUMNS, in order")


def weekday_name(year: int, month: int, day: int) -> str:
    """English weekday name (independent of the process locale)."""
    return WEEKDAYS[calendar.weekday(year, month, day)]
