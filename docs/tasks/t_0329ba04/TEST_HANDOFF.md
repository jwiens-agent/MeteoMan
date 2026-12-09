# T15 Quality control: test handoff

## Setup
```
git fetch origin && git checkout feat/t15-qc
uv sync --locked
```

## Full suite (do not rely on a pinned count; compare with the CI run for the head sha)
```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
```
Expected: everything passes, no failures.

## T15 tests
```
uv run pytest tests/unit/preprocess/test_qc.py -v
```
All pass. Cases (API: `qc(data, site, config=None) -> (HourlyData, QcStats)`; `QcStats.counts` columns
`variable, year, month, check, count`):

| Case | Input | Expected | Criterion |
|---|---|---|---|
| range, each variable | value just outside / exactly on each §3.3 limit | outside → NaN, MISSING, `qc_failed`; on the limit passes | each check positive and negative |
| GHI limit | GHI = 1.1·ETR_horiz+50 minus/plus 1 at solar noon (ETR from `interval_sun`) | +1 fails, −1 passes; DNI same with ETR DNI | GHI above limit fails |
| GHI night / negative | 51 at night fails, 50 passes, −1 fails | as stated | range |
| spike | DB +12 K, DP +12 K, pressure +1500 Pa on one hour | only that hour fails; +9.5 K / +900 Pa passes | spike flags only spike hour |
| step negatives | sustained +12 K jump; first/last value; spike beside NaN | nothing flagged | step negative |
| stuck | 12 equal hours of DB, DP, wind speed; 11 hours; run broken by NaN | 12 fail (counted 12), 11 and broken pass | stuck |
| calm | wind speed 0 for 20 h | nothing flagged, values kept | calm not stuck |
| consistency | DP = DB+0.3 | DP = DB, not failed, `consistency_corrected` = 1 | corrected and counted |
| consistency | DP = DB+2.0 | DP NaN, `consistency` = 1 | 2 K fails |
| band edge | DP = DB+0.5 corrected; DB+0.51 fails; DP ≤ DB untouched | as stated | |
| config | `QcConfig()` defaults vs §3.3; `stuck_hours=6`; `dp_correction_band_k=1.5` | as stated | thresholds in QcConfig |
| counts | failures in June/July, LST offset −5 across the month boundary | counted in the LST month, once per value; `n_failed` equals `qc_failed` sum | stats |

## Edge cases to try by hand
- Empty grid, or a frame with only some columns (missing ones are skipped).
- Input `HourlyData` is unchanged after `qc`.
- Check each default in `QcConfig` against PLAN §3.3.
- Interpretation to judge: step = same-direction spike vs both neighbours (see OWNER_GUIDE).
