"""Canned 3-hour example shared by the golden test and the golden generator."""

import numpy as np
import pandas as pd

from meteoman.core import variables as v
from meteoman.core.model import Flag, HourlyData, Site
from meteoman.epw import DataPeriod, GroundTemperatureLayer, from_hourly

SITE = Site(
    lat=41.9,
    lon=-87.9,
    elevation_m=201.5,
    tz_offset_h=-6.0,
    name="Chicago Ohare",
    country="USA",
    wmo_id="725300",
)
COMMENTS = (
    "Source: NOAA GHCNh; NASA POWER. Contains modified Copernicus data",
    "Hand-made 3 row example, not a real year",
)


def canned_hourly() -> HourlyData:
    """2023-01-01 hours 1-3 local standard time (UTC-6): interval ends 07:00-09:00 UTC."""
    idx = pd.DatetimeIndex(["2023-01-01 07:00", "2023-01-01 08:00", "2023-01-01 09:00"], tz="UTC")
    h = HourlyData.empty(idx)
    cols = {
        v.DRY_BULB: [-5.04, -5.56, -6.0],
        v.DEW_POINT: [-8.0, -8.26, -9.0],
        v.REL_HUMIDITY: [78.4, 79.6, 75.5],
        v.PRESSURE: [99120.4, 99100.6, 99080.0],
        v.WIND_DIR: [270.4, 0.0, 315.0],
        v.WIND_SPEED: [3.04, 0.0, 5.16],
        v.TOTAL_SKY: [10.0, 10.0, 5.0],
        v.OPAQUE_SKY: [10.0, 10.0, 5.0],
        v.PRECIP: [0.0, 0.2, np.nan],
        v.GHI: [0.0, 0.0, 0.0],
        v.DNI: [0.0, 0.0, 0.0],
        v.DHI: [0.0, 0.0, 0.0],
    }
    for name, values in cols.items():
        h.values[name] = values
        h.flags[name] = np.array(
            [Flag.OBSERVED, Flag.INTERPOLATED, Flag.FILLED_REANALYSIS], dtype=np.uint8
        )
    h.flags[v.REL_HUMIDITY] = np.array([Flag.DERIVED] * 3, dtype=np.uint8)
    h.flags[v.GHI] = np.array([Flag.SOURCE_GRIDDED] * 3, dtype=np.uint8)
    h.flags[v.DNI] = np.array([Flag.MODELLED] * 3, dtype=np.uint8)
    h.flags[v.DHI] = np.array([Flag.DERIVED] * 3, dtype=np.uint8)
    h.flags[v.PRECIP] = np.array([Flag.OBSERVED, Flag.OBSERVED, Flag.MISSING], dtype=np.uint8)
    return h


def canned_epw():
    ground = [
        GroundTemperatureLayer(0.5, 1.4, 1800.0, 1200.0, tuple(range(1, 13))),
        GroundTemperatureLayer(2.0, 1.4, 1800.0, 1200.0, tuple(x + 0.5 for x in range(1, 13))),
    ]
    return from_hourly(
        SITE,
        canned_hourly(),
        COMMENTS,
        data_periods=[DataPeriod((1, 1), (1, 1), "Sunday")],
        leap=False,
        ground_temperatures=ground,
    )
