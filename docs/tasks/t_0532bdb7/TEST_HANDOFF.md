# T13 ERA5 adapter: tester handoff

Card t_0532bdb7. Branch `wt/t_0532bdb7`, pushed to `origin feat/t13-era5`. Draft PR "T13: ERA5 adapter".

## Setup (exactly as typed)

```
git fetch origin && git checkout feat/t13-era5
uv sync --locked
test -n "$CDSAPI_KEY" && echo set        # must print: set   (otherwise block, kind needs_input)
```

Never print the key. `CDSAPI_URL` may stay unset (default `https://cds.climate.copernicus.eu/api`).

## Full suite

```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
```

Expected: ruff clean, licences ok, `1591 passed, 8 skipped, 1 deselected` (the deselected one is the live test;
the 36 new tests are in `tests/unit/sources/test_era5.py`). If main moved the counts differ by other cards'
tests; the T13 file must show `36 passed`: `uv run pytest -q tests/unit/sources/test_era5.py`.

## Live test (must run, not skip)

```
uv run pytest -m live tests/live/test_era5_live.py -s -rs
```

Expected: `grid point used: 42.0, -88.0` and `1 passed` (about 3 to 30 s; CDS may queue longer). A skip line
means the key is not set. Quote the pass and the grid point in the report, never the key.
Note for the CDS "Data Stores Service protection measures" notice: keep to this single 3-day, one-point request.

## Test cases and acceptance criteria

| # | What | Input | Expected | Criterion |
|---|---|---|---|---|
| 1 | Request dict | `test_request_dict_field_by_field` | dataset `reanalysis-era5-single-levels-timeseries`; keys exactly `variable, location, date, data_format`; ten variables in PLAN §2.2 order; `location {41.98, -87.9}`; `date "2023-06-20/2023-06-22"`; `data_format "csv"` | request dict field by field |
| 2 | Year request, rounding, cache key | `test_year_request_*`, `test_location_key_format` | `2022-01-01/2022-12-31`; point rounded to 0.01; key `+41.98,-87.90` | §2.2 |
| 3 | Fake client, recorded fixture | `tests/fixtures/era5/chicago_2023-06-20_22.csv` (real CDS reply, 72 rows) | 72 rows, UTC index 2023-06-20 00:00 to 2023-06-22 23:00, 9 canonical columns, no NaN | fake-client tests, 3-day fixture |
| 4 | Units | `test_unit_conversions_against_raw_csv`, wind parametrised test | K to degC, J/m² to Wh/m² (/3600), m to mm (x1000), cloud x10, u/v to speed and direction (from north = 360, calm = 0/0) | parser |
| 5 | Accumulations are interval end | `test_accumulations_are_labelled_interval_end` | index equals raw `valid_time`; GHI 0 at 10 UTC, >0 at 11 UTC (after sunrise), >0 at 02 UTC, 0 at 04 UTC; `meta["accumulation_label"] == "interval_end"` | accumulations labelled as interval end |
| 6 | Elevation estimate | `test_elevation_estimate_within_30_m_synthetic` | ISA atmosphere at 0, 190, 800, 1650, 3000 m recovered within 30 m | elevation within 30 m |
| 7 | Missing key | `test_missing_key_raises_credentials_missing_naming_variables` | `CredentialsMissing`, message contains `CDSAPI_KEY` and `CDSAPI_URL`; blank key counts as missing | missing key |
| 8 | Key never leaks | `test_dummy_key_never_appears_in_logs_or_meta`, `test_failure_message_is_redacted...` | dummy key absent from captured logs, `meta`, the recorded request, and from the error text of a failing CDS call | no test or log prints the key |
| 9 | Live | see above | passes, not skipped | live test |
| 10 | Not in CI | `uv run pytest -q --collect-only tests/live` | the live test is deselected by default (`-m 'not live and not external'`) | live marker |

## Key-leak check on the repo

Grep the captured outputs and the diff (`git diff origin/main...HEAD`) for the value of `$CDSAPI_KEY` and for its
part after any `:`; for example `git diff origin/main...HEAD | grep -cF -- "$CDSAPI_KEY"` must print `0`. Report
only "absent".

## Edge cases and failure paths

- Legacy key `<UID>:<token>` (what the sandbox variable looks like): the adapter sends only the token. Without
  this, cdsapi 0.7.7 picks its removed legacy endpoint and fails with "endpoint not found".
  Test: `test_legacy_uid_prefix_is_dropped_before_calling_cdsapi`.
- `fetch_year` for a year the reply does not cover raises `Era5FormatError`.
- Reply as zip (what the CDS really sends) and as plain CSV both parse; zip with no CSV raises `Era5FormatError`.
- One process-wide lock serialises requests (`test_requests_are_serialised_by_one_process_wide_lock`).
- Note for the report: `CredentialsMissing` lives in `meteoman.sources.era5` (the card's file list has no shared
  errors module); T18 imports it from there.
- Add your own tests only as `tests/unit/sources/test_era5_tester.py`.

## Round 1 (architect CHANGES on PR #28)

Key safety: never print or log `CDSAPI_KEY`; check it only with `test -n "$CDSAPI_KEY" && echo set`.

Setup: `uv sync --locked`. Full gate: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q` (expect 1621 passed, 8 skipped, 2 deselected).
Live (needs key, about 45 s): `uv run pytest -q tests/live/test_era5_live.py -m live -s` (expect 2 passed, grid point 42.0, -88.0).

Cases (all in `tests/unit/sources/test_era5.py`; pin `now` with `Era5Adapter(client, cache=..., now=lambda: dt)`):
1. Clamp: `latest_available_date(2025-03-10 15:30 UTC)` is 2025-03-03; `fetch_year(2025)` requests `2025-01-01/2025-03-03`; 2024 requests `2024-01-01/2024-12-31`; `fetch_range` is clamped too.
2. Unpublished: now 2025-01-05, `fetch_year(2025)` sends no client call, returns an empty UTC-indexed frame with the requested columns, `meta["elevation_estimate_m"] is None`, logs "no request". An unpublished `fetch_range` likewise. Nothing is cached.
3. Years 1939, 0, 2026, 3000 (now in 2025) raise `ValueError` before any call; 1940 is accepted.
4. Cache: second `fetch_year` makes no client call, `cache_hit` True, same `retrieved_utc` (from the sidecar); sidecar age 23 h hits, 25 h refetches (year ended < 90 days); year ended > 90 days is never refetched even at 400 days old; `fetch_range` leaves the cache empty; cached bytes are the unzipped CSV and the sidecar holds url, dataset, request, grid_lat, grid_lon; no dummy key in any cache file.
5. Retry: stub `cdsapi` receives `retry_max == 3`, `sleep_max <= 30`. Lock: released after a failing `retrieve` and can be re-acquired.
6. `meta["url"]` comes from the client (`CdsApiClient.url`).
7. Live: both tests pass; the token part (`raw.rsplit(":",1)[-1]`) is absent from `repr(meta)`; second test fetches the 3 days ending at `latest_available_date()`.
Edge: if the live test fails with an authentication error, block as needs_input ("CDS key rejected").
Add your own tests only as `tests/unit/sources/test_era5_tester_r1.py`.
