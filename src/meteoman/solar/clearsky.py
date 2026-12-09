"""Ineichen clear-sky irradiance (pvlib), for QC upper limits and synthetic test days."""

from __future__ import annotations

import numpy as np
import pandas as pd
from pvlib import location

from meteoman.solar.position import SUBSTEPS, subinterval_times

__all__ = ["clear_sky"]


def clear_sky(
    grid: pd.DatetimeIndex,
    lat: float,
    lon: float,
    elevation_m: float = 0.0,
    linke_turbidity: float | None = None,
    substeps: int = SUBSTEPS,
) -> pd.DataFrame:
    """Hour-mean clear-sky ``ghi``, ``dni``, ``dhi`` (W/m2 = Wh/m2 per hour) on ``grid``.

    Ineichen-Perez model; the Linke turbidity comes from pvlib's bundled monthly
    climatology unless ``linke_turbidity`` is given. Values are averaged over
    ``substeps`` sub-interval midpoints of each hour-ending interval.
    """
    site = location.Location(lat, lon, tz="UTC", altitude=elevation_m)
    kwargs = {} if linke_turbidity is None else {"linke_turbidity": linke_turbidity}
    cs = site.get_clearsky(subinterval_times(grid, substeps), model="ineichen", **kwargs)
    n = len(grid)
    out = pd.DataFrame(
        {c: cs[c].to_numpy().reshape(n, substeps).mean(axis=1) for c in ("ghi", "dni", "dhi")},
        index=grid,
    )
    return out.fillna(0.0).clip(lower=0.0).astype(np.float64)
