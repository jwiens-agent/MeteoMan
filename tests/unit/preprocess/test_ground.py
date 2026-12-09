"""T17 ground temperatures (PLAN D16): Kusuda-Achenbach."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from meteoman.core import variables as v
from meteoman.core.model import HourlyData
from meteoman.preprocess.ground import (
    DEPTHS_M,
    SOIL_DIFFUSIVITY_M2_DAY,
    fit_surface,
    ground_temperature_layers,
    monthly_mean_dry_bulb,
)

# Independent restatement of Kusuda and Achenbach (1965), ASHRAE Trans. 71(1), 61-75:
#   T(z, t) = Tm - As exp(-z sqrt(pi/(365 a))) cos(2 pi/365 (t - t0 - z/2 sqrt(365/(pi a))))
# t in days since 1 Jan, a = soil diffusivity in m2/day (EnergyPlus Weather Converter standard
# soil diffusivity, 0.025 ft2/h = 0.0557418 m2/day).
TM, AS, T0 = 11.5, 14.0, 26.0
ALPHA = 0.025 * 0.3048**2 * 24


def kusuda_reference(z, t):
    omega = 2.0 * np.pi / 365.0
    return TM - AS * np.exp(-z * np.sqrt(np.pi / (365.0 * ALPHA))) * np.cos(
        omega * (t - T0 - z / 2.0 * np.sqrt(365.0 / (np.pi * ALPHA)))
    )


def _sinusoidal_year() -> HourlyData:
    """Hourly dry bulb = Kusuda surface sinusoid, UTC-aligned (tz 0), 2023."""
    grid = pd.date_range("2023-01-01 01:00", "2024-01-01 00:00", freq="h", tz="UTC")
    days = (np.arange(len(grid)) + 0.5) / 24.0  # interval midpoints
    db = kusuda_reference(0.0, days)
    data = HourlyData.empty(grid, (v.DRY_BULB,))
    data.values[v.DRY_BULB] = db
    return data


def test_soil_diffusivity_constant():
    assert SOIL_DIFFUSIVITY_M2_DAY == pytest.approx(ALPHA, rel=1e-6)


def test_layers_match_kusuda_formula_within_0_05_k():
    data = _sinusoidal_year()
    monthly = monthly_mean_dry_bulb(data, tz_offset_h=0.0)
    layers = ground_temperature_layers(monthly)
    assert [layer.depth_m for layer in layers] == list(DEPTHS_M) == [0.5, 2.0, 4.0]
    month_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    edges = np.concatenate([[0], np.cumsum(month_days)])
    mid = (edges[:-1] + edges[1:]) / 2.0
    for layer in layers:
        expected = kusuda_reference(layer.depth_m, mid)
        err = np.abs(np.array(layer.monthly_c) - expected)
        assert err.max() < 0.05, (layer.depth_m, err.max())
        assert len(layer.monthly_c) == 12
        assert layer.conductivity is None and layer.density is None
        assert layer.specific_heat is None


def test_fit_recovers_surface_parameters():
    data = _sinusoidal_year()
    tm, amp, t0 = fit_surface(monthly_mean_dry_bulb(data, 0.0))
    assert tm == pytest.approx(TM, abs=0.02)
    assert amp == pytest.approx(AS, abs=0.05)
    assert t0 == pytest.approx(T0, abs=0.3)


def test_deeper_is_damped_and_lagged():
    layers = ground_temperature_layers(monthly_mean_dry_bulb(_sinusoidal_year(), 0.0))
    ranges = [max(layer.monthly_c) - min(layer.monthly_c) for layer in layers]
    assert ranges[0] > ranges[1] > ranges[2]
    peaks = [int(np.argmax(layer.monthly_c)) for layer in layers]
    assert peaks[0] <= peaks[1] <= peaks[2]


def test_constant_temperature_gives_constant_ground():
    layers = ground_temperature_layers([7.0] * 12)
    for layer in layers:
        assert layer.monthly_c == pytest.approx((7.0,) * 12, abs=1e-6)


def test_bad_monthly_input():
    with pytest.raises(ValueError):
        fit_surface([1.0] * 11)
    with pytest.raises(ValueError):
        fit_surface([1.0] * 11 + [float("nan")])


def test_monthly_mean_uses_local_months_and_requires_all_months():
    grid = pd.date_range("2023-01-01 01:00", "2023-06-30 23:00", freq="h", tz="UTC")
    data = HourlyData.empty(grid, (v.DRY_BULB,))
    data.values[v.DRY_BULB] = 1.0
    with pytest.raises(ValueError, match="month"):
        monthly_mean_dry_bulb(data, 0.0)
