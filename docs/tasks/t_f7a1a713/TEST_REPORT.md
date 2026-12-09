# T9 TEST_REPORT (tester)

## Sandbox results (fresh `uv sync --locked`, developer head ed46b96 + tester test file)
Commands: `uv sync --locked`; `uv run ruff check .`; `uv run ruff format --check .`;
`uv run python scripts/check_licenses.py`; `uv run pytest -q`; `uv run pytest tests/unit/solar/test_solar_tester.py -q`.
- Lint, format, licence check: clean. Full suite on ed46b96: 583 passed (200 s).
- Tester file (12 cases): 12 passed. Full-suite count with it is read from the exact-head CI run on PR #12.

## Tester cases (tests/unit/solar/test_solar_tester.py, independent scalar code, not reusing the developer's tests)
| Case | Result |
|---|---|
| IR Clark-Allen recomputed by hand: 20/10 C clear = 341.2 (ln(283.15/273)=0.036491; 0.814879*5.6697e-8*293.15^4) | pass |
| IR independent formula, 20/10 N=10, -5/-10 N=5, 35/25 N=3 | pass (3) |
| Perez global illuminance recomputed from Table 1/4, eqs. 1-6: clear, intermediate, overcast (bin 1) | pass (3, rel 1e-3) |
| Solar-noon hour vs separate NOAA/Spencer EoT: -87.9/-6, -3.7/+1, 151.2/+10, 82.5/+5.5, five dates each; EPW hour identical | pass (4) |
Table 4 global rows were also checked against the paper from my own copy; the developer's rows match.

## Acceptance criteria coverage
AC7 (3 longitudes + 5.5), DNI within 10 % of pvlib, closure after split, 5 IR cases, 3 Perez cases: all covered by the developer's tests (TEST_HANDOFF table) and run green; IR/Perez/noon independently redone above. Uncovered: none.

## Handoff notes
Handoff was accurate and followable. It says "do not rely on a fixed count", fine.

## Exact-head CI
The exact-head CI evidence is recorded on PR #12 (https://github.com/jwiens-agent/MeteoMan/pull/12), in the Verification section of the PR body and in the `ci` run for the branch head; the round-1 fix card (t_680128c0) repeats it.
