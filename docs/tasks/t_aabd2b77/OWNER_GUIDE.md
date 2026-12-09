# T11 — GHCNh observation adapter: owner guide

## What changed and why
`meteoman.sources.ghcnh.GhcnhAdapter` fetches one year of hourly station reports for one NOAA
GHCNh station (by-year PSV file), caches the download through `RawCache` (key = GHCN station ID,
permanent for years that ended > 90 days ago, 24 h otherwise) and returns raw reports, one row
per report, in the shape `preprocess.regularise` (T14) already accepts. Each value keeps its
`<var>_source_code` (the data provider of that observation), because under your licensing
decision (option 1b) a later task (T32) filters on it; T11 does no filtering. Values that
NOAA's own quality code marks suspect or erroneous become NaN and are counted.

## Run it on the Mac
```
git fetch origin && git checkout feat/t11-ghcnh && uv sync --locked
uv run pytest                                           # offline tests
uv run pytest -m live tests/live/test_ghcnh_live.py -s  # downloads one year for Chicago O'Hare
```
A small look at the output:
```
uv run python - <<'PY'
from meteoman.core.model import Site
from meteoman.sources.ghcnh import GhcnhAdapter, PROVIDED
site = Site(lat=41.96, lon=-87.93, elevation_m=204.8, tz_offset_h=-6, name="O'Hare", station_id="USW00094846")
d = GhcnhAdapter().fetch_year(site, 2024, frozenset(PROVIDED))
print(len(d.frame), d.meta["qc_failed"]); print(d.frame.iloc[:5, :8])
PY
```

## Manual checks
1. Offline suite: `uv run pytest tests/unit/sources/test_ghcnh.py -q` → `90 passed`.
2. Live test → `2 passed`, prints `GHCNh USW00094846 2025: 13532 reports` (the count differs by year; must be > 8 000).
3. Open `tests/fixtures/ghcnh/USW00094846_2023-01-01_03.psv`: first data row (2023-01-01T00:51) has temperature 2.2, dew point −1.7; the adapter's first row shows `dry_bulb_c` 2.2 and `dew_point_c` −1.7, pressure 987.8 hPa as 98 780 Pa.
4. The last fixture line is a verbatim copy of the 07:18 SPECI row (added by `scripts/record/ghcnh.py` so a duplicate exists); `regularise` reports `duplicates_dropped == 1`.
5. Ask for a year with no file (e.g. 1900): empty frame with the same columns, a warning in the log.

## Files worth reading, in order
1. `src/meteoman/sources/ghcnh.py`: module docstring (contract, unit table), then `parse_psv`, `quality_failed`, `GhcnhAdapter.fetch_year`.
2. `tests/unit/sources/test_ghcnh.py`: one test group per acceptance criterion.
3. `tests/fixtures/ghcnh/USW00094846_2023-01-01_03.psv`: real rows, 3 days, all 329 columns.
4. `tests/live/test_ghcnh_live.py`: the NOAA check (marked `live`, never in CI).
5. `scripts/record/ghcnh.py`: how the fixture was cut from the real file.

## Decisions I made (not spelled out in the plan)
- **Extra pressure columns:** `sea_level_pressure_pa` and `altimeter_pa` (with source codes) are emitted whenever station pressure is requested, since §2.1 says T17 reduces them to station level when `station_level_pressure` is missing. They are not canonical variables; `regularise` passes them through. Say if you would rather T11 left them out.
- **Sky cover:** U.S. METARs (sources 343/344) write cloud layers to `sky_cover_summation_*`, not `sky_cover_layer_*` (GHCNh sky-cover documentation), so total sky = maximum over layers, summations and the `sky_condition` total (round 1; the winning element's source code is kept). A summation's okta code 2 wins over code 1. Oktas × 1.25 → tenths (8 oktas = 10), "obscured" = 10; partial obscuration and thin/dark codes are ignored. Opaque = total, as in the plan.
- **Quality codes** depend on the data source (Table 3): legacy NCEI sources fail on 2, 3, 6, 7; sources 220–223/347/348 on 2, 3, 5; 345 on 1, 3; 382 on its precipitation letters; lower-case GHCNh check letters always fail (except 382). Source 382 `A` is not a QC failure: it is an accumulation (next point).
- **Multi-hour precipitation** (sources 220–223/347/348 Measurement_Code 4; 382 hour count other than 1, or QC `A`) becomes NaN and is counted in `meta["precip_accumulations_dropped"]`, not in `qc_failed`.
- **Cache:** only payloads that parse are stored; an unparsable cache entry is refetched.
- **Wind:** direction 999 (variable) → NaN; calm (speed 0 with no direction) → direction 0, with the wind speed's source code.
- **Snow depth** is millimetres in Table 1 and is divided by 10 to give `snow_depth_cm`.

## Known limits
- Precipitation in a METAR is a running total within the hour; `precip_period_h` is set to 1 for every value in `precipitation`, and `regularise` picks the closest METAR (the last report of the hour), as PLAN §3.2 specifies. SPECI running totals can therefore be used on hours without a METAR total.
- Retries: 3 attempts (waits 2 s, 4 s) on network errors, 429 and 5xx; 404 is an empty year; other 4xx raise at once. SPECI precipitation is a running total for part of the hour but labelled period 1 (accepted limitation).
- README not changed (the task's file list excludes it).
- Not tested: non-U.S. stations, `sky_cover_layer_*` on real data, the full year in CI (live only).
