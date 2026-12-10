"""EPW writer.

Output follows the EnergyPlus Auxiliary Programs "EnergyPlus Weather File (EPW) Data
Dictionary": eight header records in the order LOCATION, DESIGN CONDITIONS,
TYPICAL/EXTREME PERIODS, GROUND TEMPERATURES, HOLIDAYS/DAYLIGHT SAVINGS, COMMENTS 1,
COMMENTS 2, DATA PERIODS, then one comma-separated 35-field row per hour. Lines end with
``\\n``. Written from scratch (no third-party EPW library).
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from meteoman.core import variables as v
from meteoman.epw import fields as f
from meteoman.epw.model import EpwFile, EpwHeader, EpwLocation, GroundTemperatureLayer

NEWLINE = "\n"


def sanitise(text: str) -> str:
    """Make free text safe for a comma-separated, one-line header record.

    Newlines and tabs become a space, commas become ``;``, runs of spaces collapse and the ends
    are stripped. The result can never add a field or a line to the record.
    """
    text = re.sub(r"[\r\n\t\v\f]+", " ", str(text)).replace(",", ";")
    return re.sub(r" {2,}", " ", text).strip()


def _single_line(text: str) -> str:
    """For raw records that legitimately contain commas: remove only line breaks."""
    return re.sub(r"[\r\n]+", " ", str(text)).strip()


def _trim(x: float, places: int) -> str:
    """Fixed decimals with trailing zeros trimmed but one decimal kept: 41.7800 -> 41.78."""
    s = f"{x:.{places}f}".rstrip("0")
    if s.endswith("."):
        s += "0"
    return "0.0" if s in ("-0.0",) else s


def _location_line(loc: EpwLocation) -> str:
    parts = [
        "LOCATION",
        sanitise(loc.city),
        sanitise(loc.region),
        sanitise(loc.country),
        sanitise(loc.source),
        sanitise(loc.wmo),
        _trim(loc.latitude, 4),
        _trim(loc.longitude, 4),
        _trim(loc.time_zone, 2),
        _trim(loc.elevation, 1),
    ]
    return ",".join(parts)


def _ground_line(layers: list[GroundTemperatureLayer]) -> str:
    parts = ["GROUND TEMPERATURES", str(len(layers))]
    for layer in layers:
        parts += [
            _trim(layer.depth_m, 2),
            "" if layer.conductivity is None else _trim(layer.conductivity, 3),
            "" if layer.density is None else _trim(layer.density, 1),
            "" if layer.specific_heat is None else _trim(layer.specific_heat, 1),
            *(f"{t:.2f}" for t in layer.monthly_c),
        ]
    return ",".join(parts)


def header_lines(header: EpwHeader) -> list[str]:
    """The eight header records, without line terminators."""
    periods = ",".join(
        [
            "DATA PERIODS",
            str(len(header.data_periods)),
            str(header.data_periods[0].records_per_hour),
        ]
        + [
            ",".join(
                [
                    sanitise(p.name),
                    p.start_weekday,
                    f"{p.start[0]}/{p.start[1]}",
                    f"{p.end[0]}/{p.end[1]}",
                ]
            )
            for p in header.data_periods
        ]
    )
    return [
        _location_line(header.location),
        "DESIGN CONDITIONS," + _single_line(header.design_conditions_raw),
        "TYPICAL/EXTREME PERIODS," + _single_line(header.typical_extreme_raw),
        _ground_line(header.ground_temperatures),
        "HOLIDAYS/DAYLIGHT SAVINGS," + ("Yes" if header.leap_year_observed else "No") + ",0,0,0",
        "COMMENTS 1," + sanitise(header.comments_1),
        "COMMENTS 2," + sanitise(header.comments_2),
        periods,
    ]


#: Canonical ceiling (m) from which the sky is unlimited; EPW writes 77777 for it.
CEILING_UNLIMITED_M = 22000.0
EPW_CEILING_UNLIMITED = 77777.0


def _epw_value(fld: f.EpwField, x: float) -> float:
    """The canonical value as EPW wants it: unlimited ceiling (>= 22000 m) is code 77777."""
    if fld.column == v.CEILING and x >= CEILING_UNLIMITED_M:
        return EPW_CEILING_UNLIMITED
    return x


def _fmt_number(x: float, fmt: str, missing: str) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return missing
    if fmt == "int":
        s = f"{x:.0f}"
    elif fmt == "f1":
        s = f"{x:.1f}"
    elif fmt == "f3":
        s = f"{x:.3f}"
    else:  # pragma: no cover - guarded by the field table
        raise ValueError(fmt)
    return s[1:] if s in ("-0", "-0.0", "-0.000") else s


def validate(epw: EpwFile) -> None:
    """Raise ValueError when the file cannot be a consistent EPW.

    Checks: at least one data period; the row count equals the days of the data periods x 24 x
    records per hour (Feb 29 counted only when the leap flag is Yes); the first and last row
    dates equal the first period's start and the last period's end; the flags strings have
    44 characters.
    """
    h, d = epw.header, epw.data
    if not h.data_periods:
        raise ValueError("an EPW needs at least one data period")
    leap = h.leap_year_observed
    expected = sum(p.n_days(leap) for p in h.data_periods) * 24 * h.data_periods[0].records_per_hour
    if len(d) != expected:
        raise ValueError(
            f"{len(d)} data rows but the data periods and leap flag ({'Yes' if leap else 'No'}) "
            f"imply {expected}"
        )
    if len(d):
        first = (int(d[f.MONTH].iloc[0]), int(d[f.DAY].iloc[0]), int(d[f.HOUR].iloc[0]))
        last = (int(d[f.MONTH].iloc[-1]), int(d[f.DAY].iloc[-1]), int(d[f.HOUR].iloc[-1]))
        if first != (*h.data_periods[0].start, 1):
            raise ValueError(f"first row {first} does not match data period start")
        if last != (*h.data_periods[-1].end, 24):
            raise ValueError(f"last row {last} does not match data period end")
        bad = d[f.DATA_FLAGS].astype(str).str.len() != f.FLAGS_LENGTH
        if bad.any():
            raise ValueError(f"data flags must be {f.FLAGS_LENGTH} characters")


def data_lines(epw: EpwFile) -> list[str]:
    """One CSV line per data row (no terminators)."""
    d = epw.data
    columns: list[list[str]] = []
    for fld in f.FIELDS:
        col = d[fld.column]
        if fld.fmt == "str":
            if fld.column == f.DATA_FLAGS:
                columns.append([str(x) for x in col])
            else:
                columns.append([fld.missing if _isnull(x) else str(x) for x in col])
        else:
            columns.append(
                [_fmt_number(_epw_value(fld, float(x)), fld.fmt, fld.missing) for x in col]
            )
    return [",".join(row) for row in zip(*columns, strict=True)]


def _isnull(x: object) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def write_epw(epw: EpwFile, path: str | Path | None = None, *, check: bool = True) -> str:
    """Render ``epw`` as EPW text; also write it to ``path`` (UTF-8, ``\\n`` newlines) if given.

    ``check=False`` skips :func:`validate` (for hand-sized examples that are not whole days).
    """
    if check:
        validate(epw)
    text = NEWLINE.join([*header_lines(epw.header), *data_lines(epw)]) + NEWLINE
    if path is not None:
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    return text
