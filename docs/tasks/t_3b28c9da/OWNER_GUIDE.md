# T4 round 1 owner guide

Fixes the architect's findings on PR #8. `utc_years_needed` now needs `keyed_by`: "interval_start" (POWER, unchanged) or "valid_time" (ERA5, GHCNh). "valid_time" also covers the neighbouring year so ERA5 data is not short at 12/31 hour 24. Optional `margin_h` widens the range (GHCNh: 0.5). Source data not on whole UTC hours now raises instead of giving all-NaN. The module docstring now says how GHCNh is handled.

Check: run `uv run pytest -q tests/unit/test_timegrid.py`; the new tests are at the end. For example `utc_years_needed([2023], 0, keyed_by="valid_time")` gives `[2023, 2024]`.

Files, in order: src/meteoman/timegrid.py, tests/unit/test_timegrid.py, docs/tasks/t_57f88162/OWNER_GUIDE.md.
