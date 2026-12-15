# T35 test handoff: DDY field tables and reader

Card: t_983a2feb. Branch: `feat/t35-ddy-reader` (worktree branch `wt/t_983a2feb`). Spec: SPEC §10 V4, AC10, AC12 (reader side); PLAN §12.2, §12.3, §18, §20 T35.

## Setup (exactly as typed)

```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/t_983a2feb
export TMPDIR=$HOME/scratch/t35-test && mkdir -p $TMPDIR
uv sync --locked
```

## Run

| What | Command | Expected |
|---|---|---|
| Field tables | `uv run pytest -q tests/unit/ddy/test_fields.py` | 11 passed |
| Reader | `uv run pytest -q tests/unit/ddy/test_reader.py` | 112 passed |
| Whole ddy folder | `uv run pytest -q tests/unit/ddy` | all pass (the writer tests are unchanged) |
| Checks | `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py` | all clean |
| Full suite | `uv run pytest -n auto --dist loadfile -q` | pass count is in the card summary; 0 failed |

## Deliberate deviation from the plan text

PLAN §12.1/§12.2 say `Site:Location` has 5 fields. The vendored IDD extract has **6** (the sixth is `Keep Site Location Information`, choice Yes/No, default No, optional). The acceptance rule says the tables must equal the IDD, so `SITE_LOCATION_FIELDS` has 6 entries. The existing writer test says the same (`len(idd) == 6`). `ParsedLocation.fields` therefore has 6 keys. T38's `location_rows` ("5 rows") should decide whether to show the sixth. Please confirm this is acceptable, or ask for a change.

## Test cases

Field keys used: `name, month, day_of_month, day_type, max_dry_bulb, dry_bulb_range, ... wind_speed, wind_direction, ... begin_environment_reset_mode` (28 keys in IDD order, see `ddy/fields.py`).

### A. Field tables (AC "tables equal the IDD extract")
1. Parse `tests/fixtures/ddy/designday_idd_26_2.txt` independently (the test has its own parser) and compare, per field: name, order, units, kind, default, minimum, maximum, exclusive flag, choice keys, required flag. Expected: equal for all 6 + 28 fields.
2. Elevation: minimum -300, maximum 8900, `maximum_exclusive` True. No other field is exclusive.
3. Required (design day): name, month, day_of_month, day_type, wind_speed, wind_direction. Required (site): name.

### B. Files in file order with hand-written tables
4. `golden_four_days.ddy`: 4 days, `index` 0..3, object lines 11, 41, 71, 103; location on line 4. Every field is on line `day.line + 1 + i`. `text`, `value`, `is_default`, `line` of every field of days 0 and 1 equal the hand-written tables in `test_reader.py` (`GOLDEN_EXPECTED`).
5. `ashrae_style_synthetic.ddy`: 14 days in file order, object lines 24, 52, 56, 84, 92, 119, 123, 127, 154, 167, 172, 177, 182, 187. Hand-written tables for the WetBulb day (0), DewPoint (2), Enthalpy (8), MultiplierSchedule (11), HumidityRatio (12) and ZhangHuang (13) days.
6. Ignored objects: `RunPeriodControl:DaylightSavingTime` (line 17), `Schedule:Day:Hourly` (line 159). Exactly one note: `Ignored 2 other object(s): RunPeriodControl:DaylightSavingTime (1), Schedule:Day:Hourly (1).`
7. Writer output: `read_ddy(ddy_text(GOLDEN_FILE))` returns the same names, months, dry bulb, range, pressure, wind values.

### C. Formatting variations parse to the same values
Each uses a one-day reference text. Expected: same `value` and `is_default` as the plain text.
8. LF, CRLF, CR line endings (same `line` numbers too), and a mix of all three in one file.
9. UTF-8 BOM, as bytes and as `str`.
10. cp1252 bytes in a name: name read correctly, exactly one note that mentions `cp1252`. Undefined cp1252 byte 0x81: read as latin-1, note mentions `latin-1`. Valid UTF-8 with accents: no note.
11. Lowercase object types and choice keys: values are canonicalised to IDD spelling (`summerdesignday` -> `SummerDesignDay`); `text` stays as written.
12. Tabs around fields; several fields and two objects on one line; one field alone on a line (exact `line` numbers asserted); `!` comments between fields (a comma or semicolon inside a comment does not split).
13. Numbers `.4`, `-1.5`, `+7`, `1.`, `2e1`, `1E1`, `1.5E+02`. Integer written `7.0` is accepted as 7.
14. Trailing fields omitted, blank fields take the IDD default (`is_default` True, `text` None, `line` None when omitted and the delimiter's line when present-but-blank).

### D. Errors (§12.3): each checks the exact line and that the message names the IDD field
15. Object without `;` at end of file: line = the object's first line. Also when the next object starts inside it (`... 4` then `SizingPeriod:DesignDay,`), and stray text after the last `;`.
16. Non-numeric value (`hot`, `1e`, `--2`, `nan`, `inf`, `0x10`, `1_0`, `4 5`, `m/s`): `Wind Speed '...' is not a number m/s`-style message at the field's line.
17. Unknown choice key (Day Type, Humidity Condition Type, Solar Model Indicator, Rain Indicator): message lists the IDD choices.
18. Out of range: exact text `Maximum Dry-Bulb Temperature 95 is above the EnergyPlus maximum of 70 C` and `Daily Dry-Bulb Temperature Range -1 is below the EnergyPlus minimum of 0 deltaC`; Elevation 8900 -> `Elevation 8900 is not below the EnergyPlus maximum of 8900 m`; 8899.9 is accepted; boundaries inclusive for the others.
19. Integer field with a fraction (Month 7.5, Maximum Number Warmup Days 2.5).
20. Day of month invalid for month, non-leap year: 6/31, 2/30, 2/29, 4/31, 9/31, 11/31 rejected at the Day of Month line; 1/31, 2/28, 12/31, 6/30 accepted.
21. Missing required field (each of the six; blank, or object ended early): error line = the object's line.
22. More fields than the IDD defines (29 for a day, 7 for a site): line of the first extra field; message names the last IDD field.
23. Two `Site:Location`: line of the second, message mentions the first's line.
24. No `SizingPeriod:DesignDay` (empty file, comments only, site only, other objects only): line 1.
25. Error line numbers are right with CRLF/CR endings and after a BOM and comment lines.
26. `DdyParseError` is a `MeteoManError`; `str(e) == f"line {e.line}: {e.message}"`.

### E. Accepted with a note
27. Duplicate day names (case-insensitive) are kept; one note `Duplicate design day names: 'Same' on lines 1, 2.`
28. Missing `Site:Location`: `location is None`, days parse.

## Edge cases to try by hand
- Run `uv run python -c "from meteoman.ddy import read_ddy; print(read_ddy(open('tests/fixtures/ddy/ashrae_style_synthetic.ddy','rb').read()).notes)"`; expect the single ignored-objects note.
- Check that `git diff main --stat` shows no change to `src/meteoman/ddy/model.py`, `src/meteoman/ddy/writer.py`, `pyproject.toml` or `uv.lock`.
- Fixture is synthetic: names and values are invented; no ASHRAE or TMYx data.

## Acceptance map
Tables equal IDD: A1-A3. Day tables and file order: B4-B7. Same values for variations: C8-C14. Each error class with line and field name: D15-D26. Ignored objects and note: B6. No change to model/writer: git diff.

## Round 1 (fix for the architect's CHANGES on PR #55)

Setup: same as above. Run `uv run pytest -q tests/unit/ddy/test_reader.py -k "semicolon or object_type or nonfinite or lossy or integral or extra_fields"`; expect 20 passed.

Missing `;` rules (tokenizer, every object incl. ignored): (a) a field with non-blank text on both sides of a line break; (b) a field that starts a new line and is exactly `Site:Location` or `SizingPeriod:DesignDay`. Both raise `<type> has no closing ';'` at the unclosed object's first line.

29. A day named `Training Site:Location` parses (name kept).
30. `Version,26.2` (no `;`) before a day: error line 1 (also between two days: the `Version` line).
31. `Site:Location` with its `;` deleted before `Version,26.2;`: error at line 1, not at the Elevation field.
32. Day with `;` deleted, and day with `;` typed as `,`, before the next day (or a `Site:Location`): error at the first day's line 1.
33. Extra-fields error is unchanged when the last `,` runs into an unknown object type (`Foo;`).
34. `Month = 1e999` / `-1e999`, `Daily Dry-Bulb Temperature Range = 1e999`, `Latitude = 1e999`: `DdyParseError` with line and IDD field name, message contains "finite"; no `OverflowError`, no `inf`.
35. `Month = 7.0000000000000001` now reads as Month 7 (round 2: integer fields use the finite float; the old "whole number" rejection is gone). `7`, `7.0`, `0.7e1`, `70e-1`, `+7` also give 7; `7.5` is still rejected ("whole number").

Known limit: a day whose name is exactly `SizingPeriod:DesignDay` or `Site:Location` alone on its own line is read as a typed-`,` boundary (architect rule b).

Full suite: `TMPDIR=~/scratch/x uv run pytest -n auto --dist loadfile`.
Note: in the developer's sandbox the full suite is killed for memory (exit 137 in tests/eplus and tests/unit/products); `tests/unit/ddy` (359 passed) and the other ddy-importing unit files pass. CI is the full-suite check.

## Round 2

Change: integer fields in `_convert` use the finite float (`num.is_integer()`, then `int(num)`); the `Decimal` import is gone, so `decimal.InvalidOperation` can no longer escape.

Check each through `read_ddy` on a valid file with only Month changed (e.g. `golden_four_days.ddy`). Every error must be `DdyParseError` (exactly that type) with the Month line and the field name `Month`:
- R2-1. Month `1e-9999999999999999999` -> `DdyParseError` (reads as 0, below minimum 1).
- R2-2. Month `0e9999999999999999999` -> `DdyParseError` (below minimum 1).
- R2-3. Month `1e300`, `1e999`, `-1e999`, `inf`, `nan` -> `DdyParseError`.
- R2-4. Month `9` repeated 400 times -> `DdyParseError` (above maximum or not finite), no `OverflowError`.
- R2-5. Month `7.0000000000000001` -> 7. Month `7.5` -> `DdyParseError` "whole number".
- R2-6. Try the same extreme values in Day of Month; same result expected.
- R2-7. OWNER_GUIDE.md line 39 states rule (a), rule (b) and the two known limits.

Full suite: `TMPDIR=~/scratch/x uv run pytest -n auto --dist loadfile`; ddy tests only: `uv run pytest tests/unit/ddy -q`.
