"""Hand-written design days used by the DDY tests (illustrative values, Chicago-like site)."""

from __future__ import annotations

from meteoman.core.model import Site
from meteoman.ddy.model import DdyFile, DesignDay

SITE = Site(
    lat=41.98,
    lon=-87.92,
    elevation_m=201.8,
    tz_offset_h=-6.0,
    name="Chicago Ohare Intl Ap",
    country="USA",
    station_id="725300",
)

COOLING_DB = DesignDay(
    month=7,
    kind="Cooling",
    metric="DB",
    percentile=0.4,
    max_db_c=33.3,
    daily_range_k=10.2,
    pressure_pa=98900.0,
    wind_speed_ms=4.6,
    wind_dir_deg=230.0,
    wet_bulb_c=23.8,
)
COOLING_ENTHALPY = DesignDay(
    month=7,
    kind="Cooling",
    metric="Enthalpy",
    percentile=0.4,
    max_db_c=30.5,
    daily_range_k=9.1,
    pressure_pa=98900.0,
    wind_speed_ms=3.9,
    wind_dir_deg=210.0,
    enthalpy_j_kg=78500.0,
)
# Heating days: Max DB = T_p + range (D24), so the day's minimum is T_p (-20.6 / -22.1).
HEATING_DB = DesignDay(
    month=1,
    kind="Heating",
    metric="DB",
    percentile=99.6,
    max_db_c=-12.2,  # -20.6 + 8.4
    daily_range_k=8.4,
    pressure_pa=98900.0,
    wind_speed_ms=4.1,
    wind_dir_deg=270.0,
    wet_bulb_c=-13.5,
)
HEATING_ENTHALPY = DesignDay(
    month=1,
    kind="Heating",
    metric="Enthalpy",
    percentile=99.6,
    max_db_c=-13.7,  # -22.1 + 8.4
    daily_range_k=8.4,
    pressure_pa=98900.0,
    wind_speed_ms=4.3,
    wind_dir_deg=280.0,
    enthalpy_j_kg=-9650.0,
)

ALL_DAYS = (COOLING_DB, COOLING_ENTHALPY, HEATING_DB, HEATING_ENTHALPY)
GOLDEN_FILE = DdyFile(SITE, ALL_DAYS)
