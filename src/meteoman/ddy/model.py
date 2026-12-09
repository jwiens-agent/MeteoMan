"""DDY data model: ``SizingPeriod:DesignDay`` values and the file that holds them (PLAN §3.7).

A :class:`DesignDay` stores the *EnergyPlus-ready* values for one design day. The statistics that
produce them (percentiles, coincident means, daily ranges) arrive with T23/T24; the heating-day
construction (D24: Max DB = T_p + range, so the day's minimum is the percentile value) is done by
the caller. The model only has to be able to express the result, including a non-zero daily range
for heating days.
"""

from __future__ import annotations

import calendar
import math
import re
from dataclasses import dataclass
from typing import Literal

from meteoman.core.model import Site
from meteoman.psychro import w_from_t_h

Kind = Literal["Cooling", "Heating"]
Metric = Literal["DB", "Enthalpy"]

#: Representative day of the month for design days (spec D5).
DESIGN_DAY_OF_MONTH = 21
#: Sky clearness used for cooling days unless the caller overrides it (spec D4).
DEFAULT_COOLING_CLEARNESS = 1.0
#: Heating days get no solar (spec D4).
HEATING_CLEARNESS = 0.0

DAY_TYPE: dict[str, str] = {"Cooling": "SummerDesignDay", "Heating": "WinterDesignDay"}
HUMIDITY_TYPE: dict[str, str] = {"DB": "WetBulb", "Enthalpy": "Enthalpy"}
#: Coincident-value label in the object name: the DB day carries MCWB, the enthalpy day MCDB.
COINCIDENT_LABEL: dict[str, str] = {"DB": "MCWB", "Enthalpy": "MCDB"}
MONTH_ABBR: tuple[str, ...] = tuple(calendar.month_abbr[1:])

# Limits from the IDD object (EnergyPlus 26.2).
_MAX_DB_RANGE = (-90.0, 70.0)
_PRESSURE_RANGE = (31000.0, 120000.0)
_WIND_SPEED_RANGE = (0.0, 40.0)
_WIND_DIR_RANGE = (0.0, 360.0)
_CLEARNESS_RANGE = (0.0, 1.2)
_ELEVATION_MIN = -300.0
_ELEVATION_MAX_EXCLUSIVE = 8900.0  # the IDD maximum is exclusive
#: EnergyPlus 26.2 WeatherManager rejects ``Enthalpy`` outside this range (J/kg).
ENTHALPY_RANGE_J_KG = (0.0, 130000.0)
#: IDD range of *Humidity Ratio at Maximum Dry-Bulb* (kgWater/kgDryAir).
HUMIDITY_RATIO_RANGE = (0.0, 0.03)


def sanitise_name(text: str) -> str:
    """Remove characters that would end a field or the object (``, ; !``) and line breaks."""
    text = re.sub(r"[,;!\r\n\t]+", " ", str(text))
    return re.sub(r" {2,}", " ", text).strip()


def format_percentile(p: float) -> str:
    """0.4 -> ``0.4``, 1.0 -> ``1``, 99.6 -> ``99.6``."""
    return f"{p:g}"


def design_day_name(month: int, kind: str, metric: str, percentile: float) -> str:
    """``MeteoMan {Mon} {Cooling|Heating} {DB|Enthalpy} {p}% {MCWB|MCDB}`` (PLAN §3.7)."""
    return (
        f"MeteoMan {MONTH_ABBR[month - 1]} {kind} {metric} "
        f"{format_percentile(percentile)}% {COINCIDENT_LABEL[metric]}"
    )


def _check_range(label: str, value: float, bounds: tuple[float, float]) -> None:
    if not math.isfinite(value) or not bounds[0] <= value <= bounds[1]:
        raise ValueError(f"{label} must be within {bounds[0]}..{bounds[1]}, got {value}")


@dataclass(frozen=True)
class DesignDay:
    """One ``SizingPeriod:DesignDay``.

    ``max_db_c`` is the value written to *Maximum Dry-Bulb Temperature*. For cooling days it is
    the design dry-bulb (DB day) or MCDB (enthalpy day). For heating days the caller passes
    ``T_p + daily_range_k`` (or ``MCDB + range``) so that the coldest hour is the design value.
    ``daily_range_k`` is written for both kinds; heating days use the month's typical range
    (owner decision, spec D3), not zero.

    A ``"DB"`` day needs ``wet_bulb_c``; an ``"Enthalpy"`` day needs ``enthalpy_j_kg``. The other
    humidity value must be ``None`` and is written blank. ``sky_clearness`` defaults to 1.0 for
    cooling and 0 for heating; heating days reject any non-zero value (spec D4).

    Enthalpy encoding (owner decision): EnergyPlus accepts ``Enthalpy`` only within
    :data:`ENTHALPY_RANGE_J_KG`. An enthalpy outside it is written as a ``HumidityRatio`` day
    (``humidity_ratio``, from ``max_db_c`` and the enthalpy; the relation is pressure
    independent). A ratio outside :data:`HUMIDITY_RATIO_RANGE` raises ``ValueError``; nothing
    is clamped.
    """

    month: int
    kind: Kind
    metric: Metric
    percentile: float
    max_db_c: float
    daily_range_k: float
    pressure_pa: float
    wind_speed_ms: float
    wind_dir_deg: float
    wet_bulb_c: float | None = None
    enthalpy_j_kg: float | None = None
    sky_clearness: float | None = None
    day_of_month: int = DESIGN_DAY_OF_MONTH

    def __post_init__(self) -> None:
        if self.kind not in DAY_TYPE:
            raise ValueError(f"kind must be 'Cooling' or 'Heating', got {self.kind!r}")
        if self.metric not in HUMIDITY_TYPE:
            raise ValueError(f"metric must be 'DB' or 'Enthalpy', got {self.metric!r}")
        if not 1 <= self.month <= 12:
            raise ValueError(f"month must be 1..12, got {self.month}")
        if not 1 <= self.day_of_month <= calendar.monthrange(2001, self.month)[1]:
            raise ValueError(f"day_of_month {self.day_of_month} invalid for month {self.month}")
        if not 0 < self.percentile < 100:
            raise ValueError(f"percentile must be within 0..100 exclusive, got {self.percentile}")
        _check_range("max_db_c", self.max_db_c, _MAX_DB_RANGE)
        if not math.isfinite(self.daily_range_k) or self.daily_range_k < 0:
            raise ValueError(f"daily_range_k must be >= 0, got {self.daily_range_k}")
        _check_range("pressure_pa", self.pressure_pa, _PRESSURE_RANGE)
        _check_range("wind_speed_ms", self.wind_speed_ms, _WIND_SPEED_RANGE)
        _check_range("wind_dir_deg", self.wind_dir_deg, _WIND_DIR_RANGE)
        if self.metric == "DB":
            if self.wet_bulb_c is None or self.enthalpy_j_kg is not None:
                raise ValueError("a DB design day needs wet_bulb_c and no enthalpy_j_kg")
            if not math.isfinite(self.wet_bulb_c):
                raise ValueError("wet_bulb_c must be finite")
        else:
            if self.enthalpy_j_kg is None or self.wet_bulb_c is not None:
                raise ValueError("an Enthalpy design day needs enthalpy_j_kg and no wet_bulb_c")
            if not math.isfinite(self.enthalpy_j_kg):  # may be negative on cold winter days
                raise ValueError("enthalpy_j_kg must be finite")
        if self.sky_clearness is None:
            default = DEFAULT_COOLING_CLEARNESS if self.kind == "Cooling" else HEATING_CLEARNESS
            object.__setattr__(self, "sky_clearness", default)
        _check_range("sky_clearness", self.sky_clearness, _CLEARNESS_RANGE)  # type: ignore[arg-type]
        if self.kind == "Heating" and self.sky_clearness != HEATING_CLEARNESS:
            raise ValueError(f"heating days must have sky_clearness 0.0, got {self.sky_clearness}")
        if self.reencoded_as_humidity_ratio:
            ratio = self.humidity_ratio
            _check_range("humidity ratio from enthalpy", ratio, HUMIDITY_RATIO_RANGE)  # type: ignore[arg-type]

    @property
    def name(self) -> str:
        return design_day_name(self.month, self.kind, self.metric, self.percentile)

    @property
    def day_type(self) -> str:
        return DAY_TYPE[self.kind]

    @property
    def reencoded_as_humidity_ratio(self) -> bool:
        """True for an enthalpy day whose enthalpy EnergyPlus would reject."""
        h = self.enthalpy_j_kg
        return h is not None and not ENTHALPY_RANGE_J_KG[0] <= h <= ENTHALPY_RANGE_J_KG[1]

    @property
    def humidity_ratio(self) -> float | None:
        """W (kg/kg) at ``max_db_c`` for a re-encoded day, else ``None``."""
        if not self.reencoded_as_humidity_ratio:
            return None
        return float(w_from_t_h(self.max_db_c, self.enthalpy_j_kg))

    @property
    def humidity_type(self) -> str:
        return "HumidityRatio" if self.reencoded_as_humidity_ratio else HUMIDITY_TYPE[self.metric]


@dataclass(frozen=True)
class DdyFile:
    """``Site:Location`` plus design days. Design-day names must be unique (EnergyPlus rule)."""

    site: Site
    design_days: tuple[DesignDay, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "design_days", tuple(self.design_days))
        names = [d.name for d in self.design_days]
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            raise ValueError(f"duplicate design day names: {dupes}")
        _check_range("site latitude", self.site.lat, (-90.0, 90.0))
        _check_range("site longitude", self.site.lon, (-180.0, 180.0))
        _check_range("site time zone", self.site.tz_offset_h, (-12.0, 14.0))
        elev = self.site.elevation_m
        if not math.isfinite(elev) or not _ELEVATION_MIN <= elev < _ELEVATION_MAX_EXCLUSIVE:
            raise ValueError(
                f"site elevation must be within {_ELEVATION_MIN}..<{_ELEVATION_MAX_EXCLUSIVE}, "
                f"got {elev}"
            )
        if not sanitise_name(self.site.name):
            raise ValueError(f"site name {self.site.name!r} is empty after sanitising")
