# T23 round 1 — test handoff

Branch `feat/t23-design-stats`, PR #14. Setup: `uv sync --locked`.

Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`
Expected: 768 passed (developer's local run; 766 before this round + 2 new tests).

## Cases
1. Mixed provenance (item 2): `uv run pytest -q tests/unit/design/test_stats.py -k wind_dir_eligibility`.
   24 h, nine at 30 C, all core values observed; 4 with direction 90 (observed), 5 with 270 (wind_dir flag INTERPOLATED).
   Default call: `wind_dir_deg == 90`. `eligibility={Flag.OBSERVED, Flag.INTERPOLATED}`: `270`.
   Both: `n_coincident_hours == 9`, `n_hours == 24`, `wind_speed_ms == 3.0`.
2. Mask without `wind_dir` column (item 1): `-k without_wind_dir_column`. A rule returning only the four core columns gives
   `wind_dir_deg` NaN; value, means, band, daily range, `n_coincident_hours`, `n_hours` equal the default run.
3. Docstrings (item 3): `compute_design_stats` and `pcwd` in src/meteoman/design/stats.py and
   docs/tasks/t_8b4252d1/OWNER_GUIDE.md each carry the sentence "Wind direction is eligible on its own flag...".
4. Unchanged: default eligibility, daily-range cutoff, PCWD sector convention (existing tests still pass untouched;
   tests/unit/design/test_stats_tester.py not edited).

Edge: hour with non-finite direction still counts for means, casts no vote.
