# Test handoff: Cleanup 2 (t_0907839a), branch chore/cleanup-2

## Setup
    uv sync --locked

## Full suite
    uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
Expect all tests pass, 0 warnings (1527 passed, 8 skipped).

## Cases
1. **W precision (item 1).** Call `meteoman.ddy.writer._humidity_ratio_text(SimpleNamespace(humidity_ratio=W))`. For W = 1.2345e-6 and 2.3456e-9 the result is nonzero, fixed notation (digits and one dot only), relative error < 5e-4. Sweep W from 1e-10 to 0.03: all fixed notation, error < 5e-4. W = 0.0 -> `0.0`; None -> empty string.
2. **Byte identity.** For W >= 1e-4 the output equals `_num(W, 8)`. `git diff main -- tests/fixtures` is empty. NOTE: for 1e-5 <= W < 1e-4 the architect's formula gives 9 decimals, so there is one extra digit (e.g. 1.23456789e-5 -> `0.000012346`). This deviates from "byte-identical for W >= 1e-5"; confirm you accept it (it keeps the error under 5e-4 at the bound).
3. **Comment round-trip (item 2).** `reencoding_comment` for h = -1e-7 and h = nextafter(130000.0, inf): the number after `Original enthalpy:` parses to exactly h.
4. **Item 3.** `from meteoman.timegrid import from_lst` works and `from_lst` is in `__all__`; OWNER_GUIDE of t_a3105fed has no "1475" and its check 1 runs.
5. **Item 4.** `uv run pytest -q tests/unit/solar/test_solar_round3.py -k no_false_night`: 2 cases pass; the 89.5N case uses 2024-03-10..2024-03-25 and asserts positive hours exist.
6. **Item 5.** `uv run pytest -q tests/unit/test_cleanup1_tester.py -k "filtered or lookalikes"`: 3 pass. TEST_REPORT.md of t_a3105fed cites run 48405976382.

## Edge cases
- W exactly 1e-5, 1e-4, and 9.9999e-6 (decade boundaries).
- Warning count stays 0.
