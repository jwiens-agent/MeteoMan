"""EPW reader.

Parses the EnergyPlus weather-file layout written by :mod:`meteoman.epw.writer` and by third
parties (TMYx, IWEC, CWEC ...). It is tolerant of CRLF or CR line ends, a UTF-8 byte-order
mark, trailing commas on any line, unknown or extra header records (for example more
``COMMENTS`` lines) and blank lines. Input is only ever split on commas and matched against a
number pattern: nothing is evaluated, imported or unpickled (see :mod:`meteoman.epw.validate`).

Every problem raises :class:`~meteoman.epw.validate.EpwValidationError` naming the line, and
the field where there is one.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import pandas as pd

from meteoman.epw import fields as f
from meteoman.epw.model import (
    WEEKDAYS,
    DataPeriod,
    EpwFile,
    EpwHeader,
    EpwLocation,
    GroundTemperatureLayer,
)
from meteoman.epw.validate import EpwValidationError, check_sequence, parse_data_row

_DATE = re.compile(r"\s*(\d{1,2})\s*/\s*(\d{1,2})\s*")
_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_LINE_END = re.compile(r"\r\n|\r|\n")
_INT_COLUMNS = (f.YEAR, f.MONTH, f.DAY, f.HOUR, f.MINUTE)
_MAX_BYTES = 64 * 1024 * 1024


def decode(source: str | bytes) -> str:
    """Text of ``source``: UTF-8 (BOM removed), falling back to Latin-1 for old files."""
    if isinstance(source, bytes):
        if len(source) > _MAX_BYTES:
            raise EpwValidationError(f"file is larger than {_MAX_BYTES // (1024 * 1024)} MB")
        try:
            text = source.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = source.decode("latin-1")
    elif isinstance(source, str):
        text = source
    else:
        raise TypeError("read_epw needs str or bytes")
    if "\x00" in text:
        raise EpwValidationError("file contains NUL bytes; this is not a text EPW file", line=1)
    return text.lstrip("\ufeff")


def _tokens(line: str) -> list[str]:
    """Comma-split ``line``, dropping trailing empty fields (trailing commas)."""
    toks = [t.strip() for t in line.split(",")]
    while toks and not toks[-1]:
        toks.pop()
    return toks


def _num(tok: str, what: str, line: int) -> float:
    if not _NUMBER.fullmatch(tok.strip()):
        raise EpwValidationError(f"{tok.strip()!r} is not a number", line=line, field=what)
    x = float(tok)
    if not math.isfinite(x):
        raise EpwValidationError(f"{tok.strip()!r} is not a finite number", line=line, field=what)
    return x


def _int(tok: str, what: str, line: int) -> int:
    """A finite whole number; ``1`` and ``1.0`` are accepted, ``1.5`` and ``1e999`` are not."""
    x = _num(tok, what, line)
    if x != int(x):
        raise EpwValidationError(f"{tok.strip()!r} is not a whole number", line=line, field=what)
    return int(x)


def _location(toks: list[str], line: int) -> EpwLocation:
    if len(toks) < 10:
        raise EpwValidationError(
            f"LOCATION needs 10 fields (city, region, country, source, WMO, latitude, "
            f"longitude, time zone, elevation) but has {len(toks)}",
            line=line,
        )
    lat = _num(toks[6], "latitude", line)
    lon = _num(toks[7], "longitude", line)
    tz = _num(toks[8], "time zone", line)
    elev = _num(toks[9], "elevation", line)
    if not -90 <= lat <= 90:
        raise EpwValidationError(
            f"latitude {lat:g} is outside -90..90", line=line, field="latitude"
        )
    if not -180 <= lon <= 180:
        raise EpwValidationError(
            f"longitude {lon:g} is outside -180..180", line=line, field="longitude"
        )
    if not -14 <= tz <= 14:
        raise EpwValidationError(
            f"time zone {tz:g} is outside -14..14", line=line, field="time zone"
        )
    return EpwLocation(toks[1], toks[2], toks[3], toks[4], toks[5], lat, lon, tz, elev)


def _ground(toks: list[str], line: int) -> list[GroundTemperatureLayer]:
    if len(toks) < 2:
        return []
    n = _int(toks[1], "number of ground layers", line)
    if n < 0 or len(toks) < 2 + 16 * n:
        raise EpwValidationError(
            f"GROUND TEMPERATURES announces {n} layer(s) of 16 values each but has "
            f"{max(len(toks) - 2, 0)} values",
            line=line,
        )
    layers = []
    for i in range(n):
        raw = toks[2 + 16 * i : 2 + 16 * (i + 1)]
        # Real files leave conductivity/density/specific heat (fields 2-4) blank; EnergyPlus
        # ignores them, so a blank reads as None. Depth and the 12 monthly means are required.
        v: list[float | None] = [
            None if (not t.strip() and 1 <= j <= 3) else _num(t, f"ground layer {i + 1}", line)
            for j, t in enumerate(raw)
        ]
        layers.append(GroundTemperatureLayer(v[0], v[1], v[2], v[3], tuple(v[4:])))  # type: ignore[arg-type]
    return layers


def _periods(toks: list[str], line: int) -> tuple[list[DataPeriod], int]:
    if len(toks) < 3:
        raise EpwValidationError("DATA PERIODS needs a count and records per hour", line=line)
    n = _int(toks[1], "number of data periods", line)
    rph = _int(toks[2], "records per hour", line)
    if n < 1 or len(toks) < 3 + 4 * n:
        raise EpwValidationError(
            f"DATA PERIODS announces {n} period(s) of 4 values each but has "
            f"{max(len(toks) - 3, 0)} values",
            line=line,
        )
    if rph != 1:
        raise EpwValidationError(
            f"{rph} records per hour is not supported (only hourly files)",
            line=line,
            field="records per hour",
        )
    out = []
    for i in range(n):
        name, weekday, start, end = toks[3 + 4 * i : 7 + 4 * i]
        day = weekday.strip().capitalize()
        if day not in WEEKDAYS:
            raise EpwValidationError(
                f"{weekday!r} is not a weekday name", line=line, field=f"period {i + 1} start day"
            )
        dates = []
        for label, text in (("start date", start), ("end date", end)):
            m = _DATE.fullmatch(text)
            if not m:
                raise EpwValidationError(
                    f"{text!r} is not a month/day date", line=line, field=f"period {i + 1} {label}"
                )
            dates.append((int(m.group(1)), int(m.group(2))))
        try:
            out.append(DataPeriod(dates[0], dates[1], day, name, rph))
            out[-1].n_days(True)  # rejects impossible dates such as 2/30
        except ValueError as exc:
            raise EpwValidationError(f"bad data period {i + 1}: {exc}", line=line) from None
    return out, rph


def _free_text(raw: str) -> str:
    """Text after the first comma of a record, trailing commas and blanks removed."""
    head, sep, rest = raw.partition(",")
    return rest.strip().rstrip(",").strip() if sep else ""


def read_epw(source: str | bytes, *, check_rows: bool = True) -> EpwFile:
    """Parse EPW text or bytes into an :class:`EpwFile`.

    ``check_rows=False`` skips only the check that the data rows exactly cover the data periods
    (for hand-sized examples such as the 3-row golden file); every row is still validated.
    """
    lines = _LINE_END.split(decode(source))
    location: EpwLocation | None = None
    leap = False
    seen_holidays = False
    comments = {"1": "", "2": ""}
    design = typical = "0"
    ground: list[GroundTemperatureLayer] = []
    periods: list[DataPeriod] = []
    period_line = 0

    # --- header: everything up to and including DATA PERIODS -------------------------------
    first_data = None
    for i, raw in enumerate(lines):
        n = i + 1
        if not raw.strip(" \t,"):
            continue
        name = raw.partition(",")[0].strip().upper()
        if name == "LOCATION":
            location = _location(_tokens(raw), n)
        elif name == "DESIGN CONDITIONS":
            design = _free_text(raw) or "0"
        elif name == "TYPICAL/EXTREME PERIODS":
            typical = _free_text(raw) or "0"
        elif name == "GROUND TEMPERATURES":
            ground = _ground(_tokens(raw), n)
        elif name == "HOLIDAYS/DAYLIGHT SAVINGS":
            toks = _tokens(raw)
            word = toks[1].strip().lower() if len(toks) > 1 else ""
            if word not in ("yes", "no"):
                raise EpwValidationError(
                    f"leap year observed must be Yes or No, found {word!r}",
                    line=n,
                    field="leap year observed",
                )
            leap, seen_holidays = word == "yes", True
        elif name in ("COMMENTS 1", "COMMENTS 2"):
            key = name[-1]
            if not comments[key]:  # extra copies of the same record are ignored
                comments[key] = _free_text(raw)
        elif name == "DATA PERIODS":
            periods, _ = _periods(_tokens(raw), n)
            period_line = n
            first_data = i + 1
            break
        # anything else in the header (COMMENTS 3, notes, ...) is ignored
    if first_data is None:
        raise EpwValidationError(
            f"no DATA PERIODS record found (read {len(lines)} lines)", line=len(lines)
        )
    if location is None:
        raise EpwValidationError("no LOCATION record found before DATA PERIODS", line=period_line)
    if not seen_holidays:
        leap = False

    # --- data rows -------------------------------------------------------------------------
    rows: list[list[float | str]] = []
    row_lines: list[int] = []
    for i in range(first_data, len(lines)):
        raw = lines[i]
        if not raw.strip(" \t,"):
            continue
        rows.append(parse_data_row(raw.split(","), i + 1))
        row_lines.append(i + 1)
    if not rows:
        raise EpwValidationError("the file has no data rows", line=period_line)

    data = _frame(rows)
    if check_rows:
        keys = list(
            zip(
                data[f.MONTH].astype(int),
                data[f.DAY].astype(int),
                data[f.HOUR].astype(int),
                strict=True,
            )
        )
        last_line = row_lines[-1]
        check_sequence(keys, row_lines, periods, leap, last_line=last_line, period_line=period_line)

    header = EpwHeader(
        location=location,
        data_periods=periods,
        leap_year_observed=leap,
        comments_1=comments["1"],
        comments_2=comments["2"],
        design_conditions_raw=design,
        typical_extreme_raw=typical,
        ground_temperatures=ground,
    )
    return EpwFile(header=header, data=data)


def _frame(rows: list[list[float | str]]) -> pd.DataFrame:
    """Column-wise DataFrame in ``fields.COLUMNS`` order; same dtypes the builder produces."""
    out: dict[str, object] = {}
    for j, fld in enumerate(f.FIELDS):
        col = [r[j] for r in rows]
        if fld.column in _INT_COLUMNS:
            out[fld.column] = pd.Series(col, dtype="float64").astype("int64")
        elif fld.column == f.DATA_FLAGS:
            out[fld.column] = pd.Series(col, dtype=object)
        elif fld.column == f.PRESENT_WEATHER_CODES:
            out[fld.column] = pd.Series(col, dtype=object)
        else:
            out[fld.column] = pd.Series(col, dtype="float64")
    return pd.DataFrame(out, columns=list(f.COLUMNS))


def read_epw_file(path: str | Path, *, check_rows: bool = True) -> EpwFile:
    """:func:`read_epw` on the bytes of a file."""
    return read_epw(Path(path).read_bytes(), check_rows=check_rows)


def epw_equal(a: EpwFile, b: EpwFile) -> bool:
    """True when headers are equal and the data tables hold the same values (NaN == NaN).

    ``EpwFile`` holds a DataFrame, so ``==`` on two files is not usable; this is the comparison
    used for ``read(write(x)) == x``.
    """
    if a.header != b.header or list(a.data.index) != list(b.data.index):
        return False
    for c in f.COLUMNS:
        x, y = a.data[c], b.data[c]
        if len(x) != len(y):
            return False
        for p, q in zip(x, y, strict=True):
            p_nan = isinstance(p, float) and math.isnan(p)
            q_nan = isinstance(q, float) and math.isnan(q)
            if p_nan != q_nan or (not p_nan and p != q):
                return False
    return True
