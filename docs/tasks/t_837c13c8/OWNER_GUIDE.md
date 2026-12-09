# T5 owner guide: EPW model and writer

## What changed and why

MeteoMan can now turn its hourly data into an EnergyPlus weather (EPW) file text. This is the
part every AMY and TMY product ends with. It is written from scratch, following the EnergyPlus
Auxiliary Programs documentation of the EPW format (no ladybug-tools code, which is AGPL).

- `EpwFile` = header (location, comments, data periods, ground temperatures, leap flag) plus a
  35-column hourly table.
- `from_hourly(site, hourly, comments, data_periods, leap)` builds it from the pipeline's
  `HourlyData`. Fields we have no data for get the standard EPW missing codes.
- `write_epw(epw)` returns the text (or writes a file). It refuses an inconsistent file, for
  example 8784 rows with the leap flag set to No.

## Decisions worth knowing

- Hour 1..24 is the hour ending at that time in local standard time. Minute is written as 60.
- Lines end with `\n`; the header record is `HOLIDAYS/DAYLIGHT SAVINGS` (the spelling real
  EPW files use; the data dictionary page says "SAVING").
- Data period dates are written `1/1` and `12/31`, no padding.
- Comments: commas become `;` and line breaks become a space, so free text can never add a
  field or a line. (You asked for "stripped": replacing keeps words apart.)
- Flags field (field 6): 22 source/uncertainty pairs in the order of the "Data
  Sources/Uncertainty" section. The letters chosen for each MeteoMan `Flag` are our convention
  (the document defines the alphabets, not their use for modelled data). The table is in
  `src/meteoman/epw/fields.py` and the tester can review it there.
- Fields kept at missing codes for now: extraterrestrial radiation, IR, illuminance, etc. are
  written when `HourlyData` has them; present weather, precipitable water, aerosol, snow
  days, albedo are always the missing code.
- Date fields come from a small private helper `build.local_fields`, because T4's
  `timegrid.epw_fields` is not merged yet. Architect: swap it for T4's function later.

## How to run it on the Mac

```
cd MeteoMan && uv sync --locked
uv run pytest -q tests/unit/epw
PYTHONPATH=tests/unit/epw uv run python -c "from canned import canned_epw; from meteoman.epw import write_epw; print(write_epw(canned_epw(), check=False))"
```

## Manual checks

1. Run the last command. Expect 8 header lines then 3 data rows with 35 comma-separated fields,
   ending in a newline. First row starts `2023,1,1,1,60,`.
2. Open `tests/fixtures/epw/golden_3row.epw`; it must be identical to that output.
3. Check the header against the EnergyPlus Auxiliary Programs "EnergyPlus Weather File (EPW)
   Data Dictionary" page: record order and field counts.
4. `uv run pytest -q tests/unit/epw -k "leap or partial"`: leap year gives 8784 rows and `Yes`;
   a partial year gives the real start and end dates and the weekday of the first day.

## Files to read, in order

1. `src/meteoman/epw/fields.py` – the 35 fields, missing codes, flags mapping.
2. `src/meteoman/epw/model.py` – `EpwHeader`, `DataPeriod`, `EpwFile`.
3. `src/meteoman/epw/build.py` – `from_hourly`, flags string, date fields.
4. `src/meteoman/epw/writer.py` – header lines, number formats, validation, sanitising.
5. `tests/unit/epw/test_writer.py` and `tests/unit/epw/canned.py` – the tests and the canned example.
6. `tests/fixtures/epw/golden_3row.epw` – the golden file.

## Known limits

- Not run through EnergyPlus (T8). No reader or round trip yet (T6).
- Ground-temperature values are not computed here; the caller passes them (default none, which
  writes the valid empty `GROUND TEMPERATURES,0`).
- One data period is derived automatically; several periods are supported by passing them in.
- `check=False` exists so the 3-row example (not whole days) can be written; products always
  use the default check.
