# T9 round 1: test report (card t_680128c0, PR #12, branch feat/t9-solar)

Developer head tested: 4297b43. Tester file: `tests/unit/solar/test_solar_round1_tester.py` (10 cases).

## Sandbox results (fresh `uv sync --locked`)
Commands: `uv run ruff check .`, `uv run ruff format --check .`, `uv run python scripts/check_licenses.py`, `uv run pytest -q`.
Developer head 4297b43: lint, format and licence check clean; 611 passed. With my file added: 621 passed (see final run below).
Scope check: `git diff --stat origin/main...HEAD` shows no change in epw/, ddy/, timegrid.py, core/, pyproject.toml, uv.lock, .github/.

| Case | Result |
|---|---|
| Probe 0 N 2 E 2023-03-20 05-06 UTC: sun_up True, model not night, GHI 20 kept, etr_dni > 0 | pass |
| 02:00 and 03:00 UTC same site: night, GHI 0, etr_dni 0 | pass |
| 70 N, four dates (May, Jan, Nov, Jul): `sun_up` equals "apparent elevation > 0 anywhere in [end-1h, end]" using 1-minute independent sampling | pass |
| 80 N polar night (Dec 21): all night; polar day (Jun 21): none night | pass |
| SPA sunrise at 0 N 2 E is in minute 55+ of the 05:00 hour; that interval is sun_up | pass |
| Chicago 48 h clear sky: scalar 99000 Pa vs constant Series: identical DNI, identical model, `dirint` on every daytime hour (zenith < 80) | pass |
| Series pressure with NaN gap: still `dirint`, finite DNI; reversed-order Series aligned by label, equals scalar | pass |
| Perez 120/1/120, Z 20, Td 8, I0 1367: independent hand calculation (Z' = 0.6 in cos and exp terms) and implementation both ~6455 cd/m2; old Z formula differs by more than 50 | pass |
| Perez bin 1, Z = 60 deg (clamp inactive) finite | pass |
| subinterval_times sanity | pass |

Against the old source (70b2d64) 8 of 10 fail, so the cases detect the defects.
Item 4 (docs): checked by reading and grep, not by tests.

## Coverage
Items 1, 2, 3 are each covered by tests; item 4 is docs only. The handoff was clear; nothing wrong found.

## Exact-head CI results
