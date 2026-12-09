# T3 Psychrometrics: test report (tester)

Application code unchanged. Added `tests/unit/test_psychro_tester.py` (27 tests, independent of the developer's file).

## Sandbox results (fresh `uv sync --locked`, developer head 7f68126 + tester test file)
Commands: `uv sync --locked`; `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`; `grep -rn psychrolib src/` (only a comment mentioning it, no import).
Result: lint, format, licences clean; full suite 129 passed (102 developer + 27 tester).

| Case | Result |
|---|---|
| W, enthalpy, dew point vs psychrolib within 0.1 % (−40..50 °C step 5, RH 10..100, 3 pressures) | pass |
| Wet bulb vs psychrolib within 0.02 K, excluding \|WB\|<1 °C (documented two-root zone), 3 pressures | pass |
| Round trips (T,DP)→W→DP and (T,WB)→W→WB within 0.01 K incl. ice, 3 pressures (WB near ±1 °C excluded) | pass |
| Below-freezing hand values (W≈0.0008, WB≈−11.6, DP≈−17.6; DP ≤ WB ≤ T) | pass |
| w_from_t_h inverts enthalpy | pass |
| Standard pressure 0/1000/2000 m within 1 Pa of eq. 3 | pass |
| NaN in → NaN out, scalars (float NaN) and arrays (NaN only in NaN row), all 12 functions, each argument | pass |
| 2-D arrays keep shape and match scalar results | pass |

Uncovered criteria: none. Handoff notes: accurate. Test-design notes: psychrolib floors W at 1e-7 at RH 0 (so RH 0 is skipped in ratio comparisons); wet bulb with tiny depression at low T gives W<0, returned as NaN (correct).

## Exact-head CI results
(see below, filled after push)
