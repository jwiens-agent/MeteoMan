"""DDY reader: an IDF tokenizer plus IDD field validation for design-day files.

Reads ``Site:Location`` and ``SizingPeriod:DesignDay`` objects of any IDD-valid file (not only
the ones MeteoMan writes). Other objects are skipped and reported. A file with a syntax or
field error is rejected as a whole with a :class:`DdyParseError` that names a line and the IDD
field (rules: docs/PLAN.md §12.3). Written from scratch.
"""

from __future__ import annotations

import calendar
import math
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from meteoman.core.errors import MeteoManError
from meteoman.ddy.fields import (
    DESIGN_DAY_FIELDS,
    DESIGN_DAY_TYPE,
    SITE_LOCATION_FIELDS,
    SITE_LOCATION_TYPE,
    FieldSpec,
)


class DdyParseError(MeteoManError):
    """The file is not a readable DDY. ``str(e) == f"line {e.line}: {e.message}"``."""

    def __init__(self, line: int, message: str) -> None:
        super().__init__(f"line {line}: {message}")
        self.line = line
        self.message = message


@dataclass(frozen=True)
class FieldValue:
    text: str | None  # as written, trimmed; None = blank or omitted
    value: float | int | str | None  # parsed; the IDD default when blank
    is_default: bool  # True when blank/omitted and the IDD default was applied
    line: int | None  # line of the field text (of its delimiter when blank); None = omitted


@dataclass(frozen=True)
class ParsedLocation:
    line: int
    fields: Mapping[str, FieldValue]

    @property
    def name(self) -> str:
        return str(self.fields["name"].value)

    @property
    def latitude(self) -> float:
        return float(self.fields["latitude"].value or 0.0)

    @property
    def longitude(self) -> float:
        return float(self.fields["longitude"].value or 0.0)

    @property
    def time_zone(self) -> float:
        return float(self.fields["time_zone"].value or 0.0)

    @property
    def elevation(self) -> float:
        return float(self.fields["elevation"].value or 0.0)


@dataclass(frozen=True)
class ParsedDesignDay:
    index: int  # 0-based position in the file
    line: int
    fields: Mapping[str, FieldValue]

    @property
    def name(self) -> str:
        return str(self.fields["name"].value)


@dataclass(frozen=True)
class ParsedDdy:
    location: ParsedLocation | None
    days: tuple[ParsedDesignDay, ...] = ()
    ignored: tuple[tuple[str, int], ...] = ()  # (object type as written, line)
    notes: tuple[str, ...] = field(default_factory=tuple)


@dataclass
class _RawField:
    text: str
    line: int


@dataclass
class _RawObject:
    type: str
    line: int
    fields: list[_RawField]


_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_OBJECT_TYPES = {SITE_LOCATION_TYPE.lower(), DESIGN_DAY_TYPE.lower()}


def _decode(data: bytes) -> tuple[str, list[str]]:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
        except UnicodeDecodeError:
            continue
        if enc == "utf-8-sig":
            return text, []
        return text, [f"The file is not valid UTF-8; it was read as {enc}."]
    raise AssertionError("latin-1 decodes every byte")  # pragma: no cover


def _tokenize(text: str) -> list[_RawObject]:
    """Split IDF text into objects. ``!`` comments, ``,`` field and ``;`` object delimiters."""
    objects: list[_RawObject] = []
    line = 1
    in_comment = False
    buf: list[str] = []
    buf_line = 0  # line of the first non-blank character in buf
    last_delim_line = 0  # line of the previous ',' or ';'
    joined = False  # buf has non-blank text on both sides of a line break
    pending_break = False  # buf has a line break after its text
    current: _RawObject | None = None

    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for ch in text:
        if ch == "\n":
            line += 1
            in_comment = False
            if buf:
                buf.append(" ")
                pending_break = True
            continue
        if in_comment:
            continue
        if ch == "!":
            in_comment = True
            continue
        if ch in ",;":
            raw = _RawField("".join(buf).strip(), buf_line or line)
            if current is not None:
                # (a) the next object's type joined this field across a line break: ';' deleted.
                # (b) a field alone on a new line that is a known object type: ';' typed as ','.
                starts_line = bool(buf_line) and buf_line > last_delim_line
                if joined or (starts_line and raw.text.lower() in _OBJECT_TYPES):
                    raise DdyParseError(current.line, f"{current.type} has no closing ';'")
            buf, buf_line = [], 0
            joined = pending_break = False
            last_delim_line = line
            if current is None:
                current = _RawObject(raw.text, raw.line, [])
            else:
                current.fields.append(raw)
            if ch == ";":
                objects.append(current)
                current = None
            continue
        if not ch.isspace():
            if not buf_line:
                buf_line = line
            if pending_break:
                joined = True
            buf.append(ch)
        elif buf:
            buf.append(ch)
    if current is not None:
        raise DdyParseError(current.line, f"{current.type} has no closing ';'")
    tail = "".join(buf).strip()
    if tail:
        raise DdyParseError(buf_line, f"'{tail[:40]}' has no closing ';'")
    return objects


def _fmt(x: float) -> str:
    return f"{x:g}"


def _with_units(spec: FieldSpec) -> str:
    return f" {spec.units}" if spec.units else ""


def _convert(spec: FieldSpec, raw: _RawField) -> float | int | str:
    text, line = raw.text, raw.line
    name = spec.idd_name
    if spec.kind in ("alpha", "object-list"):
        return text
    if spec.kind == "choice":
        for choice in spec.choices:
            if choice.lower() == text.lower():
                return choice
        raise DdyParseError(
            line,
            f"{name} '{text}' is not one of the EnergyPlus choices: {', '.join(spec.choices)}",
        )
    if not _NUMBER.fullmatch(text):
        raise DdyParseError(line, f"{name} '{text}' is not a number{_with_units(spec)}")
    num = float(text)
    if not math.isfinite(num):
        raise DdyParseError(line, f"{name} {text} is not a finite number{_with_units(spec)}")
    value: float | int = num
    if spec.kind == "integer":
        exact = Decimal(text)  # exact: 7.0000000000000001 is not 7
        if exact != exact.to_integral_value():
            raise DdyParseError(line, f"{name} {text} must be a whole number")
        value = int(exact)
    unit = _with_units(spec)
    if spec.minimum is not None and num < spec.minimum:
        raise DdyParseError(
            line, f"{name} {text} is below the EnergyPlus minimum of {_fmt(spec.minimum)}{unit}"
        )
    if spec.maximum is not None:
        if spec.maximum_exclusive and num >= spec.maximum:
            raise DdyParseError(
                line,
                f"{name} {text} is not below the EnergyPlus maximum of {_fmt(spec.maximum)}{unit}",
            )
        if not spec.maximum_exclusive and num > spec.maximum:
            raise DdyParseError(
                line,
                f"{name} {text} is above the EnergyPlus maximum of {_fmt(spec.maximum)}{unit}",
            )
    return value


def _build_fields(
    obj: _RawObject, specs: tuple[FieldSpec, ...], type_name: str
) -> dict[str, FieldValue]:
    if len(obj.fields) > len(specs):
        extra = obj.fields[len(specs)]
        raise DdyParseError(
            extra.line,
            f"{type_name} has more fields than the IDD defines ({len(specs)}; "
            f"the last is {specs[-1].idd_name})",
        )
    out: dict[str, FieldValue] = {}
    for i, spec in enumerate(specs):
        raw = obj.fields[i] if i < len(obj.fields) else None
        if raw is None or not raw.text:
            if spec.required:
                raise DdyParseError(
                    obj.line, f"{type_name} is missing the required field {spec.idd_name}"
                )
            default = spec.default
            out[spec.key] = FieldValue(
                None, default, default is not None, raw.line if raw else None
            )
            continue
        out[spec.key] = FieldValue(raw.text, _convert(spec, raw), False, raw.line)
    return out


def read_ddy(data: bytes | str) -> ParsedDdy:
    """Parse DDY (IDF) text or bytes. Raises :class:`DdyParseError` for the whole file."""
    notes: list[str] = []
    if isinstance(data, bytes):
        text, notes = _decode(data)
    else:
        text = data.lstrip("\ufeff")
    objects = _tokenize(text)

    location: ParsedLocation | None = None
    days: list[ParsedDesignDay] = []
    ignored: list[tuple[str, int]] = []
    for obj in objects:
        kind = obj.type.lower()
        if kind == SITE_LOCATION_TYPE.lower():
            if location is not None:
                raise DdyParseError(
                    obj.line,
                    f"more than one {SITE_LOCATION_TYPE} (the first is on line {location.line})",
                )
            location = ParsedLocation(
                obj.line, _build_fields(obj, SITE_LOCATION_FIELDS, SITE_LOCATION_TYPE)
            )
        elif kind == DESIGN_DAY_TYPE.lower():
            fields = _build_fields(obj, DESIGN_DAY_FIELDS, DESIGN_DAY_TYPE)
            month = fields["month"].value
            dom = fields["day_of_month"].value
            assert isinstance(month, int) and isinstance(dom, int)
            if dom > calendar.monthrange(2023, month)[1]:  # 2023: a non-leap year
                raise DdyParseError(
                    fields["day_of_month"].line or obj.line,
                    f"Day of Month {dom} is not valid for Month {month}",
                )
            days.append(ParsedDesignDay(len(days), obj.line, fields))
        else:
            ignored.append((obj.type, obj.line))

    if not days:
        raise DdyParseError(1, f"the file has no {DESIGN_DAY_TYPE} object")

    if ignored:
        counts: Counter[str] = Counter()
        first: dict[str, str] = {}
        for t, _ in ignored:
            counts[t.lower()] += 1
            first.setdefault(t.lower(), t)
        parts = ", ".join(f"{first[k]} ({n})" for k, n in counts.items())
        notes.append(f"Ignored {len(ignored)} other object(s): {parts}.")
    by_name: dict[str, list[ParsedDesignDay]] = {}
    for d in days:
        by_name.setdefault(d.name.lower(), []).append(d)
    msgs = [
        f"'{ds[0].name}' on lines {', '.join(str(d.line) for d in ds)}"
        for ds in by_name.values()
        if len(ds) > 1
    ]
    if msgs:
        notes.append("Duplicate design day names: " + "; ".join(msgs) + ".")
    return ParsedDdy(location, tuple(days), tuple(ignored), tuple(notes))
