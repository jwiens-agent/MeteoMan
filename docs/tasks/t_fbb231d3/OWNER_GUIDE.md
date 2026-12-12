# T33 owner guide: reference-station validation

## What changed and why

MeteoMan now has a script that runs the real pipeline (real GHCNh, ERA5 and NASA POWER data) for
three reference stations and checks the results against the spec: Chicago O'Hare (station mode),
Frankfurt Main and Singapore Changi (reanalysis mode, because non-US stations are reanalysis-only in
v1). `docs/VALIDATION.md` holds the numbers, with a pass or fail for each criterion. No weather data
and no tolerance changes are in git. All outputs and the independent TMYx files stay on your drive.

**Result (round 1, after your decision "A2 B2" of 2026-12-11):** AC1 passes everywhere (now on all
11 observed variables at Chicago) and EnergyPlus accepts all files. AC2 is judged by the same-year
comparison: it passes at Frankfurt and Singapore, and at Chicago for dry bulb and dew point. One month
is outside a tolerance: Chicago GHI in February 2011 (-26.3 %, limit 15 %). 8 of the 36 station-months
are "not comparable" (TMYx took them from 2023-2025, outside the 2008-2022 history). AC7 is judged by
the clear-day centroid and passes at all three stations (-2.0, +1.6 and +3.5 min; limit 10). The old
typical-year table and the peak-hour rule stay in VALIDATION.md as reported diagnostics. I did not
change any tolerance.

## Run it on the Mac

```
cd MeteoMan && uv sync --locked
export METEOMAN_EXTERNAL_DIR="/Volumes/Samsung USB/hermes/data/MeteoMan"
uv run python scripts/validate_reference.py run   --out "$METEOMAN_EXTERNAL_DIR/validation/<date>"   # needs CDSAPI_KEY; resumable; slow (ERA5 queue)
uv run python scripts/validate_reference.py check --out "$METEOMAN_EXTERNAL_DIR/validation/<date>"   # offline; set ENERGYPLUS_DIR to include EnergyPlus
uv run python scripts/validate_reference.py doc   --out "$METEOMAN_EXTERNAL_DIR/validation/<date>"   # rewrites the generated part of docs/VALIDATION.md
uv run pytest -m external tests/external                                                              # re-checks the stored run (35 tests)
```

## Manual checks

1. Open `docs/VALIDATION.md`: the summary table should show the pass/fail grid above.
2. Run `uv run pytest -m external tests/external -q`: expect `34 passed, 1 skipped` (the skip is the
   key-leak test when there is no `.env`; it runs when `.env` has the key). Unplug the drive (or set
   `METEOMAN_EXTERNAL_DIR=/nonexistent`): expect `2 passed, 33 skipped`.
3. Run `uv run pytest -q`: the external tests are not run in the normal suite (2852 passed, 11 skipped).
   Run `git check-ignore -v .env`: it names `.gitignore`.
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
2. `scripts/validate_reference.py`: the run/check/doc stages (AC1 `ac1_*`, AC2 `ac2_same_year` and `ac2_compare`, AC7 `ac7_centroid` and `ac7_check`, AC5 `ac5_csv`).
3. `tests/unit/test_validate_reference_criteria.py`: the pass criteria on synthetic data.
4. `tests/external/test_validation_outputs.py`: the stored-run re-check.

## Known limits

- The history is 2008-2022, TMYx 2011-2025: months TMYx took from 2023-2025 cannot be compared (8 of 36).
  Extending the history to 2025 would fix that; it needs new downloads and the ERA5 key (your call).
- The same-year check compares MeteoMan with its own hourly history, so ERA5's cold bias at the
  reanalysis stations (0.5 K on average) shows up in it, inside the limits.
- The stored run's products were made at an earlier commit that `DONE.json` did not record (VALIDATION.md says so). New runs record it.
- The Frankfurt and Singapore AC1 equality check does not apply (no station observations).
- AC1 equality uses the pipeline's own `regularise()` a second time; it checks that QC, fill and the EPW writer keep the values, not the regulariser.
- EnergyPlus 26.2.0 (Linux aarch64) was installed in the sandbox for the check; the stored EnergyPlus results are kept when `ENERGYPLUS_DIR` is not set. CI's eplus job is unchanged.
- Product behaviour outside this card: the Frankfurt and Singapore AMY reports carry 12 `MONTH_EXCLUDED` warnings each (no hour is "observed" in reanalysis mode). Possible follow-up card.
