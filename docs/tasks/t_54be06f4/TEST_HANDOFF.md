# T6 test handoff: EPW reader, validation, typical-year detection

Card t_54be06f4. Branch `feat/t6-epw-reader`. Do not pin counts: take them from the final head's CI run.

## Setup

```
git fetch origin && git checkout feat/t6-epw-reader
uv sync --locked
```

Full suite and lint (run exactly this before pushing anything):

```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
```

Expected: every command exits 0, no failures. The new tests are `tests/unit/epw/test_reader.py`, `test_typical.py`, `test_convert.py`.

## Public API (import from the submodules; only `to_hourly` is re-exported from `meteoman.epw`)

- `meteoman.epw.reader.read_epw(text_or_bytes, *, check_rows=True) -> EpwFile`, `read_epw_file(path)`, `epw_equal(a, b)`
- `meteoman.epw.validate.EpwValidationError` (has `.line`, `.field`; subclass of `ValueError`)
- `meteoman.epw.typical.detect_typical(epw) -> TypicalVerdict(is_typical, reasons, codes)`
- `meteoman.epw.to_hourly(epw) -> (Site, HourlyData)`

`EpwFile` holds a DataFrame, so `==` cannot be used on it; "read(write(x)) == x" is checked with `epw_equal`.
`check_rows=False` skips only the "rows cover the data periods exactly" check, as `write_epw(check=False)` does for the 3-row golden.

## Test cases

Run each snippet with `uv run python - <<'E' ... E` or in `uv run python`. Fixtures are in `tests/fixtures/epw/`.

### 1. Round trip on the T5 goldens (AC: read(write(x)) == x)
```
from pathlib import Path
from meteoman.epw import write_epw
from meteoman.epw.reader import read_epw, epw_equal
t = Path("tests/fixtures/epw/golden_3row.epw").read_text()
y = read_epw(t, check_rows=False)
print(write_epw(y, check=False) == t)                                    # True
print(epw_equal(y, read_epw(write_epw(y, check=False), check_rows=False)))  # True
```
Also covered by pytest: full 8760-row and 8784-row (leap) years written and read back byte-identically (`test_full_year_round_trip_exact`).

### 2. Third-party-style TMYx-layout fixture is typical, with both reasons
```
from meteoman.epw.reader import read_epw_file
from meteoman.epw.typical import detect_typical
v = detect_typical(read_epw_file("tests/fixtures/epw/tmyx_small.epw"))
print(v.is_typical, v.codes); print(*v.reasons, sep="\n")
```
Expected: `True ('name', 'month_years')`; reasons: `COMMENTS 1 mentions 'TMYx', ...` and `the months come from different years: 1/2004 is followed by 2/2011`.
The file has a UTF-8 BOM, CRLF line ends, a trailing comma on every line, `COMMENTS 3` and a `!` line in the header, and 12 data periods (one day per month, each month a different year). Check with `head -c 3 tests/fixtures/epw/tmyx_small.epw | xxd` (starts `efbbbf`).
Also: `real_year_small.epw` must give `is_typical False`, no reasons.

### 3. Eight malformed fixtures: message names the line (and field)
```
from pathlib import Path
from meteoman.epw.reader import read_epw_file
from meteoman.epw.validate import EpwValidationError
for p in sorted(Path("tests/fixtures/epw/malformed").glob("*.epw")):
    try: read_epw_file(p)
    except EpwValidationError as e: print(p.name, "->", e)
```
Expected output, exactly:
```
01_short_row.epw -> line 20: expected 35 fields but found 34
02_non_numeric.epw -> line 12, field 7 (Dry Bulb Temperature): 'abc' is not a number
03_out_of_range.epw -> line 15, field 9 (Relative Humidity): value 250 is outside the valid range 0 to 110 (missing code is 999)
04_truncated.epw -> line 28: file ends after 20 data rows but the data periods imply 24; first missing hour is 01/01 hour 21
05_duplicate_hour.epw -> line 14: duplicate hour 01/01 hour 5 (already present)
06_missing_hour.epw -> line 15: missing hour: expected 01/01 hour 7 but found 01/01 hour 8
07_bad_location.epw -> line 1, field latitude: 'north' is not a number
08_bad_data_period.epw -> line 8, field period 1 start day: 'Funday' is not a weekday name
```
Open each file and confirm the named line really is the broken one.

### 4. Tolerance (solid depends on this)
Take `tests/fixtures/epw/real_year_small.epw` (LF, no BOM) and read each variant; all must read and be `epw_equal` to the plain read: CRLF, CR only, BOM (str and bytes), a comma at the end of every line (also `,,,`), no final newline, blank lines between lines, trailing spaces, extra header records (`COMMENTS 3`, `! text`, a second `COMMENTS 1`), lower-case `location`, Latin-1 bytes (`Zürich`). `test_tolerated_variants_read_identically` does all of these; reproduce one by hand, for example `read_epw(Path(...).read_bytes().replace(b"\n", b"\r\n"))`.

### 5. The reader never executes input
- Put `__import__('os').system('touch /tmp/pwned')` into a numeric field of a data row: expect `EpwValidationError ... is not a number`, and `/tmp/pwned` must not exist.
- Put the same text into `COMMENTS 1`: it is kept as plain text, nothing runs.
- `grep -nE "eval|exec|pickle|marshal|yaml|subprocess|__import__|read_csv|os\." src/meteoman/epw/{reader,validate,typical,convert}.py`: expect only words inside comments or docstrings (`never evaluates`, `no eval`, ...), no calls. `test_no_evaluating_or_unpickling_calls_in_the_epw_package` enforces this with `ast`.
- Numbers are accepted only if they match a plain decimal regular expression; `nan`, `inf`, `0x10`, `1_0`, `1e999x` are rejected (`test_non_numeric_tokens_are_rejected`).

### 6. `to_hourly`
```
from meteoman.epw import to_hourly
from meteoman.epw.reader import read_epw_file
site, h = to_hourly(read_epw_file("tests/fixtures/epw/real_year_small.epw"))
print(site); print(h.values.index[[0, -1]])
```
Expected: lat 45.5, lon -100.25, tz -6.0; index `2023-01-01 07:00 UTC` ... `2023-01-02 06:00 UTC` (hour 1 ends 01:00 local = 07:00 UTC; hour 24 is the next local midnight). Missing codes are NaN with flag `MISSING (9)`.

## Edge cases and failure paths (all in the pytest files)

- Empty input, header only, NUL bytes, non-str/bytes input.
- Header problems: bad leap Yes/No, short LOCATION, latitude/longitude/time zone out of range, ground-layer count mismatch, records per hour 2 (not supported), bad dates (`Jan 1`, `2/30`, start after end).
- Feb 29 with leap flag No: rejected with a line number; leap Yes: accepted (8784 rows).
- Extra non-empty field (36 fields), year missing code 9999, hour 0 or 25, month 13, wind direction 361.
- Rows out of order, hour outside the data periods.
- Typical detection: name hits (TMY, TMYx, TMY3, IWEC2, CWEC2020, TRY, "typical" any case, also in COMMENTS 2 and data-period names) and non-hits (`Tmy`, `TRYING`, `country entry`); a July-to-June real series is NOT typical; a backwards year or a skipped year is typical.

## Things to try beyond the repo tests

If you can download a public TMYx EPW, read it in your sandbox only (do not commit it): `read_epw_file(path)` should succeed, `detect_typical` should say typical with both reasons, and `to_hourly` should return 8760 rows. Report any real-world field that the range checks wrongly reject; the ranges are in `validate.RANGES`.

## Round 2 additions
- `tests/unit/epw/test_reader_realworld.py`: blank ground soil properties read as 0.0; LOCATION source `SRC-TMYx` triggers the name reason.
- Manual check (sandbox only, do not commit): download the San Francisco TMYx zip from climate.onebuilding.org, then `read_epw_file`, `detect_typical` (expect typical, reasons `name` and `month_years`) and `to_hourly` (expect 8760 rows).
