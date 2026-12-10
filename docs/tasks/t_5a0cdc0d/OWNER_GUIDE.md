# T18 owner guide: history pipeline, source registry and fakes

## What changed and why

MeteoMan now has the pipeline that turns raw weather sources into one clean hourly history for a
site: fetch GHCNh station reports, put them on the local-standard-time grid, add solar data
(NASA POWER, or ERA5 when POWER cannot deliver), run quality control, fill gaps (short gaps
interpolated, long gaps from bias-corrected ERA5), and derive humidity, enthalpy, solar split and
so on. The TMY, AMY and design-day products will all consume this `History`.

There is also a `SourceRegistry` that says which adapter plays which role, and fake adapters
(fixture and synthetic) so everything can be tested and demonstrated offline
(`METEOMAN_FAKE_SOURCES=1`).

Key rule (decision D11): a station request that needs ERA5 (long gaps, or a year before 2001)
without a CDS key fails right after the station data is fetched with `CredentialsMissing`; a
request without such gaps works with no key at all.

## Run it on the Mac

    cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/t_5a0cdc0d
    uv sync --locked
    uv run pytest tests/unit/pipeline -q          # 32 tests, about 15 s, offline

A small demo in a Python shell (`uv run python`):

    from meteoman.pipeline import build_history
    from meteoman.sources.registry import SourceRegistry
    from support.synth import CHICAGO      # run from the tests/ directory, or copy the Site
    h = build_history(CHICAGO, range(2022, 2023), "station", SourceRegistry.fakes())
    h.data.values.describe(); h.stats.warnings; h.stats.fill_counts.head()

## Manual checks

1. `uv run pytest tests/unit/pipeline -q` -> `32 passed`.
2. Full gate: `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` -> all green.
3. Gap-free, no key: run `make_registry(has_key=False)` through `build_history` -> returns a
   history; `registry.reanalysis.calls == []`.
4. Long gap, no key: `make_registry(has_key=False, gaps=[("2022-03-01", "2022-03-03")])` ->
   `CredentialsMissing`; `registry.solar.calls` is empty.
5. `mode="reanalysis"` -> `(h.data.flags == 0).any().any()` is False (no OBSERVED), and
   `h.stats.warning_codes()` contains `REANALYSIS_SMOOTHS_EXTREMES`.
6. Break POWER: `make_registry(solar_error=SourceUnavailable("down"))` -> warning
   `SOLAR_FALLBACK_ERA5`.

## Files worth reading, in order

1. `src/meteoman/pipeline/history.py`: `build_history`, `History`, `HistoryStats`, `ProcessingOptions`, the whole acquire-to-derive flow and the D11 early check.
2. `src/meteoman/pipeline/align.py`: gridded sources (ERA5, POWER) onto the LST grid; wind direction via u/v for fractional offsets.
3. `src/meteoman/sources/registry.py`: `SourceRegistry` (`from_settings`, `fakes`, `require_reanalysis`).
4. `src/meteoman/sources/fake.py`: fixture and synthetic adapters, `fake_catalog` (3 stations).
5. `tests/support/synth.py`: sites and `make_registry` for tests.
6. `tests/unit/pipeline/test_history.py` and `test_registry_fakes.py`: the acceptance tests.

## Known limits

- Years are whole LST years (`range(2022, 2023)` is 8760 hours); "3-day" tests use a fixture that
  covers three days of a full-year grid, the rest comes from synthetic ERA5.
- Synthetic ERA5/POWER are plausible, not real weather (source names start with `fake-`).
- Not tested against the real services (that is the live tests of T11 to T13). The real registry is
  only checked for construction.
- The README is not updated (not in this card's file list); ProgressFn stages `fetch` can repeat.
- QC/fill thresholds are those of T14/T15; T18 only passes `short_gap_hours` and
  `max_fill_share` through `ProcessingOptions`.
- Licence filtering of GHCNh values (T32) is not done here; only the `*_source_code` columns are dropped.
