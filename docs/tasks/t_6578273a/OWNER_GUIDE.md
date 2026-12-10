# Cleanup 4: T20/T22/T24 follow-ups

Small fixes from the reviews of the AMY, TMY and DDY pull requests (#33, #34, #35). No new feature.

## What changed
- AMY warnings now describe only the days delivered: a June request no longer reports gaps from January (T20 m1). The elevation of a coordinate request is estimated for the first requested year (T20 m2).
- Product runners reject wrong option and period types (strings, 2.5 hours, `"2023-6-1"`) with a clear `RequestError` instead of a crash or silent conversion.
- TMY: FEW_YEARS lists the usable years; the hold note and guide text say what really happens; one duplicate check removed; a type-ignore removed.
- DDY: the one cap on the cooling wet bulb is documented (code docstring and guide); the "nothing is clamped" claim now says which two bounds exist; the error message for an impossible humidity ratio is shorter.
- `.gitignore` ignores `pytest-of-*/`.

## Check it
1. `uv sync --locked && uv run pytest -q tests/unit/products/test_cleanup4.py tests/unit/products/test_amy.py` – all pass.
2. Read `docs/tasks/t_6578273a/TEST_HANDOFF.md` for the list of items done and skipped.

## Files to read, in order
1. `src/meteoman/products/common.py` – `scoped_warnings`, `whole_number`, `iso_date`, `resolve_site(years)`.
2. `src/meteoman/products/amy.py`, `tmy.py`, `ddy.py` – use them.
3. `src/meteoman/design/days.py` – cap documented.
4. `tests/unit/products/test_cleanup4.py`, `test_amy.py`.

## Limits
Several test-only follow-ups (T24 m4/m6, T22 m6) were not done; see TEST_HANDOFF. EnergyPlus tests not run locally.
