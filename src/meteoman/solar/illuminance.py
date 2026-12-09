"""Perez (1990) luminous efficacy and zenith luminance (PLAN D14).

Source: R. Perez, P. Ineichen, R. Seals, J. Michalsky, R. Stewart, "Modeling daylight
availability and irradiance components from direct and global irradiance", Solar
Energy 44(5), 271-289 (1990). Coefficients are Table 4 (original, not recalibrated).

With ``G`` global, ``Dh`` diffuse horizontal, ``I`` direct normal irradiance (W/m2),
``Z`` the solar zenith angle (radians):

* clearness ``eps = ((Dh + I) / Dh + 1.041 Z^3) / (1 + 1.041 Z^3)`` -> bin 1..8 (Table 1)
* brightness ``Delta = Dh * m / I0`` (``m`` Kasten 1966 relative air mass)
* precipitable water ``W = exp(0.07 Td - 0.075)`` cm, ``Td`` dew point in deg C
* global illuminance ``g = G [a + b W + c cos Z + d ln Delta]`` (eq. 6)
* direct illuminance ``i = max(0, I [a + b W + c exp(5.73 Z - 5) + d Delta])`` (eq. 8)
* diffuse illuminance ``dh = Dh [a + b W + c cos Z + d ln Delta]`` (eq. 7)
* zenith luminance ``Lz = Dh [a + c cos Z + c' exp(-3 Z) + d Delta]`` (eq. 10; for
  bin 1 the paper recommends ``Z' = max(Z, 0.6)``)

Irradiance in W/m2 gives lux and cd/m2; an hour-mean W/m2 equals Wh/m2 per hour.
Intervals with the sun below the horizon (zenith >= 90 degrees) or no global
irradiance give 0.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

__all__ = [
    "BIN_UPPER_EDGES",
    "DIRECT_COEFFS",
    "DIFFUSE_COEFFS",
    "GLOBAL_COEFFS",
    "ZENITH_COEFFS",
    "clearness_bin",
    "perez_illuminance",
    "relative_air_mass",
    "sky_brightness",
    "sky_clearness",
]

#: Upper bounds of epsilon bins 1..7 (Table 1); bin 8 is epsilon > 6.2.
BIN_UPPER_EDGES = np.array([1.065, 1.230, 1.500, 1.950, 2.800, 4.500, 6.200])

# Table 4, columns a, b, c, d for the 8 epsilon bins.
GLOBAL_COEFFS = np.array(
    [
        [96.63, -0.47, 11.50, -9.16],
        [107.54, 0.79, 1.79, -1.19],
        [98.73, 0.70, 4.40, -6.95],
        [92.72, 0.56, 8.36, -8.31],
        [86.73, 0.98, 7.10, -10.94],
        [88.34, 1.39, 6.06, -7.60],
        [78.63, 1.47, 4.93, -11.37],
        [99.65, 1.86, -4.46, -3.15],
    ]
)
DIRECT_COEFFS = np.array(
    [
        [57.20, -4.55, -2.98, 117.12],
        [98.99, -3.46, -1.21, 12.38],
        [109.83, -4.90, -1.71, -8.81],
        [110.34, -5.84, -1.99, -4.56],
        [106.36, -3.97, -1.75, -6.16],
        [107.19, -1.25, -1.51, -26.73],
        [105.75, 0.77, -1.26, -34.44],
        [101.18, 1.58, -1.10, -8.29],
    ]
)
DIFFUSE_COEFFS = np.array(
    [
        [97.24, -0.46, 12.00, -8.91],
        [107.22, 1.15, 0.59, -3.95],
        [104.97, 2.96, -5.53, -8.77],
        [102.39, 5.59, -13.95, -13.90],
        [100.71, 5.94, -22.75, -23.74],
        [106.42, 3.83, -36.15, -28.83],
        [141.88, 1.90, -53.24, -14.03],
        [152.23, 0.35, -45.27, -7.98],
    ]
)
#: Zenith luminance, columns a, c, c', d.
ZENITH_COEFFS = np.array(
    [
        [40.86, 26.77, -29.59, -45.75],
        [26.58, 14.73, 58.46, -21.25],
        [19.34, 2.28, 100.00, 0.25],
        [13.25, -1.39, 124.79, 15.66],
        [14.47, -5.09, 160.09, 9.13],
        [19.76, -3.88, 154.61, -19.21],
        [28.39, -9.67, 151.58, -69.39],
        [42.91, -19.62, 130.80, -164.08],
    ]
)

_KAPPA = 1.041
_MIN_DIFFUSE = 1e-3  # W/m2 floor so eps and Delta stay finite when DHI is 0


def relative_air_mass(zenith_deg):
    """Kasten (1966) relative optical air mass, ``1 / (cos Z + 0.15 (93.885 - Z)^-1.253)``."""
    z = np.asarray(zenith_deg, dtype=float)
    return 1.0 / (np.cos(np.radians(z)) + 0.15 * np.power(93.885 - z, -1.253))


def sky_clearness(dhi, dni, zenith_deg):
    """Perez clearness epsilon (>= 1)."""
    z3 = _KAPPA * np.radians(np.asarray(zenith_deg, dtype=float)) ** 3
    dh = np.maximum(np.asarray(dhi, dtype=float), _MIN_DIFFUSE)
    eps = ((dh + np.asarray(dni, dtype=float)) / dh + z3) / (1.0 + z3)
    return np.maximum(eps, 1.0)


def sky_brightness(dhi, zenith_deg, dni_extra):
    """Perez brightness Delta = Dh * m / I0."""
    dh = np.maximum(np.asarray(dhi, dtype=float), _MIN_DIFFUSE)
    return dh * relative_air_mass(zenith_deg) / np.asarray(dni_extra, dtype=float)


def clearness_bin(eps):
    """Zero-based epsilon bin (0..7); bins are right-closed, so 1.065 is bin 1."""
    return np.searchsorted(BIN_UPPER_EDGES, np.asarray(eps, dtype=float), side="left")


def perez_illuminance(ghi, dni, dhi, zenith_deg, dew_point_c, dni_extra) -> pd.DataFrame:
    """Illuminance (lux) and zenith luminance (cd/m2) from irradiance (W/m2).

    All inputs are same-length Series (or arrays); ``zenith_deg`` is the geometric
    solar zenith at the interval midpoint and ``dni_extra`` the extraterrestrial
    normal irradiance I0. Returns a DataFrame with the canonical columns
    ``gh_illum_lux``, ``dn_illum_lux``, ``dh_illum_lux``, ``zenith_lum_cd_m2``,
    indexed like ``ghi`` when that is a Series. NaN inputs (including dew point)
    give NaN; night and no-sun intervals give 0.
    """
    index = ghi.index if isinstance(ghi, pd.Series) else None
    g, i, d, zdeg, td, i0 = (
        np.asarray(x, dtype=float) for x in (ghi, dni, dhi, zenith_deg, dew_point_c, dni_extra)
    )
    with np.errstate(all="ignore"):
        return _illuminance(g, i, d, zdeg, td, i0, index)


def _illuminance(g, i, d, zdeg, td, i0, index) -> pd.DataFrame:
    z = np.radians(zdeg)
    eps = sky_clearness(d, i, zdeg)
    delta = sky_brightness(d, np.minimum(zdeg, 90.0), i0)
    w = np.exp(0.07 * td - 0.075)
    k = clearness_bin(eps)
    ag, bg, cg, dg = GLOBAL_COEFFS[k].T
    ai, bi, ci, di = DIRECT_COEFFS[k].T
    ad, bd, cd, dd = DIFFUSE_COEFFS[k].T
    az, cz, czp, dz = ZENITH_COEFFS[k].T

    cosz = np.cos(z)
    ln_delta = np.log(delta)
    gh = g * (ag + bg * w + cg * cosz + dg * ln_delta)
    dn = np.maximum(0.0, i * (ai + bi * w + ci * np.exp(5.73 * z - 5.0) + di * delta))
    dh = d * (ad + bd * w + cd * cosz + dd * ln_delta)
    # Perez Eq. (10), bin 1: Z' = max(Z, 0.6 rad) replaces Z in cos Z and exp(-3 Z).
    z_lum = np.where(k == 0, np.maximum(z, 0.6), z)
    lz = d * (az + cz * np.cos(z_lum) + czp * np.exp(-3.0 * z_lum) + dz * delta)

    out = np.column_stack([gh, dn, dh, lz])
    dark = (zdeg >= 90.0) | (g <= 0.0)
    out[dark] = 0.0
    unknown = np.isnan(g) | np.isnan(zdeg)
    unknown |= ~dark & np.isnan(np.column_stack([i, d, td, i0])).any(axis=1)
    out[unknown] = np.nan
    out = np.where(np.isnan(out), np.nan, np.maximum(out, 0.0))
    return pd.DataFrame(
        out,
        index=index,
        columns=["gh_illum_lux", "dn_illum_lux", "dh_illum_lux", "zenith_lum_cd_m2"],
    )
