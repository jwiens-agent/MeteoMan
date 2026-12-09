# Test handoff: Cleanup 1 (t_a3105fed), branch chore/cleanup-1

## Setup
    cd <worktree> && git checkout chore/cleanup-1 && uv sync --locked

## Full suite
    uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
Expected: 1475 passed, 0 warnings (main: 1462 passed, 380 warnings).

## Cases
1. **Item 1, round trip.** `from meteoman.timegrid import lst_grid, to_lst, from_lst`; for tz in 1.13, 5.1, -9.3, 5.75, -3.5: `g = lst_grid("2023-12-31","2024-01-01",tz)`; `(from_lst(to_lst(g,tz),tz) == g).all()` is True and the result is tz-aware UTC. Covered by `tests/unit/test_cleanup1.py::test_utc_lst_utc_round_trip_is_identical` and `..._lst_utc_lst_...`.
2. **Item 1, EPW import.** `src/meteoman/epw/convert.py::_utc_index` calls `from_lst` (no `Timedelta(hours=float)` left). An EPW with time zone +1.13 imports to timestamps that `timegrid.epw_fields` accepts (whole-hour LST).
3. **Item 2, comment.** `reencoding_comment` for enthalpy -0.01 (max_db -10) contains `Original enthalpy: -0.01 J/kg`; for 130000.01 (max_db 60) contains `130000.01 J/kg`. In-range Enthalpy fields stay `78500.0` (existing test).
4. **Item 2, W digits.** HumidityRatio is written with 8 decimals (e.g. `0.00166923`; was `0.001669`). On a -40 C day the written W is within 5e-4 relative of the exact value. Golden fixture `tests/fixtures/ddy/golden_four_days.ddy` changes on one line (115) only.
5. **Item 3.** `interval_sun` docstring and the comment in `solar/position.py` carry the scope sentence. OWNER_GUIDE of t_f7a1a713, t_4a4d25d4, t_680128c0, t_22534ee3 say "start, end and clamped transit at < 90.05°" with the scoped guarantee. `test_89_5_north_window_crossing_the_horizon_has_sun_hours` (89.5N, 2024-03-10..25) has sun_up hours but not all.
6. **Item 4.** `test_dp_equal_or_below_untouched` also checks DP values, OBSERVED flags, `qc_failed` unset. `test_reverse_import_untouched` is gone (`grep -n reverse_import tests/unit/test_lst_tester_r1.py` is empty). TEST_REPORT of t_835b991a: mutation line says both sweeps fail; round 1 CI line names run 48402122868 (success).
7. **Item 5.** `uv run pytest -q` ends "1475 passed" with no warnings summary. `tests/conftest.py::pytest_configure` adds two filters, each with message, category and module: `ignore:DatetimeIndex\.dayofyear is deprecated:pandas.errors.Pandas4Warning:pvlib\.` and `ignore:Please use `import python_multipart` instead\.:PendingDeprecationWarning:importlib`. No blanket ignore.

## Edge / failure paths
- `from_lst` with |offset| > 14 raises ValueError (shares `_offset`).
- Do not touch pyproject.toml, uv.lock, .github, README, tests/eplus, scripts, src/meteoman/jobs: `git diff --stat origin/main...HEAD` lists none.
- Tester tests go in `tests/unit/test_cleanup1_tester.py`.
