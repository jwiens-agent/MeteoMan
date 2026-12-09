# T16 round 1 test handoff

Setup: `git fetch origin && git checkout feat/t16-gap-fill && uv sync --locked`

Full suite: `uv run pytest -q` (expect 935 passed locally; use the CI count for the exact head).

New tests are at the end of `tests/unit/preprocess/test_fill.py`. Run them with `uv run pytest tests/unit/preprocess/test_fill.py -q`.

| # | Test | Input | Expected |
|---|------|-------|----------|
| 1 | `test_absent_core_column_counts_like_all_missing_column[absent / all_missing]` | January, pressure column removed vs all MISSING | share 0.25 in both, January excluded, no exception |
| 2 | `test_non_finite_era5_excluded_from_bias_and_fill[+inf / -inf]` | 240 observed hours, one ERA5 inf on an observed hour (index 600) and one on a gap hour (index 100) | n_overlap == 239, corrected False, finite uncorrected fills, FILL_UNCORRECTED_REANALYSIS warning, hour 100 stays NaN/MISSING |
| 3 | `test_nan_only_era5_gap_stays_missing` | ERA5 NaN across the gap | gap stays NaN, flag MISSING |
| 4 | `test_overflowing_ratio_result_is_not_written` | wind ratio model (1e300/1e-10) applied to ERA5 1e100 | cells stay NaN/MISSING |

Edge checks: an existing `test_fill_tester.py` is unchanged. Only `src/meteoman/preprocess/fill.py`, `test_fill.py` and the owner guide were edited.
