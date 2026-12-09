"""EPW validation: the error type, strict number parsing, value ranges and row-sequence checks.

Everything here works on text tokens with a regular expression and ``float()`` of an
already-matched token. Nothing in the reader ever evaluates input (no ``eval``, ``exec``,
``pickle``, ``yaml.load`` or similar).

Ranges follow the "EPW Data Dictionary" of the EnergyPlus Auxiliary Programs document. A value
equal to the field's missing code (:mod:`meteoman.epw.fields`, PLAN D15) is accepted and becomes
NaN; it is not range-checked.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator, Sequence
from datetime import date, timedelta

from meteoman.core import variables as v
from meteoman.core.errors import MeteoManError
from meteoman.epw import fields as f
from meteoman.epw.model import DataPeriod


class EpwValidationError(MeteoManError, ValueError):
    """The text is not a usable EPW. Names the line (1-based) and the field when known."""

    def __init__(self, message: str, *, line: int | None = None, field: str | None = None) -> None:
        self.line = line
        self.field = field
        self.detail = message
        where = []
        if line is not None:
            where.append(f"line {line}")
        if field is not None:
            where.append(f"field {field}")
        super().__init__((", ".join(where) + ": " if where else "") + message)


_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")

#: Accepted range (inclusive) per column. Year/month/day/hour/minute are always range-checked.
RANGES: dict[str, tuple[float, float]] = {
    f.YEAR: (1700, 2200),
    f.MONTH: (1, 12),
    f.DAY: (1, 31),
    f.HOUR: (1, 24),
    f.MINUTE: (0, 60),
    v.DRY_BULB: (-70.0, 70.0),
    v.DEW_POINT: (-70.0, 70.0),
    v.REL_HUMIDITY: (0, 110),
    v.PRESSURE: (31000, 120000),
    v.ETR_HORIZ: (0, 9999),
    v.ETR_DNI: (0, 9999),
    v.HORIZ_IR: (0, 9999),
    v.GHI: (0, 9999),
    v.DNI: (0, 9999),
    v.DHI: (0, 9999),
    v.GH_ILLUM: (0, 999999),
    v.DN_ILLUM: (0, 999999),
    v.DH_ILLUM: (0, 999999),
    v.ZEN_LUM: (0, 99999),  # real TMYx files exceed 9999; 9999 stays the missing code
    v.WIND_DIR: (0, 360),
    v.WIND_SPEED: (0, 40),
    v.TOTAL_SKY: (0, 10),
    v.OPAQUE_SKY: (0, 10),
    v.VISIBILITY: (0, 9999),
    v.CEILING: (0, 99999),
    f.PRESENT_WEATHER_OBS: (0, 9),
    f.PRECIPITABLE_WATER: (0, 999),
    f.AEROSOL_OPTICAL_DEPTH: (0, 1),
    v.SNOW_DEPTH: (0, 999),
    f.DAYS_SINCE_SNOW: (0, 99),
    f.ALBEDO: (0, 1),
    v.PRECIP: (0, 999),
    f.PRECIP_QUANTITY: (0, 99),
}

#: Most hourly rows one file may span: a leap year.
_MAX_HOURS = 8784

#: Columns that cannot be missing (they locate the row in time).
_TIME_COLUMNS = (f.YEAR, f.MONTH, f.DAY, f.HOUR, f.MINUTE)


def field_label(fld: f.EpwField) -> str:
    return f"{fld.number} ({fld.name})"


def parse_number(token: str, fld: f.EpwField, line: int) -> float:
    """``token`` as a float, or raise naming the line and field. NaN/inf are not numbers."""
    text = token.strip()
    if not _NUMBER.fullmatch(text):
        raise EpwValidationError(
            f"{token.strip()!r} is not a number", line=line, field=field_label(fld)
        )
    x = float(text)
    if not math.isfinite(x):
        raise EpwValidationError(
            f"{text!r} is not a finite number", line=line, field=field_label(fld)
        )
    return x


def parse_data_row(tokens: Sequence[str], line: int) -> list[float | str]:
    """Convert the 35 tokens of one data row; missing codes become NaN (``float('nan')``).

    The flags (field 6) and present-weather codes (field 28) stay strings. Raises
    :class:`EpwValidationError` for a wrong field count, a non-number or an out-of-range value.
    """
    n = len(f.FIELDS)
    toks = list(tokens)
    while len(toks) > n and not toks[-1].strip():  # trailing commas
        toks.pop()
    if len(toks) != n:
        raise EpwValidationError(f"expected {n} fields but found {len(toks)}", line=line)
    out: list[float | str] = []
    for fld, tok in zip(f.FIELDS, toks, strict=True):
        if fld.column == f.DATA_FLAGS:
            out.append(tok.strip())
            continue
        if fld.column == f.PRESENT_WEATHER_CODES:
            text = tok.strip()
            out.append(float("nan") if text in ("", fld.missing) else text)
            continue
        x = parse_number(tok, fld, line)
        if fld.column not in _TIME_COLUMNS and x == float(fld.missing):
            out.append(float("nan"))
            continue
        if fld.column in _TIME_COLUMNS and x != int(x):
            raise EpwValidationError(
                f"{tok.strip()!r} is not a whole number", line=line, field=field_label(fld)
            )
        lo, hi = RANGES[fld.column]
        if not lo <= x <= hi:
            raise EpwValidationError(
                f"value {tok.strip()} is outside the valid range {lo:g} to {hi:g}"
                + (f" (missing code is {fld.missing})" if fld.missing else ""),
                line=line,
                field=field_label(fld),
            )
        out.append(x)
    return out


def expected_days(periods: Sequence[DataPeriod], leap: bool) -> Iterator[tuple[int, int]]:
    """(month, day) of every day the data periods cover, in order (Feb 29 only when ``leap``)."""
    for p in periods:
        day = date(2000, *p.start)  # leap reference year
        last = date(2000, *p.end)
        one = timedelta(days=1)
        while day <= last:
            if leap or (day.month, day.day) != (2, 29):
                yield day.month, day.day
            day += one


def check_sequence(
    keys: Sequence[tuple[int, int, int]],
    lines: Sequence[int],
    periods: Sequence[DataPeriod],
    leap: bool,
    *,
    last_line: int,
    period_line: int | None = None,
) -> None:
    """Check the (month, day, hour) of every row against the data periods, in order.

    ``keys[i]`` is row ``i``'s (month, day, hour) and ``lines[i]`` its 1-based line number.
    Reports the first duplicate hour, missing hour, out-of-order row, extra rows or truncation.
    """
    total_days = 0
    for p in periods:
        try:
            total_days += p.n_days(leap)
        except ValueError:  # e.g. a period starting on Feb 29 in a non-leap calendar
            total_days += p.n_days(True)
    if total_days * 24 > _MAX_HOURS:
        raise EpwValidationError(
            f"the data periods cover {total_days} days ({total_days * 24} hourly rows), more "
            f"than one year (at most {_MAX_HOURS} rows)",
            line=period_line,
            field="data periods",
        )
    expected = [(m, d, h) for (m, d) in expected_days(periods, leap) for h in range(1, 25)]
    position = {k: i for i, k in enumerate(expected)}
    seen: set[tuple[int, int, int]] = set()
    for i, key in enumerate(keys):
        label = f"{key[0]:02d}/{key[1]:02d} hour {key[2]}"
        if i >= len(expected):
            raise EpwValidationError(
                f"unexpected extra row {label}: the data periods cover only {len(expected)} "
                f"hourly rows (leap flag {'Yes' if leap else 'No'})",
                line=lines[i],
            )
        want = expected[i]
        if key == want:
            seen.add(key)
            continue
        wlabel = f"{want[0]:02d}/{want[1]:02d} hour {want[2]}"
        if key in seen:
            raise EpwValidationError(f"duplicate hour {label} (already present)", line=lines[i])
        if key not in position:
            raise EpwValidationError(
                f"hour {label} is not covered by the data periods (expected {wlabel}); "
                f"Feb 29 needs HOLIDAYS/DAYLIGHT SAVINGS leap flag Yes",
                line=lines[i],
            )
        if position[key] > i:
            raise EpwValidationError(
                f"missing hour: expected {wlabel} but found {label}", line=lines[i]
            )
        raise EpwValidationError(f"hour {label} is out of order (expected {wlabel})", line=lines[i])
    if len(keys) < len(expected):
        want = expected[len(keys)]
        raise EpwValidationError(
            f"file ends after {len(keys)} data rows but the data periods imply {len(expected)}; "
            f"first missing hour is {want[0]:02d}/{want[1]:02d} hour {want[2]}",
            line=last_line,
        )
