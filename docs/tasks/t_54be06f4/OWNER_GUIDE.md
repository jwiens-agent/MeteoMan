# T6 owner guide: reading EPW files back in

## What changed and why

MeteoMan could already write EPW weather files (T5). T6 adds the other direction: it reads an EPW, including ones made by other people (TMYx, IWEC and so on), checks it, says whether it is a "typical year" file, and converts it to the hourly data the rest of MeteoMan uses. The web tool's EPW upload and the design-day (DDY) product from an uploaded file depend on this. A typical-year file is an average built from months of different years, so design extremes taken from it are too mild; the tool must warn about that (SPEC AC6).

## Try it on the Mac

```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan
git fetch origin && git checkout feat/t6-epw-reader
uv sync --locked
uv run python
```
```
from meteoman.epw.reader import read_epw_file
from meteoman.epw.typical import detect_typical
from meteoman.epw import to_hourly
e = read_epw_file("tests/fixtures/epw/tmyx_small.epw")
print(detect_typical(e))          # typical, two reasons
site, hourly = to_hourly(e)
print(site.name, len(hourly.values))
```

Manual checks:

1. The print of `detect_typical` shows `is_typical=True` with two reasons: the comment mentions TMYx, and the months come from different years. Expected.
2. Read `tests/fixtures/epw/real_year_small.epw` the same way: `is_typical=False`.
3. Break a file: copy `tests/fixtures/epw/real_year_small.epw` to `/tmp/x.epw`, replace the seventh comma-separated value (field 7, Dry Bulb Temperature) on line 12 (the fourth data row) with `abc`, then read it. Expected: `line 12, field 7 (Dry Bulb Temperature): 'abc' is not a number`.
4. Look at the eight broken files in `tests/fixtures/epw/malformed/`; each one fails with a message that names the line (listed in TEST_HANDOFF.md).
5. Run everything: `uv run pytest -q`. Everything should pass.

## Files worth reading, in order

1. `src/meteoman/epw/validate.py`: the error type, the strict number reader, the allowed value ranges (from the EnergyPlus dictionary) and the hour-by-hour check against the data periods.
2. `src/meteoman/epw/reader.py`: header parsing (tolerant of Windows line ends, BOM, trailing commas, extra comment lines) and data rows.
3. `src/meteoman/epw/typical.py`: the two typical-year tests.
4. `src/meteoman/epw/convert.py`: `to_hourly`, the reverse of the T5 builder.
5. `tests/unit/epw/test_reader.py`, `test_typical.py`, `test_convert.py`: what is checked.
6. `tests/fixtures/epw/make_fixtures.py`: how the hand-built fixtures are made (all synthetic; no real third-party file was copied).

## Decisions worth knowing

- Nothing in the reader evaluates input: lines are split on commas and numbers must match a plain decimal pattern. A test scans the source for `eval`, `exec`, `pickle` and similar.
- Missing-value codes (9999, 999, 99.9 and so on) become NaN. Values outside the dictionary ranges are errors, not silently accepted.
- A file is "typical" if COMMENTS 1/2, a data-period name or the LOCATION source field (the fourth LOCATION value, e.g. `SRC-TMYx`) has TMY, TMYx, TMY3, IWEC, CWEC, TRY (upper case, whole word) or "typical", or if months come from different years in a way a real calendar series cannot (the year changes anywhere but December to January, or goes backwards). A real July-to-June file is not flagged.
- The comparison `read(write(x)) == x` uses `epw_equal`, because an `EpwFile` holds a DataFrame and `==` does not work on it. The writer rounds values (for example dry bulb to 1 decimal), so `write(read(text)) == text` holds only for text that MeteoMan itself wrote (already rounded), and `read(write(x))` equals `x` (by `epw_equal`) for files read from such text. It is not claimed for arbitrary third-party files, whose extra precision is rounded on writing.
- `read_epw(..., check_rows=False)` exists only to read the 3-row golden, the same way the writer has `check=False`.

## Known limits

- Only hourly files (1 record per hour) are supported; others are rejected with a message naming the line.
- Flags from third-party files are read by their source letter (A observed, B/F interpolated, D derived, anything else modelled); MeteoMan's own flags read back approximately, since several share one code (`E8`).
- `design_conditions_raw` and the typical/extreme periods are kept as raw text, as in T5; ground temperatures are parsed.
- No real third-party file is committed or used by the test suite. The tester read one real San Francisco TMYx file in a sandbox (round 2), which is how the gaps below were found; other real files (other regions, IWEC, CWEC) have not been tried and may need the ranges loosened.

## Round 2: real third-party files
A real San Francisco TMYx file (downloaded in the sandbox, never committed) exposed three gaps, now fixed:
- Blank soil properties in GROUND TEMPERATURES (`.5,,,,11.57,...`) read as 0.0. EnergyPlus ignores them.
- Zenith Luminance may exceed 9999 in real data; the upper bound is now 99999 and 9999 stays the missing code.
- The TMYx name is only in the LOCATION source (`SRC-TMYx`) in real files, so that field now counts for the name reason.
The real file now reads, is typical with both reasons, and gives 8760 hourly rows.

## Round 1 fixes (architect review)
- Whole numbers and finite numbers: year, month, day, hour and minute in data rows, and the counts in DATA PERIODS (number of periods, records per hour) and GROUND TEMPERATURES (number of layers), must be whole. `1` and `1.0` are accepted; `1.5` and `1e999` are rejected with an error naming the line and field. Every header number (latitude, longitude, time zone, elevation, ground values) must be finite. No raw `OverflowError`/`ValueError` escapes `read_epw`.
- Bounded row check: before listing any expected hours, the reader adds up the days of all data periods; more than 8784 hourly rows (a leap year) is rejected at once, naming the DATA PERIODS line ("more than one year"). A header with 400 periods can no longer make the reader build a huge list.
- Blank soil properties (conductivity, density, specific heat) now read as `None`, not 0.0, and the writer writes `None` back as an empty field. Explicit numbers are unchanged. MeteoMan's own builder still writes numbers.
- The D23 question for uploaded values with unknown provenance (`?9` flags read as modelled) is left for T24; `convert.py` is unchanged.

Try: in the Python session, read `tests/fixtures/epw/real_year_small.epw` after changing the hour of a data row to `1.5`; expect `line N, field 4 (Hour): '1.5' is not a whole number`.

Exact head and CI run for this round are in the PR body, section Verification (not here, so this file does not go stale).
