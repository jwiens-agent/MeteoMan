"""GHI closure check, decomposition and night zeroing (PLAN D12, section 3.5, P7).

GHI is the master value. For each interval:

* sun below the horizon for the whole interval -> GHI = DNI = DHI = 0 (model ``night``);
* GHI missing -> everything stays NaN (model ``missing``);
* DNI and DHI both present and, for midpoint zenith < 85 degrees,
  ``|GHI - (DNI cos z + DHI)| <= max(5 % of GHI, 10 Wh/m2)`` -> kept (model ``kept``);
* otherwise DNI and DHI are recomputed from GHI with pvlib DIRINT (model ``dirint``),
  or Erbs where DIRINT gives no value (model ``erbs``), and flagged ``MODELLED``.

After a decomposition DHI is ``GHI - DNI cos z`` (so closure is exact), DNI is
limited to ``[0, I0]`` and to ``GHI / cos z``, and an interval whose midpoint sun is
at or below the horizon (but with sun up for part of the hour) is all diffuse.
Wh/m2 over an hour equal mean W/m2, so pvlib is called without unit conversion.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from pvlib import atmosphere, irradiance

from meteoman.solar.position import interval_sun

__all__ = [
    "CLOSURE_ABS_WH_M2",
    "CLOSURE_REL",
    "CLOSURE_ZENITH_MAX",
    "SplitResult",
    "closure_ok",
    "decompose",
    "split_irradiance",
]

CLOSURE_ZENITH_MAX = 85.0
CLOSURE_REL = 0.05
CLOSURE_ABS_WH_M2 = 10.0


def closure_ok(ghi, dni, dhi, zenith_deg) -> pd.Series:
    """True where ``|GHI - (DNI cos z + DHI)| <= max(5 % GHI, 10 Wh/m2)``.

    Only intervals with ``zenith < 85`` are checked; others are True. Any NaN in
    GHI, DNI or DHI (at a checked interval) gives False.
    """
    g = pd.Series(ghi, dtype=float)
    d_n = pd.Series(dni, dtype=float).reindex(g.index) if isinstance(dni, pd.Series) else dni
    d_h = pd.Series(dhi, dtype=float).reindex(g.index) if isinstance(dhi, pd.Series) else dhi
    z = np.asarray(zenith_deg, dtype=float)
    resid = np.abs(
        g.to_numpy() - (np.asarray(d_n, dtype=float) * np.cos(np.radians(z)) + np.asarray(d_h))
    )
    tol = np.maximum(CLOSURE_REL * g.to_numpy(), CLOSURE_ABS_WH_M2)
    checked = z < CLOSURE_ZENITH_MAX
    ok = np.where(checked, resid <= tol, True)  # NaN residual compares False
    return pd.Series(ok, index=g.index, name="closure_ok")


def decompose(
    ghi: pd.Series,
    zenith_deg,
    dni_extra,
    pressure_pa=101325.0,
    dew_point_c=None,
) -> tuple[pd.Series, pd.Series]:
    """DNI from GHI by DIRINT, Erbs where DIRINT has no value; returns ``(dni, model)``.

    ``ghi`` is an hour-ending Series on a UTC index (W/m2 = Wh/m2); ``zenith_deg``
    the midpoint geometric zenith; ``dni_extra`` I0. ``model`` holds ``"dirint"``
    or ``"erbs"``. DNI is not yet limited or closed; see ``split_irradiance``.
    """
    mid = ghi.index - pd.Timedelta(minutes=30)

    def aligned(x):
        # Series on the hour-ending grid are reindexed to ghi.index (like GHI), then
        # positional values are used on the midpoint index.
        if isinstance(x, pd.Series):
            return x.reindex(ghi.index).to_numpy(dtype=float)
        return x

    if pressure_pa is None:
        pressure_pa = 101325.0
    pressure_pa = aligned(pressure_pa)
    dew_point_c = aligned(dew_point_c)
    if isinstance(pressure_pa, np.ndarray):
        # Missing pressure falls back to the standard-atmosphere default.
        pressure_pa = np.where(np.isnan(pressure_pa), 101325.0, pressure_pa)
    z = pd.Series(np.asarray(zenith_deg, dtype=float), index=mid)
    g = pd.Series(ghi.astype(float).fillna(0.0).clip(lower=0.0).to_numpy(), index=mid)
    dew = None
    if dew_point_c is not None:
        dew = pd.Series(np.broadcast_to(np.asarray(dew_point_c, dtype=float), len(mid)), index=mid)
        dew = dew.ffill().bfill()
        if dew.isna().any():
            dew = None
    try:
        press = (
            pd.Series(pressure_pa, index=mid)
            if isinstance(pressure_pa, np.ndarray)
            else pressure_pa
        )
        raw = irradiance.dirint(g, z, mid, pressure=press, temp_dew=dew)
        dni = pd.Series(np.asarray(raw, dtype=float), index=ghi.index)
    except Exception:  # DIRINT can fail on degenerate input; Erbs then takes over
        dni = pd.Series(np.nan, index=ghi.index)
    model = pd.Series("dirint", index=ghi.index, dtype=object)
    need_erbs = dni.isna()
    if need_erbs.any():
        erbs = irradiance.erbs(g, z, np.asarray(mid.day_of_year))
        dni = dni.where(~need_erbs, np.asarray(erbs["dni"], dtype=float))
        model[need_erbs] = "erbs"
    return dni, model


@dataclass(frozen=True)
class SplitResult:
    """Output of :func:`split_irradiance`, all indexed like the input grid."""

    ghi: pd.Series
    dni: pd.Series
    dhi: pd.Series
    #: True where DNI and DHI were recomputed (flag ``Flag.MODELLED``).
    modelled: pd.Series
    #: ``kept``, ``dirint``, ``erbs``, ``night`` or ``missing`` per interval.
    model: pd.Series
    #: Solar geometry used (see ``interval_sun``), including ``etr_horiz``, ``etr_dni``.
    sun: pd.DataFrame

    def frame(self) -> pd.DataFrame:
        """``ghi_wh_m2``, ``dni_wh_m2``, ``dhi_wh_m2`` columns (canonical names)."""
        return pd.DataFrame({"ghi_wh_m2": self.ghi, "dni_wh_m2": self.dni, "dhi_wh_m2": self.dhi})


def split_irradiance(
    grid: pd.DatetimeIndex,
    ghi,
    lat: float,
    lon: float,
    dni=None,
    dhi=None,
    elevation_m: float = 0.0,
    pressure_pa=None,
    dew_point_c=None,
    sun: pd.DataFrame | None = None,
) -> SplitResult:
    """Closure check, decomposition and night zeroing on an hour-ending ``grid``.

    ``ghi`` (and optional ``dni``, ``dhi``) are Series or arrays of Wh/m2 aligned
    with ``grid``. ``pressure_pa`` and ``dew_point_c`` are optional Series/scalars
    that sharpen DIRINT. ``sun`` may carry a precomputed ``interval_sun`` frame.
    """

    def as_series(x) -> pd.Series:
        if x is None:
            return pd.Series(np.nan, index=grid)
        if isinstance(x, pd.Series):
            return x.reindex(grid).astype(float)
        return pd.Series(np.asarray(x, dtype=float), index=grid)

    g_in, n_in, h_in = as_series(ghi), as_series(dni), as_series(dhi)
    if sun is None:
        sun = interval_sun(grid, lat, lon, elevation_m)
    z = sun["zenith"]
    cosz = sun["cos_zenith"]
    night = ~sun["sun_up"].astype(bool)
    missing = g_in.isna() & ~night

    default_p = float(atmosphere.alt2pres(elevation_m))
    if pressure_pa is None:
        pressure_pa = default_p
    elif isinstance(pressure_pa, pd.Series):
        pressure_pa = pressure_pa.reindex(grid).astype(float).fillna(default_p)
    ok = closure_ok(g_in, n_in, h_in, z) & ~(n_in.isna() | h_in.isna())

    dni_dec, dec_model = decompose(g_in, z, sun["etr_dni"], pressure_pa, dew_point_c)
    g_pos = g_in.clip(lower=0.0)
    cos_pos = cosz.clip(lower=0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        cap = np.where(cos_pos > 0, g_pos / cos_pos, 0.0)
    dni_dec = (
        dni_dec.clip(lower=0.0).clip(upper=sun["etr_dni"]).clip(upper=pd.Series(cap, index=grid))
    )
    dni_dec = dni_dec.where(cos_pos > 0, 0.0).fillna(0.0)
    dhi_dec = (g_pos - dni_dec * cos_pos).clip(lower=0.0)

    keep = ok & ~night & ~missing
    redo = ~ok & ~night & ~missing
    out_g = g_in.where(~night, 0.0)
    out_dni = pd.Series(np.nan, index=grid)
    out_dhi = pd.Series(np.nan, index=grid)
    out_dni[keep] = n_in[keep]
    out_dhi[keep] = h_in[keep]
    out_dni[redo] = dni_dec[redo]
    out_dhi[redo] = dhi_dec[redo]
    out_dni[night] = 0.0
    out_dhi[night] = 0.0

    model = pd.Series("missing", index=grid, dtype=object)
    model[keep] = "kept"
    model[redo] = dec_model[redo]
    model[night] = "night"
    return SplitResult(
        ghi=out_g.rename("ghi_wh_m2"),
        dni=out_dni.rename("dni_wh_m2"),
        dhi=out_dhi.rename("dhi_wh_m2"),
        modelled=pd.Series(redo.to_numpy(), index=grid, name="modelled"),
        model=model,
        sun=sun,
    )
