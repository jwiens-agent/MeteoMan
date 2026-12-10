# T22 TMY product — test handoff (card t_e3fa35b2)

Branch `feat/t22-tmy` (worktree branch `wt/t_e3fa35b2`). Fake sources only; no network.

## Setup
    uv sync --locked
    uv run pytest tests/unit/tmy/test_assemble.py tests/unit/products/test_tmy.py -q   # expect 37 passed
    uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
    # full suite: expect 2231+ passed (2231 before the lint fixes, 8 skipped, 7 deselected)

`run_tmy` lives in `meteoman.products.tmy` (not re-exported from `meteoman.products`, because T24 owns shared files).
Entry: `run_tmy(request, registry, settings, progress=None, *, out_dir=..., job_id="tmy")`.
Request: `{"product":"tmy","location":{lat,lon,elevation_m,tz_offset_h,name},"period":{"start_year":Y1,"end_year":Y2}}`
(see `tests/unit/products/test_tmy.py::_request` for a complete example; station mode needs `"mode":"station"` and `location.station_id`).

## Cases
| # | Input | Expected | Criterion |
|---|-------|----------|-----------|
| 1 | period 2019-2024 (2020 and 2024 leap), reanalysis | EPW has exactly 8760 rows, no Feb 29, `read_epw_file` accepts it, file `MeteoMan_TMY_N41.98_W087.91_2019-2024.epw`, no zip | 8760 rows incl. leap years; passes read_epw |
| 2 | same | EPW Year column is constant within each month = the chosen year; COMMENTS 2 lists "Jan YYYY, Feb YYYY …"; `report.tmy.months` equal | selected year in COMMENTS 2 and report |
| 3 | Unit `test_assemble.py::test_smoothing_a_6_k_step…` | DB across a 6 K boundary step = 10 + 6·(p+1)/13 for p=0..11, strictly increasing; untouched elsewhere | smoothing monotone |
| 4 | `test_solar_is_unchanged_byte_for_byte` | GHI/DNI/DHI bytes equal the spliced source | solar not smoothed |
| 5 | period 2020-2021 | `RequestRejected` ("at least 3 years … has 2"); no source is called for 1 year | 2-year range rejected |
| 6 | period 2019-2023 | warning `FEW_YEARS` in report, result.warnings, COMMENTS 2, report.md; 8760 rows | 5-year warns |
| 7 | period 2012-2021 | no `FEW_YEARS` | 10 years OK |
| 8 | period 2019-2021 | accepted (3 years) with FEW_YEARS | boundary |
| 9 | report.json | `job.request` equals the request verbatim; `mode == "reanalysis"`; finite floats; codes known; sha256 of EPW | T19 contract |
| 10 | station mode, gap 2021-03-01..25, 2019-2023 | Mar 2021 in `excluded_months`, never the chosen March, one `MONTH_EXCLUDED` warning listing "2021-03" | architect note D1 |
| 11 | reanalysis mode | no `MONTH_EXCLUDED` warning, `excluded_months == []` | readable report |
| 12 | station mode, 2021 fully gapped, range 2020-2022 | `RequestRejected` "Only 2 usable year(s)" | < 3 usable years |

## Edge cases to try yourself
- Range of 40 years OK; 41 years → `RequestError` "at most 40".
- end < start; missing period; `options.tmy_weights` with an unknown key → `RequestError`.
- Several leap years in range; different tz offsets (assemble tests use 0, 5.5, -9).
- `scripts/eplus_check.py` on a generated TMY EPW (arm64 EnergyPlus 26.2.0 in ~/scratch/t_e3fa35b2/, delete afterwards).
