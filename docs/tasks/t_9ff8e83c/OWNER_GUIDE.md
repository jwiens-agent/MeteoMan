# T20 AMY product: owner guide

Kanban card: t_9ff8e83c

## What changed and why

MeteoMan can now turn a date range into AMY (actual meteorological year) EPW files. `run_amy` builds the hourly history (T18), cuts the requested days out of it, and writes one EPW per calendar year. The first and last years may be partial: the file holds only the requested days and its DATA PERIODS line says so. Each file's leap flag follows the year (2024 → Yes). More than one file is delivered as a zip together with `report.json` and `report.md`.

The shared parts live in `products/common.py` so the TMY (T22) and DDY (T24) products can reuse them: reading the request, finding the site, the COMMENTS lines (sources, attribution texts, processing summary), ground temperatures, file names (`MeteoMan_AMY_<siteid>_<year>.epw`), the report, and the zip.

Also: the private `local_fields` in `epw/build.py` no longer does its own date arithmetic. It now calls `timegrid.epw_fields`, the one conversion path of PLAN §3.1. The function name stays, as a thin wrapper, because three existing test files import it and T20 may not edit them.

## Run it on the Mac (fake sources, no network)

From the repo root, create `demo.py`:

```python
from pathlib import Path

from meteoman.core.config import Settings
from meteoman.products import run_amy
from meteoman.sources.registry import SourceRegistry

data = Path("demo-data").resolve()
data.mkdir(exist_ok=True)
settings = Settings(data_dir=data, cache_dir=data / "cache", jobs_dir=data / "jobs")
settings.ensure_dirs()
request = {
    "product": "amy",
    "location": {"station_id": "USW00094846"},  # Chicago O'Hare in the fake catalog
    "mode": "station",
    "period": {"start": "2023-03-15", "end": "2024-02-10"},
}
res = run_amy(request, SourceRegistry.fakes(), settings, job_id="demo")
for p in res.deliverables:
    print(p)
```

Run `uv run python demo.py`. Delete `demo-data/` and `demo.py` afterwards (do not commit them).

Look at, in `demo-data/jobs/demo/`:

1. Five paths are printed: two `.epw`, `report.json`, `report.md`, one `.zip`.
2. `head -12 MeteoMan_AMY_USW00094846_2024.epw`: `HOLIDAYS/DAYLIGHT SAVINGS,Yes,...`; `DATA PERIODS,1,1,Data,Monday,1/1,2/10`; the first data row is `2024,1,1,1,...`. The 2023 file has `DATA PERIODS ... Wednesday,3/15,12/31` and `Yes` replaced by `No`.
3. `COMMENTS 1` lists each source with its attribution and citation. With fakes it carries the real sources' texts (ERA5 "Contains modified Copernicus Climate Change Service information …" when ERA5 filled gaps, NASA POWER acknowledgement). `COMMENTS 2` says the mode, the period and the fill counts.
4. `report.md`: site, your request, warnings, sources, fill counts. `report.json` holds the request exactly as sent.
5. `unzip -l *.zip` shows the two EPWs plus both report files.

Change the request to `{"lat": 41.98, "lon": -87.91, "elevation_m": 200, "tz_offset_h": -6}` without `mode` to try reanalysis mode (it defaults to `reanalysis` for coordinates, `station` for a station).

### Optional: a real run for one US station-year

Needs network and an ERA5 key if gaps must be filled (`CDSAPI_URL`, `CDSAPI_KEY` in the environment). Use a data directory that exists (the external drive path), and `SourceRegistry.from_settings(settings)` instead of `SourceRegistry.fakes()`:

```python
settings = Settings.from_env()          # METEOMAN_DATA_DIR must point at an existing folder
registry = SourceRegistry.from_settings(settings)
request = {"product": "amy", "location": {"station_id": "USW00094846"},
           "period": {"start": "2023-01-01", "end": "2023-12-31"}}
res = run_amy(request, registry, settings, job_id="real-ord-2023")
```

Expected: one 8760-row EPW; downloads GHCNh and POWER (cached under `cache/`), ERA5 only if there are long gaps. Check the warnings in `report.md`. This was **not** run by me; it needs the network and credentials.

## Files worth reading, in order

1. `src/meteoman/products/amy.py`: `run_amy`, the whole flow in about 120 lines.
2. `src/meteoman/products/common.py`: request parsing, COMMENTS, report build, zip.
3. `src/meteoman/epw/build.py`: `local_fields` now delegates to `timegrid.epw_fields`.
4. `tests/unit/products/test_amy.py`: acceptance tests on the fakes.

## Decisions to know about

- `JobRequest` (T26) does not exist yet, so `run_amy` takes its JSON dict form. `job.request` in the report is that dict, unchanged.
- Beyond the plan's signature, `run_amy` has keyword arguments `out_dir` and `job_id` (default output folder `<jobs_dir>/<job_id>`). T25/T26 can pass them.
- The mode defaults to `station` when the location has a `station_id`, otherwise `reanalysis`. `mode="station"` without a station id is a `RequestError`.
- A coordinate request without elevation asks the reanalysis source for its elevation estimate (D22), and uses 0 m if there is none.
- The history always covers whole calendar years, so a one-month request still builds the full year. Ground temperatures come from that whole year (a one-month file would otherwise have none).
- Report fill counts, QC counts and excluded months cover only the requested days. Warnings are passed through as T18 produced them, so a `MONTH_EXCLUDED` for a month outside the range can still appear.
- Fake sources use the attribution texts of the real sources they stand in for (names `fake-era5` → `era5`), so COMMENTS can be checked offline.
- The zip name is `MeteoMan_AMY_<siteid>_<start>-<end>.zip`; a single-file run has no zip.

## Known limits, not tested

- No real-network run, no EnergyPlus run (the tester does that).
- Years before the sources' coverage, or beyond today, raise whatever the source adapters raise; `run_amy` does not translate those errors.
- DST is never applied (standard time); EPW weekday names are for the first day of each file.
