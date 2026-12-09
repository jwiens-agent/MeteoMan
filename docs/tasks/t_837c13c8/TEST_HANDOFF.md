# T5 test handoff: EPW model and writer

Branch `feat/t5-epw-writer`, PR "T5: EPW model and writer" (draft). Card t_837c13c8.

## Setup

```
git fetch origin && git checkout feat/t5-epw-writer
uv sync --locked
```

## Full suite

```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest
```

Expected: every check passes and pytest reports 0 failures. Do not compare against a fixed
count: take the pass count from the final head's CI run.

Only T5 tests: `uv run pytest -q tests/unit/epw`.

Reference for every format question: EnergyPlus Auxiliary Programs, "EnergyPlus Weather File
(EPW) Data Dictionary" (header records, 35 data fields, missing values) and "Data
Sources/Uncertainty" (flags field). Both are on bigladdersoftware.com/epx/docs/<version>/auxiliary-programs/.

To see output: `PYTHONPATH=tests/unit/epw uv run python -c "from canned import canned_epw; from meteoman.epw import write_epw; print(write_epw(canned_epw(), check=False))"`.

## Test cases

| # | What | Input | Expected | Criterion |
|---|---|---|---|---|
| 1 | 3-row golden, byte for byte | `canned_epw()` (tests/unit/epw/canned.py) | `write_epw(..., check=False)` encoded UTF-8 equals `tests/fixtures/epw/golden_3row.epw` exactly; open the file and compare each value by eye with `canned.py` | golden file |
| 2 | Header lines match the EPW syntax | the golden's first 8 lines | order LOCATION, DESIGN CONDITIONS, TYPICAL/EXTREME PERIODS, GROUND TEMPERATURES, HOLIDAYS/DAYLIGHT SAVINGS, COMMENTS 1, COMMENTS 2, DATA PERIODS; LOCATION has 10 comma-separated items (name + city, region, country, source, WMO, lat, lon, tz, elevation); GROUND TEMPERATURES count 2 then (depth, conductivity, density, specific heat, 12 monthly) per layer; `DATA PERIODS,1,1,Data,Sunday,1/1,1/1` | header golden |
| 3 | 35 data fields in dictionary order | any data row of the golden | 35 items; field 6 is the flags string, then DB, DP, RH, pressure, ETR H, ETR DN, IR, GHI, DNI, DHI, 3 illuminances, zenith luminance, wind dir, wind speed, total sky, opaque sky, visibility, ceiling, present weather obs, codes, precipitable water, aerosol, snow depth, days since snow, albedo, liquid precip depth, quantity (compare with the dictionary's N1..N34 list) | fields order/formats |
| 4 | Formats | golden row 1 | DB/DP 1 dp (`-5.0`), RH int (`78`), pressure int (`99120`), radiation int, wind dir int, wind speed 1 dp (`3.0`), sky cover int | formats |
| 5 | Missing codes (PLAN D15) | `test_all_missing_row_uses_dictionary_missing_codes` | DB/DP 99.9, RH 999, pressure 999999, ETR/IR/solar 9999, illuminance 999999, zenith lum 9999, wind dir/speed 999, sky 99, visibility 9999, ceiling 99999, present weather 9 / 999999999, precipitable water 999, aerosol 0.999, snow 999, days since snow 99, albedo 999, precip depth 999, quantity 99 | D15 |
| 6 | Flags field | golden row 1 flags `A7A7E8A7?9A7H8D6?9?9?9?9A7A7A7A7?9?9?9?9?9?9` | 22 pairs (44 chars) in the Data Sources/Uncertainty order; mapping table in `src/meteoman/epw/fields.py`; NaN or MISSING gives `?9`; fields without a MeteoMan column (precipitable water, aerosol, days since snow) are `?9` | flags mapping |
| 7 | Leap AMY | `test_leap_amy_has_8784_rows_and_yes` | 8784 data rows; `HOLIDAYS/DAYLIGHT SAVINGS,Yes,0,0,0`; `DATA PERIODS,1,1,Data,Monday,1/1,12/31`; rows include `2024,2,29,24,` | leap AMY |
| 8 | Non-leap year | same, 2023 | 8760 rows, `No`, start weekday Sunday | leap AMY |
| 9 | Partial year | parametrised `test_partial_year_data_period` | e.g. 2023-03-15..12-31 gives `Wednesday,3/15,12/31`; 2024-03-15..16 gives `Friday,3/15,3/16` with 48 rows; first row hour 1 of the start date, last row hour 24 of the end date. Verify the weekdays on a calendar | partial year |
| 10 | Comment sanitising | `test_sanitise_*`, `test_comments_cannot_break_the_header` | commas become `;`, CR/LF/tab become one space, runs of spaces collapse; an injected `\nCOMMENTS 2,...` cannot add a line or field | sanitising |
| 11 | Time fields for fractional zones | `test_local_fields_first_and_last_row` | tz -10, -6, 0, 1, 5.5, 5.75, -3.5, 12: 8760 rows, first `2023,1,1,1`, last `2023,12,31,24` | D3 |
| 12 | Consistency checks | `test_row_count_mismatch...`, `test_period_endpoint...` | `ValueError` when row count disagrees with data periods and leap flag, or first/last row dates disagree with the period | robustness |

## Edge cases to try by hand

- `-0.0` must never be written (`test_no_negative_zero`).
- Header free text containing `,` `\r` `\n` (city, WMO, comments, data period name).
- A site with no country / WMO id: `LOCATION,Sydney,-,-,MeteoMan,999999,...`.
- Write to a path: file has only `\n` line endings and ends with one newline.
- `HourlyData` with a column missing entirely (for example no illuminance): that field is its missing code and flag pair `?9`.
- Flag code outside the `Flag` enum: `ValueError`.

## Not covered

EnergyPlus itself is not run (T8). The reader and round trip are T6.
