"""Design-day construction (PLAN §3.7, D24): :class:`DesignStats` rows to :class:`DesignDay`.

One design day per statistics row; the rows decide how many (12 months x (3 cooling DB + 3
cooling enthalpy + 2 heating DB + 2 heating enthalpy) = 120 with the default percentiles).

* Cooling DB: Max DB = T_p, humidity ``WetBulb`` = MCWB, capped at T_p (an accepted physical
  bound: a wet bulb above the dry bulb is not an air state; the coincident means can reach it
  because they are means). This and the heating W_p >= 0 floor below are the only caps. The cap
  is not reported per day; it never applied in the fixtures or the test sites.
* Cooling enthalpy: Max DB = MCDB, humidity ``Enthalpy`` = h_p.
* Heating DB (D24): Max DB = T_p + range, so the day's minimum is T_p. The wet bulb written is
  the one at Max DB that gives the humidity ratio of (T_p, MCWB): the design hour keeps its
  moisture content.
* Heating enthalpy (D24): Max DB = MCDB + range; humidity = h(Max DB, W_p) with W_p the
  humidity ratio of (MCDB, h_p), so the coldest hour has enthalpy h_p. A W_p below zero (the
  coincident means are not exactly on the h_p line, which matters at very low humidity) is
  raised to 0, the physical floor; the coldest hour is then slightly above h_p.
* Pressure is the standard pressure at the site elevation; wind is the mean coincident speed
  and the PCWD (0 when the coincident hours have no direction). A day whose enthalpy
  EnergyPlus would reject is written as ``HumidityRatio`` by :mod:`meteoman.ddy` (option A);
  the name and h_p are unchanged. Nothing is clamped (SPEC D5): when the humidity ratio that
  encoding needs is outside 0..0.03 (an h above 130 kJ/kg at a Max DB below about 52 C, i.e. a
  dew point near 32 C or more) ``build_design_days`` raises ``ValueError`` naming the month, kind,
  percentile, h_p, Max DB, the ratio needed and the limit; the runners report it as a
  ``RequestError`` and write no file. A month without usable statistics fails the whole DDY too.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

import numpy as np

from meteoman import psychro
from meteoman.core.model import Site
from meteoman.ddy.model import (
    DEFAULT_COOLING_CLEARNESS,
    ENTHALPY_RANGE_J_KG,
    HUMIDITY_RATIO_RANGE,
    DesignDay,
)
from meteoman.design.stats import DesignStats, DesignStatsRow
from meteoman.report import model as rm

__all__ = ["build_design_days", "design_day_for_row", "report_entries"]


def _finite(row: DesignStatsRow, name: str, value: float) -> float:
    if not math.isfinite(value):
        raise ValueError(
            f"month {row.month} {row.type} {row.metric} {row.percentile:g}: no usable {name} "
            "(too few eligible hours or days to build this design day)"
        )
    return float(value)


def _check_encodable(row: DesignStatsRow, max_db: float, h: float, h_p: float) -> float:
    """Return ``h`` if the day can be written, else raise ``ValueError`` naming the row.

    An enthalpy outside EnergyPlus's range is written as ``HumidityRatio``; that ratio must lie
    within the DDY model's range. Nothing is clamped (SPEC D5): a ratio outside it fails.
    """
    lo, hi = ENTHALPY_RANGE_J_KG
    if lo <= h <= hi:
        return h
    w = float(psychro.w_from_t_h(max_db, h))
    w_lo, w_hi = HUMIDITY_RATIO_RANGE
    if not w_lo <= w <= w_hi:
        raise ValueError(
            f"month {row.month} {row.type} {row.metric} {row.percentile:g}: the design enthalpy "
            f"h_p = {h_p:.0f} J/kg at Max DB {max_db:.1f} C needs a humidity ratio of {w:.4f}, "
            f"outside the allowed {w_lo:g}..{w_hi:g}; EnergyPlus cannot take this design day"
        )
    return h


def design_day_for_row(
    row: DesignStatsRow, pressure_pa: float, *, clearness: float = DEFAULT_COOLING_CLEARNESS
) -> DesignDay:
    """The design day of one statistics row at the given barometric pressure."""
    rng = _finite(row, "daily range", row.daily_range_k)
    speed = 0.0 if not math.isfinite(row.wind_speed_ms) else float(row.wind_speed_ms)
    direction = 0.0 if not math.isfinite(row.wind_dir_deg) else float(row.wind_dir_deg)
    common = {
        "month": row.month,
        "kind": "Cooling" if row.type == "cooling" else "Heating",
        "metric": row.metric,
        "percentile": row.percentile,
        "daily_range_k": rng,
        "pressure_pa": float(pressure_pa),
        "wind_speed_ms": speed,
        "wind_dir_deg": direction,
    }
    if row.type == "cooling":
        common["sky_clearness"] = clearness
        if row.metric == "DB":
            t_p = _finite(row, "design value", row.value)
            mcwb = min(_finite(row, "MCWB", row.coincident_wb_c), t_p)
            return DesignDay(max_db_c=t_p, wet_bulb_c=mcwb, **common)  # type: ignore[arg-type]
        mcdb = _finite(row, "MCDB", row.coincident_db_c)
        h_cool = _finite(row, "design value", row.value)
        return DesignDay(
            max_db_c=mcdb,
            enthalpy_j_kg=_check_encodable(row, mcdb, h_cool, h_cool),
            **common,  # type: ignore[arg-type]
        )
    if row.metric == "DB":
        t_p = _finite(row, "design value", row.value)
        # The mean coincident wet bulb can sit a little above T_p (it is a mean); it is not
        # clamped here so the day's humidity ratio is exactly W(T_p, MCWB).
        mcwb = _finite(row, "MCWB", row.coincident_wb_c)
        w_p = float(psychro.w_from_wet_bulb(t_p, mcwb, pressure_pa))
        max_db = t_p + rng
        wb = float(psychro.wet_bulb_from_w(max_db, w_p, pressure_pa))
        return DesignDay(max_db_c=max_db, wet_bulb_c=wb, **common)  # type: ignore[arg-type]
    mcdb = _finite(row, "MCDB", row.coincident_db_c)
    h_p = _finite(row, "design value", row.value)
    w_p = max(0.0, float(psychro.w_from_t_h(mcdb, h_p)))
    max_db = mcdb + rng
    return DesignDay(
        max_db_c=max_db,
        enthalpy_j_kg=_check_encodable(row, max_db, float(psychro.enthalpy(max_db, w_p)), h_p),
        **common,  # type: ignore[arg-type]
    )


def build_design_days(
    stats: DesignStats, site: Site, *, clearness: float = DEFAULT_COOLING_CLEARNESS
) -> list[DesignDay]:
    """One :class:`DesignDay` per row of ``stats``, in row order (month, kind, metric, percentile).

    Barometric pressure is the standard pressure at ``site.elevation_m`` (ASHRAE eq. 3);
    ``clearness`` is the cooling sky clearness. Raises ``ValueError`` naming the row when a
    value the day needs (range, coincident means) does not exist: no day is dropped.
    """
    pressure = float(psychro.standard_pressure(site.elevation_m))
    return [design_day_for_row(r, pressure, clearness=clearness) for r in stats.rows]


def report_entries(days: Iterable[DesignDay], stats: DesignStats) -> list[rm.DesignDayEntry]:
    """Report entries (T19 contract item 6) for ``days`` built from ``stats``, row for row.

    Enthalpy days report h_p (the CSV value) whichever humidity type the DDY wrote; days that
    were re-encoded also report the humidity ratio written.
    """
    out: list[rm.DesignDayEntry] = []
    for d, r in zip(days, stats.rows, strict=True):
        values: dict[str, float] = {
            "max_db_c": d.max_db_c,
            "daily_range_k": d.daily_range_k,
            "pressure_pa": d.pressure_pa,
            "wind_speed_ms": d.wind_speed_ms,
            "wind_dir_deg": d.wind_dir_deg,
            "sky_clearness": float(d.sky_clearness),  # type: ignore[arg-type]
        }
        if d.metric == "DB":
            values["wet_bulb_c"] = float(d.wet_bulb_c)  # type: ignore[arg-type]
        else:
            values["enthalpy_h_p_j_kg"] = float(r.value)
            if d.humidity_ratio is not None:
                values["humidity_ratio_written"] = float(d.humidity_ratio)
        if np.isfinite(r.coincident_wb_c):
            values["coincident_wb_c"] = float(r.coincident_wb_c)
        out.append(
            rm.DesignDayEntry(
                name=d.name,
                kind=d.kind.lower(),
                percentile=d.percentile,
                month=d.month,
                values=values,
            )
        )
    return out
