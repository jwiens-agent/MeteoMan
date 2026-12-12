# T33 owner guide: reference-station validation

## What changed and why

MeteoMan now has a script that runs the real pipeline (real GHCNh, ERA5 and NASA POWER data) for
three reference stations and checks the results against the spec: Chicago O'Hare (station mode),
Frankfurt Main and Singapore Changi (reanalysis mode, because non-US stations are reanalysis-only in
v1). `docs/VALIDATION.md` holds the numbers, with a pass or fail for each criterion. No weather data
and no tolerance changes are in git. All outputs and the independent TMYx files stay on your drive.

**Result: not everything passes.** AC1 passes everywhere and EnergyPlus accepts all files. AC2 fails
at Chicago (March dry bulb) and Frankfurt (reanalysis); AC7 fails at Chicago (86.7 % against 90 %) and
cannot be evaluated at Singapore (no clear days in 2022). The causes are explained in
VALIDATION.md "Findings"; please decide what to do about them. I did not change any tolerance.

## Run it on the Mac

```
cd MeteoMan && uv sync --locked
export METEOMAN_EXTERNAL_DIR="/Volumes/Samsung USB/hermes/data/MeteoMan"
uv run python scripts/validate_reference.py run   --out "$METEOMAN_EXTERNAL_DIR/validation/<date>"   # needs CDSAPI_KEY; resumable; slow (ERA5 queue)
uv run python scripts/validate_reference.py check --out "$METEOMAN_EXTERNAL_DIR/validation/<date>"   # offline; set ENERGYPLUS_DIR to include EnergyPlus
uv run python scripts/validate_reference.py doc   --out "$METEOMAN_EXTERNAL_DIR/validation/<date>"   # rewrites the generated part of docs/VALIDATION.md
uv run pytest -m external tests/external                                                              # re-checks the stored run (16 tests)
```

## Manual checks

1. Open `docs/VALIDATION.md`: the summary table should show the pass/fail grid above.
2. Run `uv run pytest -m external tests/external -q`: expect `16 passed`. Unplug the drive (or set
   `METEOMAN_EXTERNAL_DIR=/nonexistent`): expect `16 skipped`.
3. Run `uv run pytest -q`: the external tests are not run in the normal suite.
4. **AC5 (your step).** Open
   `/Volumes/Samsung USB/hermes/data/MeteoMan/validation/2026-12-11/chicago/chicago_monthly_cooling_db_0.4pct.csv`.
   It has the MeteoMan 0.4 % cooling dry-bulb value for each month (degrees C and F, plus the
   coincident wet bulb) for Chicago O'Hare. Compare it, month by month, with the published monthly
   design conditions for Chicago O'Hare from your own copy of the ASHRAE data (not in the repo).
   Typical expectation: close to the published values within about 1 to 2 K; note the 2008-2022
   window is warmer than the older ASHRAE periods.
5. Look in `comparison/` for the three TMYx files and in `validation/2026-12-11/` for the stored outputs.

## Files worth reading, in order

1. `docs/VALIDATION.md`: the numbers and findings.
2. `scripts/validate_reference.py`: the run/check/doc stages (AC1 `ac1_*`, AC2 `ac2_compare`, AC7 `ac7_check`, AC5 `ac5_csv`).
3. `tests/external/test_validation_outputs.py`: the stored-run re-check.

## Known limits

- TMYx covers 2011-2025, MeteoMan 2008-2022: some month differences come from the different years.
- AC7 counts a day as passing if the noon hour is one of the hours with the maximum GHI.
- The Frankfurt and Singapore AC1 equality check does not apply (no station observations).
- EnergyPlus 26.2.0 (Linux aarch64) was installed in the sandbox for the check; CI's eplus job is unchanged.
- No unit tests were added outside `tests/external` (the card limits edits to its own files).
