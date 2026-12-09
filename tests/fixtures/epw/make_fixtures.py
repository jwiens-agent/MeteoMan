"""Generate the hand-built EPW fixtures of T6 (run from the repo root: ``python <this file>``).

Everything is synthetic: no real third-party file is copied. The generated files are committed,
so this script is only needed to change them.

- ``tmyx_small.epw``: TMYx layout. One data period per sampled day of each month, every month
  from a different year, COMMENTS 1 naming TMYx, CRLF line ends, a UTF-8 BOM, trailing commas
  on every line, and extra header comment lines. 12 days x 24 hours.
- ``real_year_small.epw``: one real, contiguous day period; nothing typical about it.
- ``malformed/*.epw``: eight files, each broken in one specific way.
"""

from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).parent

LOCATION = "LOCATION,Testville,ZZ,XXX,Hand built,999999,45.5,-100.25,-6.0,300.0"
GROUND = "GROUND TEMPERATURES,1,0.5,1.4,1800.0,1200.0,1.00,2.00,3.00,4.00,5.00,6.00,7.00,8.00,9.00,10.00,11.00,12.00"  # noqa: E501
FLAGS = "A7A7A7A7?9A7A5A5?9?9?9?9A7A7A7A7?9?9?9?9?9?9"
# Field order: see meteoman.epw.fields.FIELDS (35 fields).
TAIL = "99999,9,999999999,999,0.999,999,99,999,0.0,1"


def row(year: int, month: int, day: int, hour: int, *, rh: str = "50", flags: str = FLAGS) -> str:
    db = f"{-5.0 + hour * 0.5:.1f}"
    return (
        f"{year},{month},{day},{hour},60,{flags},{db},-9.0,{rh},99000,9999,9999,9999,"
        f"0,0,0,999999,999999,999999,9999,180,2.5,5,5,9999,{TAIL}"
    )


def day_rows(year: int, month: int, day: int, **kw: str) -> list[str]:
    return [row(year, month, day, h, **kw) for h in range(1, 25)]


def header(
    periods: str, comments1: str = "Hand-built 1-day example", leap: str = "No"
) -> list[str]:
    return [
        LOCATION,
        "DESIGN CONDITIONS,0",
        "TYPICAL/EXTREME PERIODS,0",
        GROUND,
        f"HOLIDAYS/DAYLIGHT SAVINGS,{leap},0,0,0",
        f"COMMENTS 1,{comments1}",
        "COMMENTS 2,Synthetic test data",
        periods,
    ]


def write(path: Path, lines: list[str], *, eol: str = "\n", bom: bool = False, comma: bool = False):
    if comma:
        lines = [x + "," for x in lines]
    body = eol.join(lines) + eol
    path.parent.mkdir(exist_ok=True)
    path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + body.encode("utf-8"))


def one_day() -> list[str]:
    """Base file: one real day, 1/1, 2023-01-01 was a Sunday."""
    return [*header("DATA PERIODS,1,1,Data,Sunday,1/1,1/1"), *day_rows(2023, 1, 1)]


def tmyx() -> list[str]:
    days = [(1, 2004), (2, 2011), (3, 1998), (4, 2016), (5, 2007), (6, 2001)]
    days += [(7, 2013), (8, 2009), (9, 2018), (10, 2005), (11, 1999), (12, 2012)]
    periods = ["DATA PERIODS,12,1"]
    rows: list[str] = []
    for month, year in days:
        periods.append(f"Typical,Sunday,{month}/15,{month}/15")
        rows += day_rows(year, month, 15)
    head = header(",".join(periods), comments1="Typical Meteorological Year TMYx 2004-2018")
    extra = ["COMMENTS 3,Extra note line from the converter", "! free-text header line"]
    return [*head[:7], *extra, head[7], *rows]


def main() -> None:
    write(HERE / "tmyx_small.epw", tmyx(), eol="\r\n", bom=True, comma=True)
    write(HERE / "real_year_small.epw", one_day())

    base = one_day()  # header = 8 lines, data rows start at line 9
    m = HERE / "malformed"

    def broken(name: str, lines: list[str]) -> None:
        write(m / name, lines)

    # 1. a data row with 34 fields (line 20)
    lines = list(base)
    lines[19] = ",".join(lines[19].split(",")[:34])
    broken("01_short_row.epw", lines)
    # 2. a non-numeric dry-bulb temperature (line 12)
    lines = list(base)
    parts = lines[11].split(",")
    parts[6] = "abc"
    lines[11] = ",".join(parts)
    broken("02_non_numeric.epw", lines)
    # 3. relative humidity 250 % (line 15)
    lines = list(base)
    lines[14] = row(2023, 1, 1, 7, rh="250")
    broken("03_out_of_range.epw", lines)
    # 4. truncated after 20 data rows
    broken("04_truncated.epw", base[: 8 + 20])
    # 5. hour 5 appears twice (line 14 repeats hour 5)
    lines = list(base)
    lines[13] = lines[12]
    broken("05_duplicate_hour.epw", lines)
    # 6. hour 7 is missing
    lines = list(base)
    del lines[14]
    broken("06_missing_hour.epw", lines)
    # 7. LOCATION latitude is not a number (line 1)
    lines = list(base)
    lines[0] = lines[0].replace("45.5", "north")
    broken("07_bad_location.epw", lines)
    # 8. DATA PERIODS names a day that does not exist (line 8)
    lines = list(base)
    lines[7] = "DATA PERIODS,1,1,Data,Funday,1/1,1/1"
    broken("08_bad_data_period.epw", lines)


if __name__ == "__main__":
    main()
