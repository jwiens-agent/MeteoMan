# T13 ERA5 adapter: owner guide

## What changed and why

MeteoMan can now fetch hourly ERA5 weather (Copernicus) for one point and one UTC year, through the CDS
"time series" dataset. The code is `sources/era5.py`. It converts the reply to MeteoMan's units (°C, Pa, m/s,
wind direction, Wh/m², mm, cloud in tenths), records which 0.25° grid point was used, and estimates the site
elevation from surface vs sea-level pressure. Rain and solar are labelled with the END of the hour they cover,
as the rest of MeteoMan expects; I checked this against real data (sunrise/sunset hours). It never logs or
stores the key. This is the card marked "owner approval before merge".

Two things I found against the live service that the plan did not know:
1. The CDS replies with a zip holding one CSV; the adapter unpacks it.
2. The key variable in my sandbox is in the old `<UID>:<token>` form. The current CDS rejects that and cdsapi
   0.7.7 then calls a removed endpoint. The adapter therefore uses only the part after the last `:`. A plain
   token also works.

Risk notes: R1 (dataset is "experimental") is unchanged; the adapter sits behind the standard interface. R2 (suspension):
requests are sequential under one lock, built by one tested function, and the live test sends one request.

A slip on my side: while probing, one error message printed a UUID-like value (the token part of the key) into my
session log. It is not in the repo, the PR or any file. If you want to be careful, rotate that CDS token.

## Run it on the Mac

```
git fetch origin && git checkout feat/t13-era5 && uv sync --locked
uv run pytest -q tests/unit/sources/test_era5.py     # 36 passed, offline
```

## Manual 3-day fetch with your own key

Get your token from your CDS profile page (the licence "ERA5 hourly time-series data on single levels" must be
accepted on the dataset page once). Then, in a terminal (do not paste the key into a file or a chat):

```
read -rs CDSAPI_KEY && export CDSAPI_KEY      # type or paste the token, press Enter; nothing is shown
uv run pytest -m live tests/live/test_era5_live.py -s
```

Expected: `grid point used: 42.0, -88.0` and `1 passed`. To see the numbers yourself:

```
uv run python - <<'EOF'
import datetime as dt
from meteoman.core.model import Site
from meteoman.sources.era5 import Era5Adapter, PROVIDED
d = Era5Adapter().fetch_range(Site(lat=41.98, lon=-87.90, elevation_m=0, tz_offset_h=-6, name="x"),
                              dt.date(2023,6,20), dt.date(2023,6,22), frozenset(PROVIDED))
print(d.frame.head()); print({k: v for k, v in d.meta.items() if k != "request"})
EOF
unset CDSAPI_KEY
```

Expected: 72 hourly rows, June-plausible temperatures (5 to 40 °C), `grid_lat 42.0`, `grid_lon -88.0`,
`elevation_estimate_m` about 200, and no key anywhere in the output. Without the key set you get
`CredentialsMissing` naming `CDSAPI_KEY` and `CDSAPI_URL`.

## Files worth reading, in order

1. `src/meteoman/sources/era5.py`: the adapter (credentials, request builder, parser, elevation, meta).
2. `tests/unit/sources/test_era5.py`: what is pinned (request, units, interval-end, leak tests).
3. `tests/fixtures/era5/chicago_2023-06-20_22.csv`: real 3-day CDS reply, 72 rows (Chicago, CC BY 4.0 data).
4. `tests/live/test_era5_live.py`: the live test (marked `live`, skips without a key, never runs in CI).
5. `scripts/record/era5.py`: re-records the fixture; reproduces it byte for byte.

## Known limits

- Cache: `fetch_year` reads through `RawCache` (D10) when the adapter is built with one; `fetch_range` is never cached. A year that ended more than 90 days ago is fetched once; a newer year is re-fetched after 24 h. Without a cache every call hits the CDS.
- Clamp (R2): nothing later than UTC today minus 7 days is requested. A year or range with nothing published yet sends no request and returns an empty frame plus a warning. Years before 1940 or after the current UTC year raise `ValueError`.
- Request lock: one request at a time per process; with `retry_max=3` and `sleep_max=30` the retries add at most 90 s of sleeping while the lock is held (the CDS queue time is not bounded by cdsapi).
- `CredentialsMissing` lives in `sources/era5.py` because the card's file list excludes the shared errors module.
- README is not updated (not in the card's file list); the env-var line already mentions the ERA5 variables.
- `available_years` returns 1940 to the current year; the most recent days may not be published yet.
- Elevation is the ERA5 model orography, not a survey; expect tens of metres of difference. Live: about 200 m for Chicago.
- Not tested: a multi-year or full-year live request, queue timeouts, a revoked licence reply text.
