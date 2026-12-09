"""Solar and sky utilities (PLAN T9, D12-D14, section 3.5).

* ``position``: interval-midpoint solar position, extraterrestrial radiation, sun-up fraction.
* ``split``: GHI closure check, DIRINT/Erbs decomposition, night zeroing.
* ``illuminance``: Perez (1990) luminous efficacy and zenith luminance.
* ``clearsky``: Ineichen clear sky (pvlib) for QC limits and synthetic test days.
* ``sky``: oktas to tenths and horizontal infrared (Clark and Allen).
"""

from meteoman.solar.clearsky import clear_sky
from meteoman.solar.illuminance import perez_illuminance
from meteoman.solar.position import interval_sun, solar_noon_lst_hour, solar_position
from meteoman.solar.sky import horizontal_ir, oktas_to_tenths, sky_emissivity
from meteoman.solar.split import SplitResult, closure_ok, decompose, split_irradiance

__all__ = [
    "SplitResult",
    "clear_sky",
    "closure_ok",
    "decompose",
    "horizontal_ir",
    "interval_sun",
    "oktas_to_tenths",
    "perez_illuminance",
    "sky_emissivity",
    "solar_noon_lst_hour",
    "solar_position",
    "split_irradiance",
]
