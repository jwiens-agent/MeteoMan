"""Design days from statistics rows (PLAN §3.7, D24; T24). Known answers, no data sources."""

from __future__ import annotations

import math

import pytest

from meteoman import psychro
from meteoman.core.model import Site
from meteoman.ddy import DdyFile, ddy_text
from meteoman.design.days import build_design_days, design_day_for_row, report_entries
from meteoman.design.stats import DesignStats, DesignStatsRow

# EnergyPlus DefaultMultipliers: the fraction of the range below Max DB at each hour.
MULTIPLIERS = (
    0.88, 0.92, 0.95, 0.98, 1.00, 0.98, 0.91, 0.74, 0.55, 0.38, 0.23, 0.13,
    0.05, 0.00, 0.00, 0.06, 0.14, 0.24, 0.39, 0.50, 0.59, 0.68, 0.75, 0.82,
)  # fmt: skip

SITE = Site(41.98, -87.92, 201.8, -6.0, "Chicago Ohare Intl Ap")
P = float(psychro.standard_pressure(SITE.elevation_m))


def row(type_: str, metric: str, p: float, value: float, **kw) -> DesignStatsRow:
    base = {
        "month": 1,
        "coincident_db_c": 0.0,
        "coincident_wb_c": 0.0,
        "coincident_dp_c": -3.0,
        "coincident_h_j_kg": 0.0,
        "wind_speed_ms": 4.2,
        "wind_dir_deg": 270.0,
        "daily_range_k": 8.0,
        "band": 0.5,
        "n_coincident_hours": 40,
        "n_hours": 600,
        "n_years": 3,
        "years": (2021, 2022, 2023),
        "excluded_months": (),
    }
    base.update(kw)
    return DesignStatsRow(type=type_, metric=metric, percentile=p, value=value, **base)  # type: ignore[arg-type]


def profile_min(d) -> float:
    return min(d.max_db_c - d.daily_range_k * m for m in MULTIPLIERS)


def test_cooling_db_day():
    d = design_day_for_row(row("cooling", "DB", 0.4, 33.0, coincident_wb_c=23.5), P)
    assert (d.kind, d.metric, d.month) == ("Cooling", "DB", 1)
    assert d.max_db_c == 33.0 and d.wet_bulb_c == 23.5 and d.enthalpy_j_kg is None
    assert d.sky_clearness == 1.0 and d.pressure_pa == P
    assert (d.wind_speed_ms, d.wind_dir_deg, d.daily_range_k) == (4.2, 270.0, 8.0)
    assert d.name == "MeteoMan Jan Cooling DB 0.4% MCWB"


def test_clearness_option_applies_to_cooling_only():
    cool = design_day_for_row(
        row("cooling", "DB", 1.0, 30.0, coincident_wb_c=20.0), P, clearness=0.9
    )
    heat = design_day_for_row(
        row("heating", "DB", 99.6, -10.0, coincident_wb_c=-11.0), P, clearness=0.9
    )
    assert cool.sky_clearness == 0.9
    assert heat.sky_clearness == 0.0


def test_cooling_enthalpy_day_peak_enthalpy_is_h_p():
    r = row("cooling", "Enthalpy", 0.4, 78500.0, coincident_db_c=30.5, coincident_wb_c=24.0)
    d = design_day_for_row(r, P)
    assert d.max_db_c == 30.5 and d.enthalpy_j_kg == 78500.0
    assert d.name == "MeteoMan Jan Cooling Enthalpy 0.4% MCDB"
    text = ddy_text(DdyFile(SITE, [d]))
    assert "Enthalpy," in text and "78500" in text


def test_heating_db_day_minimum_equals_t_p_and_keeps_humidity_ratio():
    t_p, mcwb = -12.2, -13.5
    d = design_day_for_row(
        row("heating", "DB", 99.6, t_p, coincident_wb_c=mcwb, daily_range_k=8.4), P
    )
    assert profile_min(d) == pytest.approx(t_p, abs=0.05)
    w_target = float(psychro.w_from_wet_bulb(t_p, mcwb, P))
    w_day = float(psychro.w_from_wet_bulb(d.max_db_c, d.wet_bulb_c, P))
    assert w_day == pytest.approx(w_target, abs=1e-5)
    assert d.sky_clearness == 0.0 and d.day_type == "WinterDesignDay"


def test_heating_enthalpy_day_coldest_hour_has_h_p():
    mcdb, h_p = 5.0, 12000.0
    d = design_day_for_row(
        row("heating", "Enthalpy", 99.0, h_p, coincident_db_c=mcdb, coincident_wb_c=2.0), P
    )
    assert d.max_db_c == pytest.approx(mcdb + 8.0)
    w_p = float(psychro.w_from_t_h(mcdb, h_p))
    assert d.enthalpy_j_kg == pytest.approx(float(psychro.enthalpy(d.max_db_c, w_p)))
    assert d.name == "MeteoMan Jan Heating Enthalpy 99% MCDB"


def test_cold_site_heating_enthalpy_below_zero_is_written_as_humidity_ratio():
    """h < 0 cannot be an EnergyPlus Enthalpy field: option A keeps name and h_p (AC)."""
    mcdb = -25.0
    h_p = float(psychro.enthalpy(mcdb, 0.0004))
    r = row(
        "heating", "Enthalpy", 99.6, h_p, coincident_db_c=mcdb, coincident_wb_c=-25.5,
        daily_range_k=8.4,
    )  # fmt: skip
    d = design_day_for_row(r, P)
    assert d.enthalpy_j_kg < 0
    assert d.humidity_type == "HumidityRatio" and d.humidity_ratio is not None
    assert d.humidity_ratio == pytest.approx(0.0004)
    assert d.name == "MeteoMan Jan Heating Enthalpy 99.6% MCDB"
    text = ddy_text(DdyFile(SITE, [d]))
    assert "HumidityRatio," in text and "Original enthalpy" in text
    (entry,) = report_entries([d], DesignStats([r]))
    assert entry.values["enthalpy_h_p_j_kg"] == h_p
    assert entry.values["humidity_ratio_written"] == pytest.approx(d.humidity_ratio)


def test_missing_wind_gives_calm_zero_direction():
    d = design_day_for_row(
        row("cooling", "DB", 2.0, 28.0, coincident_wb_c=19.0, wind_speed_ms=math.nan,
            wind_dir_deg=math.nan),
        P,
    )  # fmt: skip
    assert (d.wind_speed_ms, d.wind_dir_deg) == (0.0, 0.0)


@pytest.mark.parametrize("field", ["daily_range_k", "coincident_wb_c"])
def test_missing_value_raises_naming_the_row(field):
    with pytest.raises(ValueError, match="month 1 cooling DB 0.4"):
        design_day_for_row(row("cooling", "DB", 0.4, 33.0, **{field: math.nan}), P)


def test_mcwb_above_t_p_is_capped_at_the_dry_bulb():
    d = design_day_for_row(row("cooling", "DB", 0.4, 20.0, coincident_wb_c=20.4), P)
    assert d.wet_bulb_c == 20.0


def test_build_design_days_uses_standard_pressure_of_elevation():
    stats = DesignStats([row("cooling", "DB", 0.4, 33.0, coincident_wb_c=23.0)])
    high = Site(41.98, -87.92, 1600.0, -6.0, "High")
    (d,) = build_design_days(stats, high)
    assert d.pressure_pa == pytest.approx(float(psychro.standard_pressure(1600.0)))
    assert d.pressure_pa < P


def test_report_entries_cover_every_row_in_order():
    rows = [
        row("cooling", "DB", 0.4, 33.0, coincident_wb_c=23.0),
        row("heating", "Enthalpy", 99.0, 12000.0, coincident_db_c=5.0, coincident_wb_c=2.0),
    ]
    stats = DesignStats(rows)
    days = build_design_days(stats, SITE)
    entries = report_entries(days, stats)
    assert [e.name for e in entries] == [d.name for d in days]
    assert [e.kind for e in entries] == ["cooling", "heating"]
    assert entries[1].values["enthalpy_h_p_j_kg"] == 12000.0
    assert "wet_bulb_c" in entries[0].values
    assert all(math.isfinite(x) for e in entries for x in e.values.values())


def test_heating_db_mcwb_above_t_p_still_gives_w_of_t_p_mcwb():
    t_p, mcwb = -33.26, -33.22  # a mean coincident wet bulb can exceed T_p
    d = design_day_for_row(
        row("heating", "DB", 99.6, t_p, coincident_wb_c=mcwb, daily_range_k=10.3), P
    )
    w_target = float(psychro.w_from_wet_bulb(t_p, mcwb, P))
    w_day = float(psychro.w_from_wet_bulb(d.max_db_c, d.wet_bulb_c, P))
    assert w_day == pytest.approx(w_target, abs=1e-6)


def test_cooling_enthalpy_needing_w_over_limit_raises_naming_the_row():
    with pytest.raises(ValueError) as e:
        design_day_for_row(row("cooling", "Enthalpy", 0.4, 160000.0, coincident_db_c=30.0), P)
    msg = str(e.value)
    for needle in ("month 1", "cooling", "Enthalpy", "0.4", "160000", "30.0", "0.03"):
        assert needle in msg


def test_cooling_enthalpy_above_130000_with_w_in_range_is_humidity_ratio_day():
    r = row("cooling", "Enthalpy", 0.4, 135000.0, coincident_db_c=58.0)
    d = design_day_for_row(r, P)
    assert d.enthalpy_j_kg == 135000.0  # h_p, never altered
    assert d.humidity_ratio == pytest.approx(float(psychro.w_from_t_h(58.0, 135000.0)))
    assert 0.0 <= d.humidity_ratio <= 0.03
    assert "Enthalpy" in d.name
    text = ddy_text(DdyFile(SITE, [d]))
    assert "HumidityRatio" in text and "Original enthalpy" in text
    entry = report_entries([d], DesignStats(rows=[r]))[0]
    assert entry.values["enthalpy_h_p_j_kg"] == 135000.0
    assert "enthalpy_written_j_kg" not in entry.values
