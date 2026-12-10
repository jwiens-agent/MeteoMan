# T22 — TMY product (owner guide)

## What changed and why
MeteoMan can now build a Typical Meteorological Year (TMY) EPW. It builds the hourly history of the years you choose, picks the most typical year for each month with the TMY3 method (T21), joins those months into one 8760-hour year, drops Feb 29, and blends the 6 hours either side of every month boundary for temperature, dew point, wind and pressure. Solar is never blended. The year chosen for each month is written to the EPW `Year` column, to the COMMENTS line and to the report. Fewer than 3 usable years is refused; fewer than 10 gives the `FEW_YEARS` warning.

## Run it
    cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/t_e3fa35b2
    uv run pytest tests/unit/tmy/test_assemble.py tests/unit/products/test_tmy.py -q   # 37 passed
Manual run with fake sources:

    uv run python - <<'PY'
    import sys, tempfile; sys.path.insert(0, "tests")
    from pathlib import Path
    from support.synth import CHICAGO, make_registry
    from meteoman.core.config import Settings
    from meteoman.products.tmy import run_tmy
    t = Path(tempfile.mkdtemp()); (t/"jobs").mkdir()
    s = Settings(data_dir=t, cache_dir=t/"cache", jobs_dir=t/"jobs")
    loc = dict(lat=CHICAGO.lat, lon=CHICAGO.lon, elevation_m=CHICAGO.elevation_m, tz_offset_h=CHICAGO.tz_offset_h, name=CHICAGO.name)
    r = run_tmy({"product":"tmy","location":loc,"period":{"start_year":2019,"end_year":2023}}, make_registry(), s, out_dir=t/"jobs")
    print(r.files[0]); print(r.report_md.read_text()[:1500])
    PY

## Checks
1. 2019-2023 run: one EPW with 8760 data rows; the report lists 12 months with source years; warning FEW_YEARS is shown.
2. Open the EPW: the 6th line (COMMENTS 2) lists "Typical months (source year): Jan …".
3. Change the period to 2020-2021: a clear "needs at least 3 years" error.

## Files to read
1. `src/meteoman/tmy/assemble.py` — splice, Feb 29 removal, smoothing, re-derive.
2. `src/meteoman/products/tmy.py` — `run_tmy`: validation, selection, EPW, report.
3. `tests/unit/tmy/test_assemble.py`, `tests/unit/products/test_tmy.py` — tests.

## Limits
- `run_tmy` is not re-exported from `meteoman.products` and no job runner/API wiring (other tasks).
- Smoothed hours are flagged derived. When a continuation is missing (January from the first year, December from the last, or a missing value) the nearest spliced value is held instead, so every month boundary is smoothed; the COMMENTS and report say when this happened. A row stays as spliced only if the held value is missing too.
- "Usable years" is the smallest number of candidate years over the 12 months (round 1).
- In reanalysis mode month exclusion is ignored (every month is gridded data). EnergyPlus run not done by the developer (tester's job).
- `RequestRejected` is a new subclass of `RequestError` in `products/tmy.py`.
