# T12: NASA POWER solar adapter (owner guide)

Kanban card: t_c9e0a27d

## What changed and why
New `PowerAdapter` (`src/meteoman/sources/power.py`) fetches hourly sunshine data (global, direct and diffuse irradiance) from NASA POWER, one UTC year per request, no key. POWER stamps each value with the start of its hour; the adapter relabels it with the end of the hour (the rest of MeteoMan expects that), turns the fill value -999 into "missing", and caches the reply through the raw cache. It retries rate limiting (429) and server errors, and after 3 failed attempts raises `SourceUnavailable` (an unparsable 200 reply raises it at once, with no retry), which T18 will use to fall back to ERA5 solar.

Finding: POWER's hourly data is about **100 days** behind real time (on 2026-12-09 the newest value was 2026-08-31). So the adapter never asks for anything newer than today minus 120 days, and sends no request at all for a year with nothing published. A cached year is made permanent by the entry itself, not by the reader's clock: the sidecar records the last date the entry holds (`end`) and when it was retrieved. An entry is kept for good only if it runs to the end of the year **and** was retrieved more than 90 days after the year was fully published (year end + 120 days). Any other entry is good for 24 hours after it was retrieved, and a cached year whose `end` is older than what is published today is fetched again. So a year fetched while it was still being published is never frozen with missing months.

## Run it
    uv sync --locked
    uv run pytest -q tests/unit/sources/test_power.py          # offline, 30 tests
    uv run pytest -q -m live tests/live/test_power_live.py -s   # real NASA calls, no key

## Manual checks
1. Offline tests: expect `30 passed`.
2. Live tests: expect `2 passed`, and a printed line `clamp window ...; 48 finite GHI values`.
3. Open `tests/fixtures/power/fill_2026-09-01.json`: all values are `-999.0`. In `chicago_2023-06-21.json` the highest `ALLSKY_SFC_SW_DWN` is stamp `2023062117` (937.12). The adapter labels it 18:00 UTC, the hour that contains solar noon (17:53).
4. Re-record fixtures (optional): `uv run python scripts/record/power.py`.

## Files worth reading, in order
1. `src/meteoman/sources/power.py`: the adapter. Start with the module docstring (conventions, clamp), then `build_url`, `_get` (retries), `fetch_year` (cache + clamp).
2. `tests/unit/sources/test_power.py`: one test per acceptance point plus cache and clamp.
3. `tests/live/test_power_live.py`: the 2-day live fetch and the clamp-edge check.
4. `scripts/record/power.py` and `tests/fixtures/power/`: how the two one-day fixtures were recorded.

## Known limits
- `SourceUnavailable` lives in `core/errors.py` (shared by all source adapters); `power.py` re-exports it, so `from meteoman.sources.power import SourceUnavailable` still works.
- The clamp is a fixed 120 days. If NASA's lag grows, the live clamp-edge test fails and names `LATENCY_DAYS`.
- The README is untouched (it has no source section); POWER needs no key, so no new setting.
- Only Chicago was probed live. Attribution text uses the placeholders `{version}` and `{date}`; `meta` carries `api_version`, `url` and `retrieved_utc` for T18 and the report to fill them.
