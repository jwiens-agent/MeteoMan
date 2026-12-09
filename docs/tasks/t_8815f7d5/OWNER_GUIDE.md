# T7 owner guide: DDY model and writer

## What changed and why
MeteoMan can now write the design-day file (`.ddy`) that EnergyPlus reads for sizing. A `DesignDay` holds the numbers for one
design day; `DdyFile` bundles a site with its days; `write_ddy` turns that into text: one `Site:Location` plus one
`SizingPeriod:DesignDay` per day, with `!- Field {units}` comments like EnergyPlus's own DDYs. The statistics that fill the days
come later (T23/T24); this task only defines and writes the file.

Your decisions are expressible: cooling days use plain `ASHRAEClearSky` (clearness 1.0 by default, overridable); heating days
use `ASHRAEClearSky` with clearness 0 and carry the month's typical daily range (not zero). For heating, the caller passes
Max DB = percentile DB + range so the coldest hour equals the percentile.

## How to run
```
cd MeteoMan && uv sync --locked
uv run pytest tests/unit/ddy -q
```
To see output: `tests/fixtures/ddy/golden_four_days.ddy` is exactly what the writer produces for a Chicago-like site with four days.

## Manual checks
1. Open `golden_four_days.ddy`. Expect `Site:Location` then four `SizingPeriod:DesignDay` objects named
   `MeteoMan Jul Cooling DB 0.4% MCWB`, `... Cooling Enthalpy 0.4% MCDB`, `MeteoMan Jan Heating DB 99.6% MCWB`, `... Heating Enthalpy 99.6% MCDB`.
2. In the DB days only the *Wetbulb* field is filled. The July enthalpy day has only *Enthalpy* filled. The January enthalpy day (negative enthalpy) is re-encoded: type `HumidityRatio`, *Humidity Ratio* `0.001669`, *Enthalpy* blank, with a two-line `!` comment above it giving the original enthalpy (see "Round 1").
3. Cooling days end with Sky Clearness `1.0`; heating days `0.0`. Heating range is `8.4`, not `0`.
4. Open `tests/fixtures/ddy/designday_idd_26_2.txt`: the header names the EnergyPlus v26.2.0 source URL and commit. The test compares
   the writer's 28 fields (names, order, units) with it.

## Files worth reading, in order
1. `src/meteoman/ddy/model.py`: `DesignDay`, `DdyFile`, naming and validation (IDD limits).
2. `src/meteoman/ddy/writer.py`: field table in IDD order and the text rendering.
3. `tests/fixtures/ddy/designday_idd_26_2.txt`: vendored IDD objects.
4. `tests/unit/ddy/canned.py`, `tests/fixtures/ddy/golden_four_days.ddy`: the four sample days and their exact output.
5. `tests/unit/ddy/test_writer.py`: golden, IDD-order and validation tests.

## Known limits
- EnergyPlus itself has not read these files yet; that is T8.
- The IDD extract comes from `Energy+.idd.in` at tag v26.2.0 (the source of the released `Energy+.idd`); these two objects have no build substitutions.
- The golden numbers are illustrative, not real climate statistics.
- Schedules, taub/taud, warm-up days and reset mode are always written blank (EnergyPlus defaults).
- Values are not computed here: converting percentiles to Max DB / wet-bulb for heating days (D24) is T24.

## Round 1: enthalpy re-encoding and review fixes
**Why.** EnergyPlus 26.2 rejects an `Enthalpy` design day whose enthalpy is outside 0..130000 J/kg, and a cold winter day has a negative enthalpy. Your decision (option A): such a day is written as a `HumidityRatio` day.
- 0 <= h <= 130000: written as `Enthalpy`, unchanged.
- Otherwise: type `HumidityRatio`, W computed from Max DB and h with `meteoman.psychro.w_from_t_h` (it does not depend on pressure), Enthalpy field blank. A comment above the object says why and gives the original h and Max DB. The day name (`... Enthalpy 99.6% MCDB`) and the CSV h_p are unchanged.
- If W falls outside the IDD range 0..0.03, building the `DesignDay` raises `ValueError`. Nothing is clamped or skipped. Example: h = -0.1 at 0 C gives a negative W and is rejected.

**Other fixes.** Heating days reject a non-zero sky clearness (always 0.0, D4). A site name that is empty after cleaning (e.g. `,;!`) is rejected. Elevation must be below 8900 (the IDD maximum is exclusive) and 8899.99 is written as `8899.99`, not rounded to 8900.0; elevation is now written with up to two decimals.

**Check.** Open `tests/fixtures/ddy/golden_four_days.ddy`: the last design day has the comment lines above it and `HumidityRatio`; the July enthalpy day is still `Enthalpy` with `78500.0`. Run `uv run pytest tests/unit/ddy -q` (108+ tests pass). Not tested: EnergyPlus itself reading the file (T8).

Files for this round: `src/meteoman/ddy/model.py` (rules, `humidity_ratio`), `src/meteoman/ddy/writer.py` (comment, elevation text), `tests/unit/ddy/test_writer.py`, the golden file.
