# T9 round 2 test handoff (card t_4a4d25d4)

Setup: `git fetch origin && git checkout feat/t9-solar && uv sync --locked`

Full gate: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`
Expected: all green; the CI run on the final head gives the authoritative count (see PR #12 Verification).
New tests: `uv run pytest -q tests/unit/solar/test_solar_round2.py` (all pass).

## 1. Per-row endpoints
Call `interval_sun(grid, 0.0, 2.0)` for:
- `[2023-03-20 06:00]` alone, and with extra row `2023-03-21 03:00`: row 06:00 is `sun_up` True, `etr_dni` ~1379, identical in both.
- `[2023-03-20 03:00]` alone, and with extra row `2023-03-20 12:00`: row 03:00 is `sun_up` False, `etr_dni` 0, identical in both.
Test: `test_row_independent_of_non_adjacent_rows`.

## 2. Exact whole-interval test
- 67.1303 N, 5 W, contiguous hourly grid 2023-12-21 10:00..15:00 UTC: the 13:00 row (12-13 UTC) has `sun_up` True and `split_irradiance` keeps its GHI (model != night). Test: `test_polar_grazing_noon_row_kept_contiguous_grid`.
- Date line: lon 179.9, -179.9 (and 180/-180 for the transit helper): `_nearest_transit` is within 2 min of pvlib SPA transit and within 12 h of the midpoint; `sun_up` of every row over 2 days equals "any 1-minute SPA sample in [start, end] has apparent zenith < 90". Tests: `test_nearest_transit_across_date_line`, `test_date_line_midday_rows_up_night_rows_down`.
- Edge: `sun_up_fraction` is still sample-based (unchanged).
- Independent check: run a 10 s SPA scan for a sunrise, a sunset and a polar-grazing interval at another latitude and compare with `sun_up`.

## 3. Docs
- `interval_sun` docstring, `docs/tasks/t_f7a1a713/OWNER_GUIDE.md` (Decisions, ~line 54): endpoints plus upper transit, exact.
- `docs/tasks/t_680128c0/OWNER_GUIDE.md` line 6: pressure falls back to `alt2pres`; dew point forward/back-filled, dropped if entirely missing.

Optional item: `test_pressure_dew_series_reversed_varying_alignment` uses varying pressure and dew point.
