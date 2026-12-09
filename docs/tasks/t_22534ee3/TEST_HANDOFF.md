# T9 round 3: test handoff

Setup: `git fetch origin && git checkout feat/t9-solar` (or this head), `uv sync --locked`.

Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q` -> expect 652 passed.

Cases (tests/unit/solar/test_solar_round3.py, run `uv run pytest -q tests/unit/solar/test_solar_round3.py`, expect 6 passed):
1. `HORIZON_TOL_DEG == 0.05` in `meteoman.solar.position`.
2. 69.40905N 5W grid [2024-01-15 13:00 UTC], GHI 5 and 88.74769N 5W grid [2024-03-15 13:00 UTC]: `sun_up` True, GHI stays 5, model != "night" (architect's table).
3. Row at 69.40905N 5W (Jan 5-15 2024) with three-probe max elevation < -0.06 deg: `sun_up` False, GHI zeroed, model "night".
4. Property: 89.5N 179.5E and 88.74769N 5W, 2024-03-14..16 hourly, 60 s SPA scan: no row with max apparent elevation > 0 is night.

Also changed: `test_solar_round2_tester.py::test_sun_up_matches_10s_scan` now asserts no false night, and false day only within 2x tolerance.

Tester extras: independent <=10 s SPA scan at two more polar-transition latitudes/dates; no false nights. Add any tests as tests/unit/solar/test_solar_round3_tester.py.
Edge: sun_up now ignores the 6 interior samples; `sun_up_fraction` is still sample-based.
