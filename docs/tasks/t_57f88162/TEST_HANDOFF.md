# T4 Time grid and conventions: test handoff

Branch `feat/t4-timegrid`. Files: `src/meteoman/timegrid.py`, `tests/unit/test_timegrid.py`.

## Setup
```
git checkout feat/t4-timegrid
uv sync --locked
```

## Full suite
```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest
```
Expected: lint clean, licence check OK, all tests pass (the one pre-existing warning is not from T4).
T4 alone: `uv run pytest -q tests/unit/test_timegrid.py` (all pass).

## Conventions to keep in mind
Grid = UTC instants of LST hour ends: `lst_grid(start, end, tz)` gives `LST - tz`. EPW hour 24 = interval ending 00:00 LST next day.
For a grid instant `u0 + g` (u0 a whole UTC hour, `g = (-tz) mod 1`), value = `(1-g)*x(u0) + g*x(u0+1h)`. Both `align_*` functions use this.
`utc_years_needed` attributes a source interval to the year of its **start** (POWER stamp year).

## Test cases (each over offsets -10, -6, 0, 1, 5.5, 5.75, -3.5, 12, 14)
1. Grid length. `len(lst_grid(date(Y,1,1), date(Y,12,31), tz))` = 8760 for 2023, 8784 for 2024; also 2100 (8760) and 2000 (8784). Regular 1 h steps, UTC. (AC: 8760/8784.)
2. First/last EPW row. `epw_fields(grid, tz)`: first `(Y,1,1,1)`, last `(Y,12,31,24)`, all years = Y. (AC: first `1/1 hour 1`, last `12/31 hour 24`.)
3. Grid instants. First = `Y-01-01 01:00 UTC - tz`, last = `(Y+1)-01-01 00:00 UTC - tz`.
4. `utc_years_needed([2023], tz)`: tz in {1, 5.5, 5.75, 12, 14} -> `[2022, 2023]`; tz in {-10, -6, -3.5} -> `[2023, 2024]`; tz 0 -> `[2023]`. `([2021, 2022], 5.5)` -> `[2020, 2021, 2022]`. (AC: previous year for positive, next year for negative.)
5. Conservation. On the profile `f(t) = 1 + 0.8 sin(2 pi (t-9h)/24)` (hourly source values = exact integrals), `align_interval` daily LST sums vs the exact integral over each LST day: relative error < 1e-9 for whole-hour offsets (-10, -6, 0, 1, 12, 14), < 1 % for 5.5, 5.75, -3.5. Both `how="mean"` and `"sum"`. (AC: conservation.)
6. Whole-hour interval alignment is an exact relabel (`==` source reindexed to grid).
7. Fractional weights by hand: source `[10,20,30,40]` ending 01:00..04:00 UTC, target ending 02:15 -> `0.75*20 + 0.25*30 = 27.5`.
8. Instantaneous: whole-hour = exact pick; fractional on a linear series is exact (1e-9); NaN neighbour or missing data -> NaN, no extrapolation; a missing next hour does not matter when g = 0.
9. POWER vs ERA5: POWER stamp 17:00 (`power_stamp_to_interval_end` -> 18:00) and ERA5 accumulation labelled 18:00 give identical aligned values; for whole-hour zones the value lands in EPW hour `(18 + tz) mod 24` (or 24) on the right day (tz -6: hour 12; tz +12: next day hour 6). Unshifted POWER stamp is one hour early (tz -6: hour 11 not 12).

## Failure paths
- `|tz| > 14`, NaN, inf -> `ValueError`; end date before start -> `ValueError`.
- Naive or non-UTC index on source data/grid -> `ValueError`; duplicate source timestamps -> `ValueError`; `how` other than mean/sum -> `ValueError`.
- `epw_fields` on a grid not on whole LST hours (e.g. UTC grid with tz 5.5) -> `ValueError`.
- `power_stamp_to_interval_end` with a list -> `TypeError`; naive stamps are treated as UTC.

## Not covered here (by design)
Zeroing solar below the horizon needs solar geometry; it belongs to the solar/preprocess tasks.
