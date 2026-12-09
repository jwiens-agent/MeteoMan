# T9 round 1: test handoff (card t_680128c0, branch feat/t9-solar, PR #12)

## Setup
```
git fetch origin && git checkout feat/t9-solar && git pull --ff-only
uv sync --locked
```
Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`
Expected locally: 611 passed (595 before + 16 new in `tests/unit/solar/test_solar_round1.py`). Use CI as the count of record.

## Item 1: night means the whole interval
* Input: `split_irradiance(DatetimeIndex(["2023-03-20 06:00"], tz="UTC"), [20.0], 0.0, 2.0)`.
  Expected: `model` is not `night`, `ghi` stays 20.0, `sun["sun_up"]` True, `etr_dni` > 0.
* Test `test_sunrise_or_sunset_at_interval_edge_is_not_night_and_ghi_kept` (8 cases): SPA
  (`sun_rise_set_transit_spa`) sunrise in minutes 55-58.5 and sunset in minutes 1.5-5 of an hour at four
  sites; those intervals are not night and GHI 20 is preserved.
* `test_interval_wholly_dark_is_still_night`: 0 N 2 E 02:00 and 03:00 UTC are `night`, GHI 0.
* Edge case to try: a polar-day/night transition site (for example 70 N, mid-May and late January);
  `sun_up` must be False only when the sun is below the horizon throughout `[end-1h, end]`.
  Covers: architect change 1.

## Item 2: pressure Series alignment
* Chicago (41.98, -87.9, 200 m) clear-sky GHI over 48 h: `decompose(..., pressure_pa=99000.0)` and
  `pressure_pa=pd.Series(99000.0, index=grid)` give identical DNI and identical `model`,
  `dirint` at every hour with zenith < 80 (the first, near-horizon hour is `erbs` in both).
* `test_pressure_series_nan_falls_back_to_default_not_erbs`: one NaN pressure does not switch hours to Erbs.
* `test_dew_point_series_is_aligned_to_the_grid`: constant dew point Series equals scalar.
  Covers: change 2.

## Item 3: Perez Eq. (10), bin 1
* `perez_illuminance` with GHI/DNI/DHI = 120/1/120, Z = 20, Td = 8, I0 = 1367: `zenith_lum_cd_m2` = 6455 (+-1).
  Hand arithmetic is in the test docstring: Delta = 0.093349, Z' = 0.6 rad, Lz = 120 * 53.7918.
* Confirm the test fails if `np.cos(z_lum)` in `_illuminance` is replaced by `cosz`. Covers: change 3.

## Item 4: docs
* `docs/tasks/t_f7a1a713/OWNER_GUIDE.md` names T15 (QC limits) and T17 (derivations) and states the
  whole-interval night rule; `TEST_REPORT.md` has no "see below" CI pointer.

## Scope
`git diff --stat origin/main...HEAD` must show no change in `src/meteoman/epw/`, `ddy/`,
`timegrid.py`, `core/`, `pyproject.toml`, `uv.lock`, `.github/`.
