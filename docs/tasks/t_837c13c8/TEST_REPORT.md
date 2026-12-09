# T5 test report (tester)

Developer head 5377625. I added `tests/unit/epw/test_writer_tester.py` (20 cases) and this report. No application code changed.

## Reference check against the EnergyPlus docs

I fetched EnergyPlus Auxiliary Programs 23-2 "EnergyPlus Weather File (EPW) Data Dictionary" (`epw-data-dictionary` page: data fields, `\missing` values) and "Data Sources/Uncertainty" (`data-sources-uncertainty` page: key to flags, source and uncertainty tables) and compared by hand:

- 35 fields in order (Year..Minute, flags, N1 dry bulb ... N29 liquid precipitation quantity): matches `fields.py` and the golden rows.
- Missing codes: 99.9, 99.9, 999, 999999, 9999 x3 (ETR, ETRN, HIR) and 9999 x3 solar, 999999 x3 illuminance, 9999 zenith luminance, 999, 999, 99, 99, 9999, 99999, PW codes 9 / 999999999, 999, .999 (written `0.999`), 999, 99, 999, 999, 99: all match.
- Flags: 22 positional pairs in the doc's order (DB, DP, RH, P, IR, GHI, DNI, DHI, 3 illuminances, zenith lum, WD, WS, TSC, OSC, VIS, CEIL, PW, AOD, snow depth, days since snow) equal `FLAG_LAYOUT`. Letters used (A, B, E, F ... H, D, I, `?`; digits 5-9) are within the documented ranges; the mapping from `Flag` to letters is a MeteoMan convention, as the handoff says.
- Header record order and counts (LOCATION 10 items, GROUND TEMPERATURES count + 4 + 12 per layer, HOLIDAYS/DAYLIGHT SAVINGS `Yes|No,0,0,0`, DATA PERIODS `1,1,Data,<weekday>,m/d,m/d`) are consistent with the dictionary.

## Sandbox results (fresh `uv sync --locked`, own sandbox)

| # | Case | Result |
|---|---|---|
| 1 | Developer's 3-row byte-for-byte golden (`test_writer.py`) | pass |
| 2 | Golden header fieldwise (tester) | pass |
| 3 | 35 fields in dictionary order, formats (tester) | pass |
| 4 | Flag positions vs Data Sources/Uncertainty (tester) | pass |
| 5 | All-missing row equals the doc's 29 missing codes, flags `?9` x22 (tester) | pass |
| 6 | Year boundaries for tz 10, -6, 0, 5.5, -3.5: 8760 rows, 1/1 h1 to 12/31 h24 (tester) | pass x5 |
| 7 | Leap AMY: 8784 rows, `Yes`, Feb 29 hours 1..24, `Monday,1/1,12/31` (tester) | pass |
| 8 | Partial periods 7/4 Tuesday, 2/28-3/1 Wednesday, 10/1-12/31 Sunday (tester) | pass x3 |
| 9 | Comment sanitising: commas, LF, CRLF, tab, injected `COMMENTS 2`, space runs (tester) | pass x6 |
| 10 | Path write: LF only, one final newline, equals returned text (tester) | pass |

Commands:
```
uv sync --locked
uv run pytest -q tests/unit/epw/test_writer_tester.py   # 20 passed
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q   # all clean, 285 passed, 1 warning
```
Before my tests the developer's head gave 265 passed locally.

## Acceptance criteria coverage

Golden header: covered. Leap AMY 8784 + `Yes`: covered. Partial-year DATA PERIODS: covered. Canned 3-row byte-for-byte golden: covered. Comment sanitising: covered. D15 missing codes and flags mapping: covered. None uncovered. EnergyPlus not run (T8).

## Notes on the handoff

- The handoff is accurate and followable. The "Expected: golden Sunday" etc. all reproduced.
- Observation, not a defect: `sanitise` handles `\r \n \t \v \f` and commas, not other control characters (for example NUL or U+2028); these cannot add a line or field for a reader that splits on `\n` and `,`.
- The golden file's comment 2 reads "not a real year" in the source `canned.py` but "; " substitution gives `Hand-made 3 row example; not a real year`: this is the sanitiser working as documented.

## CI on the exact head

See the section below, filled in after the run.
