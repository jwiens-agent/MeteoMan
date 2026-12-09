"""The 35 EPW data fields, their missing codes and the flags-field mapping.

Source of the layout: EnergyPlus Auxiliary Programs, "EnergyPlus Weather File (EPW) Data
Dictionary" (data-field section) and "Data Sources/Uncertainty". Field names, units, order and
missing codes below follow those documents. Nothing here is copied from other EPW libraries.

Column names reuse the canonical names of :mod:`meteoman.core.variables` wherever one exists
(units already match EPW, PLAN D4). The remaining EPW fields get the names defined here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from meteoman.core import variables as v
from meteoman.core.model import Flag

# Columns that exist only in the EPW model (no canonical variable).
YEAR = "year"
MONTH = "month"
DAY = "day"
HOUR = "hour"
MINUTE = "minute"
DATA_FLAGS = "data_flags"
PRESENT_WEATHER_OBS = "present_weather_obs"
PRESENT_WEATHER_CODES = "present_weather_codes"
PRECIPITABLE_WATER = "precipitable_water_mm"
AEROSOL_OPTICAL_DEPTH = "aerosol_optical_depth"
DAYS_SINCE_SNOW = "days_since_snow"
ALBEDO = "albedo"
PRECIP_QUANTITY = "liquid_precip_quantity_hr"
# EPW "Liquid Precipitation Depth" is the canonical v.PRECIP column.

Fmt = Literal["int", "f1", "f3", "str"]


@dataclass(frozen=True)
class EpwField:
    number: int  # 1-based position in the data record
    name: str  # EPW field name (data dictionary)
    column: str  # column name in ``EpwFile.data``
    unit: str
    fmt: Fmt
    missing: str  # text written when the value is NaN (PLAN D15)


# Order is the on-disk order. Formats: PLAN T5 "field formats as the EnergyPlus weather
# converter": DB/DP 1 dp, RH, pressure and radiation integers, wind speed 1 dp.
FIELDS: tuple[EpwField, ...] = (
    EpwField(1, "Year", YEAR, "", "int", "9999"),
    EpwField(2, "Month", MONTH, "", "int", "99"),
    EpwField(3, "Day", DAY, "", "int", "99"),
    EpwField(4, "Hour", HOUR, "", "int", "99"),
    EpwField(5, "Minute", MINUTE, "", "int", "99"),
    EpwField(6, "Data Source and Uncertainty Flags", DATA_FLAGS, "", "str", ""),
    EpwField(7, "Dry Bulb Temperature", v.DRY_BULB, "C", "f1", "99.9"),
    EpwField(8, "Dew Point Temperature", v.DEW_POINT, "C", "f1", "99.9"),
    EpwField(9, "Relative Humidity", v.REL_HUMIDITY, "%", "int", "999"),
    EpwField(10, "Atmospheric Station Pressure", v.PRESSURE, "Pa", "int", "999999"),
    EpwField(11, "Extraterrestrial Horizontal Radiation", v.ETR_HORIZ, "Wh/m2", "int", "9999"),
    EpwField(12, "Extraterrestrial Direct Normal Radiation", v.ETR_DNI, "Wh/m2", "int", "9999"),
    EpwField(13, "Horizontal Infrared Radiation Intensity", v.HORIZ_IR, "Wh/m2", "int", "9999"),
    EpwField(14, "Global Horizontal Radiation", v.GHI, "Wh/m2", "int", "9999"),
    EpwField(15, "Direct Normal Radiation", v.DNI, "Wh/m2", "int", "9999"),
    EpwField(16, "Diffuse Horizontal Radiation", v.DHI, "Wh/m2", "int", "9999"),
    EpwField(17, "Global Horizontal Illuminance", v.GH_ILLUM, "lux", "int", "999999"),
    EpwField(18, "Direct Normal Illuminance", v.DN_ILLUM, "lux", "int", "999999"),
    EpwField(19, "Diffuse Horizontal Illuminance", v.DH_ILLUM, "lux", "int", "999999"),
    EpwField(20, "Zenith Luminance", v.ZEN_LUM, "Cd/m2", "int", "9999"),
    EpwField(21, "Wind Direction", v.WIND_DIR, "degrees", "int", "999"),
    EpwField(22, "Wind Speed", v.WIND_SPEED, "m/s", "f1", "999"),
    EpwField(23, "Total Sky Cover", v.TOTAL_SKY, "tenths", "int", "99"),
    EpwField(24, "Opaque Sky Cover", v.OPAQUE_SKY, "tenths", "int", "99"),
    EpwField(25, "Visibility", v.VISIBILITY, "km", "f1", "9999"),
    EpwField(26, "Ceiling Height", v.CEILING, "m", "int", "99999"),
    EpwField(27, "Present Weather Observation", PRESENT_WEATHER_OBS, "", "int", "9"),
    EpwField(28, "Present Weather Codes", PRESENT_WEATHER_CODES, "", "str", "999999999"),
    EpwField(29, "Precipitable Water", PRECIPITABLE_WATER, "mm", "int", "999"),
    EpwField(30, "Aerosol Optical Depth", AEROSOL_OPTICAL_DEPTH, "thousandths", "f3", "0.999"),
    EpwField(31, "Snow Depth", v.SNOW_DEPTH, "cm", "int", "999"),
    EpwField(32, "Days Since Last Snowfall", DAYS_SINCE_SNOW, "days", "int", "99"),
    EpwField(33, "Albedo", ALBEDO, "", "f3", "999"),
    EpwField(34, "Liquid Precipitation Depth", v.PRECIP, "mm", "f1", "999"),
    EpwField(35, "Liquid Precipitation Quantity", PRECIP_QUANTITY, "hr", "int", "99"),
)

COLUMNS: tuple[str, ...] = tuple(f.column for f in FIELDS)
assert len(FIELDS) == 35 and [f.number for f in FIELDS] == list(range(1, 36))

#: Minute field. Hour N is the interval ending at hour N, so minute is 60 (EPW range 1..60).
MINUTE_VALUE = 60

# ---------------------------------------------------------------------------------------------
# Data source and uncertainty flags (field 6)
# ---------------------------------------------------------------------------------------------
# Per the "Data Sources/Uncertainty" section, field 6 is one string of 22 (source, uncertainty)
# character pairs, 44 characters, in a fixed positional order. Extraterrestrial radiation,
# present weather, albedo and liquid precipitation have no pair. Each pair is mapped from the
# MeteoMan ``Flag`` of the value (MeteoMan convention, since the document defines the
# alphabets, not their use for modelled hourly data):
#
#   Flag               meteorological   radiation        illuminance
#   OBSERVED           A7               A5               I7
#   INTERPOLATED       B8               F8               I7
#   FILLED_REANALYSIS  E8               H8               I7
#   MODELLED           E8               H8               I7
#   DERIVED            E8               D6               I7
#   SOURCE_GRIDDED     A8               A7               I7
#   MISSING / NaN      ?9               ?9               ?9
#
# Meteorological source letters: A as received (converted to SI), B linearly interpolated,
# E modelled or estimated (the document explicitly lists RH computed from DB and DP under E).
# Radiation letters: A measured/as received, D derived from the other two elements
# (global = diffuse + direct x cos z), F/H modelled from interpolated/estimated inputs.
# Uncertainty digits follow the document's 7/8/9 scale (meteorological) and its percentage
# bands (radiation: 5 = 9-13 %, 6 = 13-18 %, 7 = 18-25 %, 8 = 25-35 %).
FlagGroup = Literal["met", "rad", "ill"]

_PAIRS: dict[str, dict[int, str]] = {
    "met": {
        Flag.OBSERVED: "A7",
        Flag.INTERPOLATED: "B8",
        Flag.FILLED_REANALYSIS: "E8",
        Flag.MODELLED: "E8",
        Flag.DERIVED: "E8",
        Flag.SOURCE_GRIDDED: "A8",
    },
    "rad": {
        Flag.OBSERVED: "A5",
        Flag.INTERPOLATED: "F8",
        Flag.FILLED_REANALYSIS: "H8",
        Flag.MODELLED: "H8",
        Flag.DERIVED: "D6",
        Flag.SOURCE_GRIDDED: "A7",
    },
    "ill": {
        Flag.OBSERVED: "I7",
        Flag.INTERPOLATED: "I7",
        Flag.FILLED_REANALYSIS: "I7",
        Flag.MODELLED: "I7",
        Flag.DERIVED: "I7",
        Flag.SOURCE_GRIDDED: "I7",
    },
}
MISSING_PAIR = "?9"


def flag_pair(group: FlagGroup, flag: int) -> str:
    """The two-character (source, uncertainty) pair for ``flag`` in ``group``."""
    if flag == Flag.MISSING:
        return MISSING_PAIR
    try:
        return _PAIRS[group][flag]
    except KeyError:
        raise ValueError(f"unknown flag code {flag!r}") from None


#: Positional order of the 22 pairs: (flag group, column that supplies the value and flag).
#: ``None`` = MeteoMan has no column for it (precipitable water, aerosol optical depth, days
#: since last snowfall): always ``?9``.
FLAG_LAYOUT: tuple[tuple[FlagGroup, str | None], ...] = (
    ("met", v.DRY_BULB),
    ("met", v.DEW_POINT),
    ("met", v.REL_HUMIDITY),
    ("met", v.PRESSURE),
    ("rad", v.HORIZ_IR),
    ("rad", v.GHI),
    ("rad", v.DNI),
    ("rad", v.DHI),
    ("ill", v.GH_ILLUM),
    ("ill", v.DN_ILLUM),
    ("ill", v.DH_ILLUM),
    ("ill", v.ZEN_LUM),
    ("met", v.WIND_DIR),
    ("met", v.WIND_SPEED),
    ("met", v.TOTAL_SKY),
    ("met", v.OPAQUE_SKY),
    ("met", v.VISIBILITY),
    ("met", v.CEILING),
    ("met", None),  # precipitable water
    ("met", None),  # aerosol optical depth
    ("met", v.SNOW_DEPTH),
    ("met", None),  # days since last snowfall
)
FLAGS_LENGTH = 2 * len(FLAG_LAYOUT)
assert FLAGS_LENGTH == 44

#: Flags string for a row with no information at all.
ALL_MISSING_FLAGS = MISSING_PAIR * len(FLAG_LAYOUT)
