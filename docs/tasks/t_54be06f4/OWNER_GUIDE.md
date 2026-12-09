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
3. Break a file: copy `tests/fixtures/epw/real_year_small.epw` to `/tmp/x.epw`, change one value on line 12 to `abc`, read it. Expected: an error that says `line 12, field 7 (Dry Bulb Temperature): 'abc' is not a number`.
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
- A file is "typical" if COMMENTS 1/2 or a data-period name has TMY, TMYx, TMY3, IWEC, CWEC, TRY (upper case, whole word) or "typical", or if months come from different years in a way a real calendar series cannot (the year changes anywhere but December to January, or goes backwards). A real July-to-June file is not flagged.
- The comparison `read(write(x)) == x` uses `epw_equal`, because an `EpwFile` holds a DataFrame and `==` does not work on it. The writer rounds values (for example dry bulb to 1 decimal), so the round trip is exact from the written text onward: `write(read(text)) == text`.
- `read_epw(..., check_rows=False)` exists only to read the 3-row golden, the same way the writer has `check=False`.

## Known limits

- Only hourly files (1 record per hour) are supported; others are rejected with a message naming the line.
- Flags from third-party files are read by their source letter (A observed, B/F interpolated, D derived, anything else modelled); MeteoMan's own flags read back approximately, since several share one code (`E8`).
- `design_conditions_raw` and the typical/extreme periods are kept as raw text, as in T5; ground temperatures are parsed.
- Not tested against a real downloaded TMYx file in this change (no real file may be committed); the tester is asked to try one in a sandbox. The value ranges might need loosening for some real file.

## Round 2: real third-party files
A real San Francisco TMYx file (downloaded in the sandbox, never committed) exposed three gaps, now fixed:
- Blank soil properties in GROUND TEMPERATURES (`.5,,,,11.57,...`) read as 0.0. EnergyPlus ignores them.
- Zenith Luminance may exceed 9999 in real data; the upper bound is now 99999 and 9999 stays the missing code.
- The TMYx name is only in the LOCATION source (`SRC-TMYx`) in real files, so that field now counts for the name reason.
The real file now reads, is typical with both reasons, and gives 8760 hourly rows.
