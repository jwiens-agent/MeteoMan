"""DDY writer: ``Site:Location`` plus one ``SizingPeriod:DesignDay`` per design day.

Text is IDF with the field comments EnergyPlus DDY files carry (``!- Field Name {units}``).
Field order and names follow the EnergyPlus 26.2 IDD (checked by a test against
``tests/fixtures/ddy/designday_idd_26_2.txt``). Written from scratch (no third-party DDY library).
"""

from __future__ import annotations

import math
from pathlib import Path

from meteoman.ddy.model import ENTHALPY_RANGE_J_KG, DdyFile, DesignDay, sanitise_name

NEWLINE = "\n"

#: ``SizingPeriod:DesignDay`` fields in IDD order: (field name, IDD units or "").
DESIGN_DAY_FIELDS: tuple[tuple[str, str], ...] = (
    ("Name", ""),
    ("Month", ""),
    ("Day of Month", ""),
    ("Day Type", ""),
    ("Maximum Dry-Bulb Temperature", "C"),
    ("Daily Dry-Bulb Temperature Range", "deltaC"),
    ("Dry-Bulb Temperature Range Modifier Type", ""),
    ("Dry-Bulb Temperature Range Modifier Day Schedule Name", ""),
    ("Humidity Condition Type", ""),
    ("Wetbulb or DewPoint at Maximum Dry-Bulb", "C"),
    ("Humidity Condition Day Schedule Name", ""),
    ("Humidity Ratio at Maximum Dry-Bulb", "kgWater/kgDryAir"),
    ("Enthalpy at Maximum Dry-Bulb", "J/kg"),
    ("Daily Wet-Bulb Temperature Range", "deltaC"),
    ("Barometric Pressure", "Pa"),
    ("Wind Speed", "m/s"),
    ("Wind Direction", "deg"),
    ("Rain Indicator", ""),
    ("Snow Indicator", ""),
    ("Daylight Saving Time Indicator", ""),
    ("Solar Model Indicator", ""),
    ("Beam Solar Day Schedule Name", ""),
    ("Diffuse Solar Day Schedule Name", ""),
    ("ASHRAE Clear Sky Optical Depth for Beam Irradiance (taub)", "dimensionless"),
    ("ASHRAE Clear Sky Optical Depth for Diffuse Irradiance (taud)", "dimensionless"),
    ("Sky Clearness", ""),
    ("Maximum Number Warmup Days", ""),
    ("Begin Environment Reset Mode", ""),
)

#: ``Site:Location`` fields written (the IDD's sixth, Keep Site Location Information, is optional).
SITE_LOCATION_FIELDS: tuple[tuple[str, str], ...] = (
    ("Name", ""),
    ("Latitude", "deg"),
    ("Longitude", "deg"),
    ("Time Zone", "hr"),
    ("Elevation", "m"),
)


def _num(x: float, places: int = 4) -> str:
    """Fixed decimals, trailing zeros trimmed, one decimal kept: 21 -> 21.0, 1.50 -> 1.5."""
    s = f"{x:.{places}f}".rstrip("0")
    if s.endswith("."):
        s += "0"
    return "0.0" if s == "-0.0" else s


def _elevation_text(x: float) -> str:
    """Two decimals, but never rounded up to the (exclusive) IDD maximum of 8900."""
    s = _num(x, 2)
    if float(s) >= 8900.0:
        s = _num(math.floor(x * 100) / 100, 2)
    return s


def _comment(name: str, units: str) -> str:
    return f"!- {name} {{{units}}}" if units else f"!- {name}"


def _render(fields: tuple[tuple[str, str], ...], values: list[str]) -> list[str]:
    """Lines of one object body: ``    value,   !- Name {units}``; the last ends with ``;``."""
    if len(fields) != len(values):
        raise ValueError(f"expected {len(fields)} values, got {len(values)}")
    lines = []
    for i, ((name, units), value) in enumerate(zip(fields, values, strict=True)):
        sep = ";" if i == len(fields) - 1 else ","
        lines.append(f"    {value}{sep}".ljust(48) + _comment(name, units))
    return lines


def _humidity_ratio_text(d: DesignDay) -> str:
    ratio = d.humidity_ratio
    if ratio is None:
        return ""
    if ratio <= 0:
        return "0.0"
    # fixed notation with at least four significant digits, and never fewer than 8 decimals
    return _num(ratio, max(8, 3 - math.floor(math.log10(ratio)) + 1))


def reencoding_comment(d: DesignDay) -> str:
    """The comment lines written above a design day that was re-encoded as a humidity ratio."""
    lo, hi = ENTHALPY_RANGE_J_KG
    return (
        f"! {d.name}: written as HumidityRatio, not Enthalpy, because EnergyPlus rejects\n"
        f"! enthalpy outside {lo:.0f}-{hi:.0f} J/kg. Original enthalpy: "
        f"{float(d.enthalpy_j_kg)!r} J/kg at {_num(d.max_db_c)} C.\n"  # type: ignore[arg-type]
    )


def design_day_values(d: DesignDay) -> list[str]:
    """The 28 field values of a design day, in IDD order, as text (blank = empty string)."""
    return [
        sanitise_name(d.name),
        str(d.month),
        str(d.day_of_month),
        d.day_type,
        _num(d.max_db_c),
        _num(d.daily_range_k),
        "DefaultMultipliers",
        "",
        d.humidity_type,
        "" if d.wet_bulb_c is None else _num(d.wet_bulb_c),
        "",
        _humidity_ratio_text(d),
        ""
        if d.enthalpy_j_kg is None or d.reencoded_as_humidity_ratio
        else _num(d.enthalpy_j_kg, 1),
        "",
        _num(d.pressure_pa, 1),
        _num(d.wind_speed_ms, 2),
        _num(d.wind_dir_deg, 1),
        "No",
        "No",
        "No",
        "ASHRAEClearSky",
        "",
        "",
        "",
        "",
        _num(d.sky_clearness),  # type: ignore[arg-type]
        "",
        "",
    ]


def design_day_text(d: DesignDay) -> str:
    lines = ["SizingPeriod:DesignDay,", *_render(DESIGN_DAY_FIELDS, design_day_values(d))]
    note = reencoding_comment(d) if d.reencoded_as_humidity_ratio else ""
    return note + NEWLINE.join(lines) + NEWLINE


def ddy_text(ddy: DdyFile, header_note: str = "") -> str:
    """The whole DDY as text. ``header_note`` is an extra first comment line (demo marker)."""
    s = ddy.site
    site_values = [
        sanitise_name(s.name),
        _num(s.lat),
        _num(s.lon),
        _num(s.tz_offset_h, 2),
        _elevation_text(s.elevation_m),
    ]
    note = f"! {' '.join(header_note.split())}\n" if header_note.strip() else ""
    head = (
        note + "! Design days written by MeteoMan.\n"
        f"! Location: {sanitise_name(s.name)}; {len(ddy.design_days)} design days.\n"
        "! Format: EnergyPlus IDF (Site:Location, SizingPeriod:DesignDay).\n"
        + NEWLINE.join(["Site:Location,", *_render(SITE_LOCATION_FIELDS, site_values)])
        + NEWLINE
    )
    return NEWLINE.join([head, *(design_day_text(d) for d in ddy.design_days)])


def write_ddy(ddy: DdyFile, path: str | Path, header_note: str = "") -> Path:
    """Write ``ddy`` to ``path`` (UTF-8, ``\\n`` line ends) and return the path."""
    path = Path(path)
    with path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(ddy_text(ddy, header_note))
    return path
