# Cleanup 4: T20/T22/T24 follow-ups

Small fixes from the reviews of the AMY, TMY and DDY pull requests (#33, #34, #35). No new feature, no plan decision.

## What changed
- AMY warnings now describe only the days delivered: a June request no longer reports gaps from January (T20 m1). The elevation of a coordinate request is estimated for the first requested year (T20 m2).
- All three product runners (AMY, TMY, DDY) reject wrong option and period types (strings, 2.5 hours, `"2023-6-1"`) with a clear `RequestError` instead of a crash or a silent conversion (T20 m5).
- TMY: FEW_YEARS lists the usable years; the hold note says what really happens; one duplicate check and one type-ignore removed; wind speed and direction are held from the same hour.
- DDY: the one cap on the cooling wet bulb is documented; the owner guide no longer says that every very cold day is re-encoded or that "nothing is clamped"; the error message for an impossible humidity ratio is shorter; the stale CI placeholder in the T24 test report is replaced.
- Tests hardened (no product behaviour changed): attributions in COMMENTS, fill counts scoped to the delivered days (fails on whole-history counts), per-year-offset TMY splice check, 41-year rejection, Feb 29 removal pinned, real report comparison, a spy for the "never relabelled" DDY upload check, one duplicate DDY test removed, filler asserts removed.
- `.gitignore` ignores `pytest-of-*/`.

## Check it
1. `uv sync --locked && uv run pytest -q tests/unit/products` – all pass (several minutes).
2. Read `docs/tasks/t_6578273a/TEST_HANDOFF.md` for each item with its PR and id, what was done and what was skipped.

## Files to read, in order
1. `src/meteoman/products/common.py` – `scoped_warnings`, `whole_number`, `iso_date`, `resolve_site(years)`.
2. `src/meteoman/products/amy.py`, `tmy.py`, `ddy.py` – use them.
3. `src/meteoman/tmy/assemble.py`, `tmy3.py` – hold wording, wind held together, duplicate check.
4. `src/meteoman/design/days.py` – cap documented.
5. `tests/unit/products/test_cleanup4.py`, `test_amy.py`, `test_tmy_tester.py`, `test_tmy_round1.py`, `test_ddy.py` – new and changed tests.

## Limits
- The EnergyPlus CI test for a high-side humidity-ratio day (T24 ACCEPT m4) was not added: it lives in `tests/eplus/`, outside the folders this card may edit.
- EnergyPlus tests are not run locally; the exact-head CI run covers them.
