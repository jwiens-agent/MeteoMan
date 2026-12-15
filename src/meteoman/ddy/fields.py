"""IDD field tables for ``Site:Location`` and ``SizingPeriod:DesignDay`` (EnergyPlus 26.2).

Written by hand and checked field by field against the vendored extract
``tests/fixtures/ddy/designday_idd_26_2.txt`` (``tests/unit/ddy/test_fields.py``). The reader
(``ddy/reader.py``) validates every field against these tables.

``Site:Location`` has six IDD fields; the sixth, Keep Site Location Information, is optional and
the MeteoMan writer does not emit it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Kind = Literal["alpha", "choice", "integer", "real", "object-list"]


@dataclass(frozen=True)
class FieldSpec:
    key: str  # snake_case key used by the reader and later tasks
    idd_name: str  # the IDD \field name
    units: str | None  # IDD SI units
    kind: Kind
    default: str | float | None
    minimum: float | None
    maximum: float | None
    maximum_exclusive: bool  # IDD "\maximum<": the maximum itself is not allowed
    choices: tuple[str, ...]  # IDD spelling, IDD order
    required: bool


def _f(
    key: str,
    idd_name: str,
    kind: Kind = "real",
    *,
    units: str | None = None,
    default: str | float | None = None,
    minimum: float | None = None,
    maximum: float | None = None,
    maximum_exclusive: bool = False,
    choices: tuple[str, ...] = (),
    required: bool = False,
) -> FieldSpec:
    return FieldSpec(
        key, idd_name, units, kind, default, minimum, maximum, maximum_exclusive, choices, required
    )


_YES_NO = ("Yes", "No")

SITE_LOCATION_FIELDS: tuple[FieldSpec, ...] = (
    _f("name", "Name", "alpha", required=True),
    _f("latitude", "Latitude", units="deg", default=0.0, minimum=-90.0, maximum=90.0),
    _f("longitude", "Longitude", units="deg", default=0.0, minimum=-180.0, maximum=180.0),
    _f("time_zone", "Time Zone", units="hr", default=0.0, minimum=-12.0, maximum=14.0),
    _f(
        "elevation",
        "Elevation",
        units="m",
        default=0.0,
        minimum=-300.0,
        maximum=8900.0,
        maximum_exclusive=True,
    ),
    _f(
        "keep_site_location",
        "Keep Site Location Information",
        "choice",
        default="No",
        choices=_YES_NO,
    ),
)

DESIGN_DAY_FIELDS: tuple[FieldSpec, ...] = (
    _f("name", "Name", "alpha", required=True),
    _f("month", "Month", "integer", minimum=1, maximum=12, required=True),
    _f("day_of_month", "Day of Month", "integer", minimum=1, maximum=31, required=True),
    _f(
        "day_type",
        "Day Type",
        "choice",
        choices=(
            "Sunday",
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
            "Holiday",
            "SummerDesignDay",
            "WinterDesignDay",
            "CustomDay1",
            "CustomDay2",
        ),
        required=True,
    ),
    _f("max_dry_bulb", "Maximum Dry-Bulb Temperature", units="C", minimum=-90, maximum=70),
    _f(
        "dry_bulb_range", "Daily Dry-Bulb Temperature Range", units="deltaC", default=0.0, minimum=0
    ),
    _f(
        "dry_bulb_range_modifier_type",
        "Dry-Bulb Temperature Range Modifier Type",
        "choice",
        default="DefaultMultipliers",
        choices=(
            "MultiplierSchedule",
            "DifferenceSchedule",
            "TemperatureProfileSchedule",
            "DefaultMultipliers",
        ),
    ),
    _f(
        "dry_bulb_range_modifier_schedule",
        "Dry-Bulb Temperature Range Modifier Day Schedule Name",
        "object-list",
    ),
    _f(
        "humidity_condition_type",
        "Humidity Condition Type",
        "choice",
        default="WetBulb",
        choices=(
            "WetBulb",
            "DewPoint",
            "HumidityRatio",
            "Enthalpy",
            "RelativeHumiditySchedule",
            "WetBulbProfileMultiplierSchedule",
            "WetBulbProfileDifferenceSchedule",
            "WetBulbProfileDefaultMultipliers",
        ),
    ),
    _f("wet_bulb_or_dew_point", "Wetbulb or DewPoint at Maximum Dry-Bulb", units="C"),
    _f("humidity_condition_schedule", "Humidity Condition Day Schedule Name", "object-list"),
    _f(
        "humidity_ratio",
        "Humidity Ratio at Maximum Dry-Bulb",
        units="kgWater/kgDryAir",
    ),
    _f("enthalpy", "Enthalpy at Maximum Dry-Bulb", units="J/kg"),
    _f("wet_bulb_range", "Daily Wet-Bulb Temperature Range", units="deltaC"),
    _f("pressure", "Barometric Pressure", units="Pa", minimum=31000, maximum=120000),
    _f("wind_speed", "Wind Speed", units="m/s", minimum=0, maximum=40, required=True),
    _f("wind_direction", "Wind Direction", units="deg", minimum=0, maximum=360, required=True),
    _f("rain", "Rain Indicator", "choice", default="No", choices=_YES_NO),
    _f("snow", "Snow Indicator", "choice", default="No", choices=_YES_NO),
    _f(
        "daylight_saving",
        "Daylight Saving Time Indicator",
        "choice",
        default="No",
        choices=_YES_NO,
    ),
    _f(
        "solar_model",
        "Solar Model Indicator",
        "choice",
        default="ASHRAEClearSky",
        choices=("ASHRAEClearSky", "ZhangHuang", "Schedule", "ASHRAETau", "ASHRAETau2017"),
    ),
    _f("beam_solar_schedule", "Beam Solar Day Schedule Name", "object-list"),
    _f("diffuse_solar_schedule", "Diffuse Solar Day Schedule Name", "object-list"),
    _f(
        "taub",
        "ASHRAE Clear Sky Optical Depth for Beam Irradiance (taub)",
        units="dimensionless",
        default=0.0,
        minimum=0,
        maximum=1.2,
    ),
    _f(
        "taud",
        "ASHRAE Clear Sky Optical Depth for Diffuse Irradiance (taud)",
        units="dimensionless",
        default=0.0,
        minimum=0,
        maximum=3,
    ),
    _f("sky_clearness", "Sky Clearness", default=0.0, minimum=0.0, maximum=1.2),
    _f("max_warmup_days", "Maximum Number Warmup Days", "integer"),
    _f(
        "begin_environment_reset_mode",
        "Begin Environment Reset Mode",
        "choice",
        default="FullResetAtBeginEnvironment",
        choices=("FullResetAtBeginEnvironment", "SuppressAllBeginEnvironmentResets"),
    ),
)

SITE_LOCATION_TYPE = "Site:Location"
DESIGN_DAY_TYPE = "SizingPeriod:DesignDay"
