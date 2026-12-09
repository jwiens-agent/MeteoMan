# T2 Owner guide: core types, settings and raw cache

## What changed and why
T2 adds the shared building blocks every later task uses: the canonical column names, the `Flag`
provenance codes, `Site` and `HourlyData`, the settings reader (data-dir rule from PLAN §4), the
raw-data cache, and the `SourceAdapter` protocol. No behaviour is visible in the web app yet. The
important safety rule is built in: MeteoMan never creates the data directory (so an unplugged
external drive gives a clear error instead of silently writing to the Mac's own disk).

## How to run it
```
uv sync --locked
uv run pytest tests/unit/core -q
```
Try the data-dir rule:
```
cd /tmp && uv run --project <repo> python -c "from meteoman.core.config import Settings; Settings.from_env({'METEOMAN_DATA_DIR':'/tmp/nope/MeteoMan'})"
ls /tmp/nope
```
Expected: an error saying the directory does not exist and the drive may be unplugged; `ls` says
there is no `/tmp/nope`.

## Manual checks
1. Missing data dir -> `DataDirMissing`, message names the path; nothing created (above).
2. Cache: in Python, `RawCache(tmp_dir).put("s","k",2023,b"hi",{"url":"u"})` then look in `tmp_dir/s/k/`:
   `2023.gz` (gzip) and `2023.json` (sha256, url, retrieved_utc). `get("s","k",2023,None)` returns `b"hi"`.
3. `RawCache(tmp_dir).get("..","k",2023,None)` raises `InvalidCacheKey`.
4. `fill_counts()` on a small `HourlyData.empty(grid)` returns a table of
   variable / year / month / flag / count.

## Files worth reading, in order
1. `src/meteoman/core/variables.py`: the canonical column names.
2. `src/meteoman/core/model.py`: `Flag`, `Site`, `HourlyData` (`empty`, `fill_counts`).
3. `src/meteoman/core/errors.py`: error types, including the exact data-dir message.
4. `src/meteoman/core/config.py`: `Settings.from_env` and `ensure_dirs`.
5. `src/meteoman/core/cache.py`: `RawCache` and the D10 expiry helper.
6. `src/meteoman/sources/base.py`: `SourceKind`, `SourceData`, `SourceAdapter`.
7. `tests/unit/core/`: tests for each.

## Decisions beyond the plan text (for the architect)
- `HourlyData.fill_counts(tz_offset_h)` takes the site offset, because `HourlyData` has no site;
  a value counts in the month of the hour it covers (interval end minus one hour, local standard time).
  Returns a long table `variable, year, month, flag, count`.
- `HourlyData` validates that the index is UTC and the three frames line up (plan gave no checks).
- `RawCache` also has `years()`, `keys()`, `sidecar()`; `get` returns `None` for a corrupt entry
  (sha256 mismatch, bad or corrupt gzip, bad sidecar): a cache miss. `put` raises
  `DataDirMissing` if the root is gone and never recreates it (only `<source>/<key>` below it). `max_age_for_year()` implements D10 for adapters.
- Cache names (source, key) must match `[A-Za-z0-9+-][A-Za-z0-9._=+@,-]*` with no `..`.
- `Settings` is a frozen dataclass; `ensure_dirs()` creates `cache/` and `jobs/` one level deep.
  `CDSAPI_KEY` is kept out of `repr`.

## Known limits
Not tested: behaviour on the real ExFAT drive or with real `._*` files from macOS (simulated with
files named `._*`). `Settings` does not validate the tile URL or EnergyPlus path.
