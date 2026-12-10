# Cleanup 3: cache permanence for ERA5/GHCNh, SourceUnavailable family, nits

Kanban card: t_919ec8e0

## What changed and why
These are the architect's accepted follow-ups from PR #29 and #30.
1. **ERA5 and GHCNh caches** now decide "permanent" from the cache entry itself, as POWER already does. Before, a year written mid-year was frozen as soon as 90 days passed after year end, even though it lacked the last months. Now ERA5 stores the date the entry runs to (`end`); an entry with a missing or shorter `end`, or a missing/naive/future `retrieved_utc`, is refetched. An entry is permanent only if it was retrieved more than 90 days after the year was fully published (ERA5: year end + 7 days; GHCNh: year end). Otherwise it lasts 24 h from retrieval. Old ERA5 entries have no `end`, so they are fetched once more.
2. **Errors for T18.** `CdsRequestError`, `Era5FormatError`, `GhcnhError` and `GhcnhFormatError` are now `SourceUnavailable`. `CredentialsMissing` is not (a missing key is a setup error, not a fallback case). `SourceUnavailable` already lived in `core/errors.py`; `power.py` re-exports it.
3. **Future stamps.** The shared helper `entry_retrieved` in `core/cache.py` treats a `retrieved_utc` more than 5 minutes ahead of the clock as a miss.
4. **PR #30 nits**: docs in `docs/tasks/t_c9e0a27d/` corrected; the POWER whole-year attribution test now uses a reply ending Dec 31 h23 (labelled Jan 1 00:00), so it fails without the fix; the doc-wording test is removed.
5. **Warnings**: the 4 pandas warnings from GHCNh are gone (cast to object before `fillna("")`).
6. **EPW ceiling**: a ceiling of 22000 m or more is written as `77777` (EPW "unlimited"); the canonical frame keeps 22000.

ERA5 now stamps `retrieved_utc` with the adapter's injected clock (was the wall clock), so reading and writing use one clock.

## Run it
```
uv sync --locked
uv run pytest -q
```
Expect 2025 passed, 8 skipped, 7 deselected and no warnings line.

## Manual checks
1. `uv run pytest -q tests/unit/sources/test_cleanup3.py` -> 19 passed.
2. `uv run pytest -q tests/unit/epw/test_writer.py -k ceiling` -> 1 passed (writes `77777`).
3. `uv run pytest -q -W error` -> no warnings turned into errors.

## Files worth reading, in order
1. `src/meteoman/core/cache.py` – `entry_retrieved`, the one rule for all three sources.
2. `src/meteoman/sources/era5.py` – cache read in `fetch_year`, `end` in the sidecar, error bases.
3. `src/meteoman/sources/ghcnh.py` – cache read, error bases, the `fillna` fix.
4. `src/meteoman/sources/power.py` – now uses the shared helper (same behaviour plus the future-stamp rule).
5. `src/meteoman/epw/writer.py` – `_epw_value`, the 77777 rule.
6. `tests/unit/sources/test_cleanup3.py`, `tests/unit/epw/test_writer.py` – the new tests.

## Limits
- Existing ERA5 cache entries lack `end` and are refetched once.
- Only 22000 m and above becomes 77777; the reader/validator are untouched.
- Not tested against the live CDS or NOAA servers.
