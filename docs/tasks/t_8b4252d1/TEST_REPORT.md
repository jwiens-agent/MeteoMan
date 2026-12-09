# T23 TEST_REPORT (tester)

Developer head under test: b41126f. Added by tester: `tests/unit/design/test_stats_tester.py` (7 cases) and this report. No application code changed.
The tests use their own formulas (hand-rolled linear quantile, Hyland-Wexler saturation pressure over water and ice, bisection wet-bulb from the ASHRAE humidity-ratio equation, enthalpy 1006 t + W(2501000 + 1860 t)). They do not call `meteoman.psychro`.

## Sandbox results (fresh `uv sync --locked`)
Commands: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`
Result: lint, format and licences OK; full suite 766 passed, 1 warning (759 developer + 7 tester).

| Case | Result |
|---|---|
| Cooling 0.4/1/2 % and heating 99.6/99 % DB equal hand-interpolated quantiles (random 700 h); 1..1000 gives 996.004 | PASS |
| MCDB/MCWB/mean dp/mean h for 12 coincident hours (30 °C, dp 15 and 17) vs own wet-bulb (tol 0.02 K) | PASS |
| Widening on db 1..100: band 8.0, 4 doublings, count matches hand count, in CSV | PASS |
| PCWD: modal sector 90 (88, 92, 90, 91 vs 270, 271, 358), 358/2 -> 360, 94.9 -> 90, 95.0 -> 100, calm (<= 0.5) ignored, none -> NaN and blank CSV | PASS |
| Daily range from crafted days with a non-observed day (19 valid hours excluded), vs hand mean | PASS |
| Negative enthalpy (db -40..-20): value and coincident h negative, equal own quantile (tol 5 J/kg), CSV keeps minus | PASS |
| Excluded month (2020-01), non-observed hours unused by default, `eligibility={0,1}` includes them, configurable percentile sets, CSV header character-for-character as §3.7 | PASS |

Note: my first negative-enthalpy check failed by 66 J/kg because my own formula used the water saturation curve below 0 °C. The code uses the ice curve there, which is correct. I fixed the test, not the code.

## Acceptance criteria coverage
All seven criteria (uniform percentiles, exact MCWB/MCDB, widening reported, daily range, exclusions/non-observed, CSV columns, configurable percentiles) are covered by developer tests and by my independent tests. None are uncovered.

## Handoff notes
The handoff was clear and could be followed. The developer's interpretation choices (PCWD sector centred on multiples of 10 with north as 360; enthalpy rows' daily range uses enthalpy exceedance hours; per-month excluded-months list) match PLAN §3.7 wording and I found no conflict. PLAN does not define the sector boundaries, so the owner may want to confirm them.

## Exact-head CI
