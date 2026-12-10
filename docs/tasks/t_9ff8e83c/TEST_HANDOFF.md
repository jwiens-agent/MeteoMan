# T20 AMY product: test handoff

Branch `feat/t20-amy` (pushed from the worktree branch `wt/t_9ff8e83c`), PR "T20: AMY product" (draft).

## Setup

```
git fetch origin && git checkout feat/t20-amy
uv sync --locked
```

Full gate (expected: ruff clean, licences OK, **2183 passed, 8 skipped, 7 deselected**, 0 warnings):

```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest
```

T20 tests only: `uv run pytest tests/unit/products -q` → **35 passed**.

## API under test

```python
from meteoman.products import run_amy
res = run_amy(request, registry, settings, progress=None, *, out_dir=None, job_id="amy")
```

`request` is a `JobRequest` JSON dict (T26 does not exist yet): `location` is `{station_id[, tz_offset_h]}` or `{lat, lon[, elevation_m, tz_offset_h, name]}`; `mode` optional; `period` is `{start, end}` ISO dates; `options` may hold `short_gap_hours`, `max_fill_share`.
`res` is a `ProductResult`: `files` (EPWs), `report`, `report_json`, `report_md`, `bundle` (zip, `None` for one file), `warnings`, `deliverables`.
Use `SourceRegistry.fakes()` or `tests/support/synth.make_registry()`; never a real registry. Settings: `Settings(data_dir=tmp, cache_dir=tmp/"cache", jobs_dir=tmp/"jobs")` with `jobs` created, and pass `out_dir=`.

## Test cases

| # | What | Input | Expected | Criterion |
|---|------|-------|----------|-----------|
| 1 | Two partial years | lat/lon Chicago (-6 h), `2023-03-15`→`2024-02-10`, fakes | `MeteoMan_AMY_N41.98_W087.91_2023.epw` and `..._2024.epw`, `report.json`, `report.md`, one `.zip` holding all four. 2023 DATA PERIODS `3/15`–`12/31` (Wednesday), 2024 `1/1`–`2/10` (Monday). 2023 has 7 008 rows (292 days), 2024 has 984. Leap flag (HOLIDAYS first field) No for 2023, **Yes for 2024** | A1, T20 acceptance |
| 2 | Full year | `2023-01-01`→`2023-12-31`, station mode, `station_id` USW00094846 | one EPW, 8760 rows, no NaN in dry bulb, dew point, RH, pressure, wind speed, GHI, DNI, DHI; no zip | AC1 offline |
| 3 | OBSERVED values | same; recompute with `regularise` on the raw fake station reports | at hours flagged OBSERVED, EPW dry bulb equals the regularised value rounded to 1 decimal; pressure rounded to integer Pa | AC1 offline |
| 4 | Attributions | case 1 | COMMENTS 1 contains "Contains modified Copernicus Climate Change Service information 2023", the NASA POWER acknowledgement and "POWER Project's Hourly", the ERA5 DOI; COMMENTS 2 has `Mode: reanalysis.` and the period | A2, licensing rows 4–5 |
| 5 | Reader validation | every written file | `read_epw_file` accepts it (also done inside `run_amy`) | |
| 6 | Report contract | case 1 | `job.request` equals the request exactly; `mode` is the effective mode (`reanalysis` for lat/lon without mode, `station` for a station without mode); outputs list every EPW with 64-char sha256; fill counts only for months in the range; the JSON re-validates as `Report` | T19 contract |
| 7 | Warnings | station mode, POWER missing 2 GHI hours (see `_HoleySolar` in the test) | `GAPS_UNFILLED` in `report.warnings`, in `res.warnings`, in COMMENTS 2 and in `report.md` | A2 |
| 8 | `local_fields` | tz in −10, −6, 0, 5.75, 12 | equals `timegrid.epw_fields` (it now delegates) | rev. 1 |

## Edge cases to try with your own dates

- Leap years: `2024-02-01`→`2024-02-29` (one file, 696 rows, leap Yes, period `2/1`–`2/29`); `2023-02-01`→`2023-02-28` (leap No).
- Year crossing at a negative offset: `2023-12-30`→`2024-01-02` at tz −6 (and +9.5): each file 48 rows; 2023 ends `12/31` hour 24, 2024 starts `1/1` hour 1.
- Single partial month, e.g. `2023-06-01`→`2023-06-30`: one EPW, no zip.
- Failure paths (all raise `RequestError` before any source is called): missing `period` or `location`; invalid date; end before start; more than 30 calendar years; lat outside ±90; `mode="station"` without `station_id`; unknown `station_id`; `max_fill_share` 2.
- `progress` is called with a non-decreasing fraction and ends at `("write", 1.0)`.
- With `out_dir` omitted, files go to `<jobs_dir>/<job_id>/` (`jobs_dir` must exist).
- Two zips of the same inputs are byte-identical.

## Notes for the tester

- Add tests only as `tests/unit/products/test_amy_tester.py`.
- `eplus_check.py`: its annual run covers Jan 1 – Dec 31, so generate a full-year EPW (`2023-01-01`→`2023-12-31`, OWNER_GUIDE fake-source recipe with the dates changed) and use the DDY `tests/fixtures/ddy/golden_four_days.ddy`: `ENERGYPLUS_DIR=... uv run python scripts/eplus_check.py <epw> <ddy>`.
- The report's `warnings` also contains `MONTH_EXCLUDED` for months outside the requested days when the whole year was built (history always covers whole calendar years); this is T18 behaviour, not changed here.
