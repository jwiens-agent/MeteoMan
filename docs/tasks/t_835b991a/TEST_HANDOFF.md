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

## Round 1 (fix round: band tolerance, single conversion path)
Setup: `uv sync --locked`. The earlier "expect 1278 passed" is stale; the full suite now gives 1434 passed on this head (merged with main 6e0137a).

1. `qc.py` has `_BAND_TOL_K = 1e-9` and `above = (dp - db) > cfg.dp_correction_band_k + _BAND_TOL_K`; `corrected = (diff > 0) & ~above` is unchanged; band validation (finite, >= 0) is kept.
2. `uv run pytest tests/unit/preprocess/test_qc.py -q -k band_endpoint` (9 tests). Full sweep: every DB -60.0..34.4 C in 0.1 K steps (parsed from text, e.g. `"-322e-1"`); the upper end is 34.4 because DP = DB + 0.6 must stay within the 35 C dew-point range limit.
   - DP = DB + 0.5: DP becomes DB exactly, flag stays OBSERVED, `qc_failed` not set, `consistency_corrected` count incremented, `consistency` count 0.
   - DP = DB + 0.6: DP is NaN, `qc_failed` set, `consistency` count incremented, `consistency_corrected` 0.
   - Spot values 0.6, 31.7, -1.1, -8.3, -32.2, -0.4, -0.8 are covered by a ramp around each.
   - Mutation check: setting `_BAND_TOL_K = 0.0` makes 8 of these fail.
3. `epw_fields` calls `to_lst` after `_check_utc` (single conversion path): `uv run pytest tests/unit/test_timegrid_lst.py -q` passes.
4. `epw/build.py` no longer carries the "T4, not yet merged" note (`grep -n "not yet merged" src/meteoman/epw/build.py` prints nothing).
5. New `test_ground_monthly_mean_buckets_jan1_hour1_in_january` (7 offsets): Jan 1 hour 1 sentinel lands in January, December mean is 0.
6. OWNER_GUIDE: no suite count; Limits says EPW-to-UTC import (fractional header offsets possible) is unchanged and out of scope.
Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`: expect 1434 passed.
