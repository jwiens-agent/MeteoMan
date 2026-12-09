# Test handoff: shared LST conversion (t_835b991a)

Branch `fix/lst-offset`. Setup: `uv sync --locked`.

## Cases
1. Grep: `grep -rnE "tz_convert\(None\) \+|Timedelta\(hours=.*tz_offset|to_timedelta\(tz" src` must print nothing. Every LST conversion goes through `meteoman.timegrid.to_lst`. Covers: no float-hour expression remains.
2. `uv run pytest tests/unit/test_timegrid_lst.py -q` gives 84 passed. Offsets 5.1, -9.3, 5.75, -3.5, 12.75, 0, -6 at the New Year (2023-12-31..2024-01-01) and the Jan/Feb boundary. Each consumer (qc stats, fill_counts and fill shares, design stats `_hour_table`, tmy `daily_indices`, epw `local_fields`) must give the same (year, month) counts as `epw_fields`, so Jan 1 hour 1 falls in January 2024.
3. Manual: `to_lst(lst_grid('2023-12-31','2024-01-01',5.1),5.1)[0]` is `2023-12-31 01:00:00` and every value is on a whole hour.
4. QC (`tests/unit/preprocess/test_qc.py`): `QcConfig(dp_correction_band_k=x)` raises ValueError for -0.1, nan, inf, -inf; 0.0 is accepted. A DP exactly DB+band is corrected, not failed. `QcConfig(stuck_tolerance=0)` now raises TypeError (knob removed). Stuck = exactly equal; calm exclusion is wind speed == 0.
5. Quarter-hour offsets: no behaviour change; the existing suite passes unchanged.

## Full suite
`uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`: expect 1278 passed.
