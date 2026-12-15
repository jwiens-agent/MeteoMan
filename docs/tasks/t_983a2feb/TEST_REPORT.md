# T35 test report (tester)

Branch `feat/t35-ddy-reader`, PR #55. Developer head 3ca374d. Tests: `tests/unit/ddy/test_reader_tester.py` (86 cases, written independently of the developer's tests; it has its own IDD parser and its own expected values).

## Commands and results
- `uv run pytest -q tests/unit/ddy/test_reader_tester.py` -> 86 passed.
- `uv run pytest -q tests/unit/ddy` -> 340 passed (developer's 254 + my 86).
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run python scripts/check_licenses.py` -> clean.
- `git diff a6951f5 --stat -- src/meteoman/ddy/model.py src/meteoman/ddy/writer.py pyproject.toml uv.lock` -> empty (untouched).
- Full suite: `pytest -n 2 --dist loadfile` in this sandbox: 3171 passed, 8 skipped, then the xdist controller crashed (worker lost, sandbox out of memory; no test failure text). A serial run was killed by the OOM killer (exit 137). I could not get a clean local full-suite count; the CI result below is the full-suite evidence.

## Cases (all PASS)
- A. Tables vs IDD (own parser): name, order, units, min, max, exclusive flag, choices, required, default for all 6 + 28 fields; Elevation -300 / 8900 exclusive, only one exclusive field.
- B. golden_four_days (object lines 11/41/71/103, field lines = object line+1+i); synthetic fixture: 14 days in order, 4 humidity types, both solar models, 2 ignored objects and one note; writer output round trip.
- C. Variations give the same values as the plain text: LF/CRLF/CR (same line numbers), mixed endings, BOM bytes and str, cp1252 name plus one note, latin-1 fallback note, valid UTF-8 no note, lowercase types and keys (canonical value, text as written), tabs, comments containing `,` and `;`, several fields/objects on one line, one field per line (exact lines), numbers `.4 -1.5 +7 1. 2e1 1.5E+02`, `7.0` for an integer, omitted trailing and blank fields take defaults (`is_default`, `text`, `line`).
- D. Each §12.3 error with exact line and IDD field name: unclosed `;` (at EOF, next object starts inside, stray text), 9 non-numeric spellings (day and site), unknown choice (4 fields), exact message for max 70 C and min 0 deltaC, Elevation exclusive maximum (8899.9 accepted, 8900 rejected), inclusive boundaries, integer with fraction (2 fields), 6 invalid day/month pairs and 4 valid ones, each of the 6 required fields blank or truncated (line = object line), missing Site name, too many fields (day and site), two Site:Location (names first line), no design day (5 inputs, line 1), line numbers under CRLF/CR/BOM, `DdyParseError` is a `MeteoManError` and `str(e) == "line N: message"`.
- E. Notes: ignored objects counted (case-insensitive grouping), missing Site:Location gives `location is None`, duplicate names kept with one note.

## Acceptance coverage
Every criterion in PLAN §20 T35 is covered: tables equal IDD; file order and hand-checked fields (also the developer's `GOLDEN_EXPECTED` tables, which I did not duplicate); each formatting variation; each error class with exact line and field name; ignored objects and note; model/writer unchanged (diff check). Uncovered: none.

## Handoff notes
- Handoff was clear and reproducible. The Site:Location 6-field deviation matches the vendored IDD and the existing writer test; I confirm it (a tester check of the IDD shows 6 fields).
- My first-draft failures were my own line arithmetic, not product defects. No product defects found.

## CI
See the card summary for the check names, run id and head sha.

## Round 1 (fix for the architect's CHANGES, developer head 244fdcc)

Independent tests: `tests/unit/ddy/test_reader_tester_r1.py` (23 cases, all PASS).

| Case | Result |
|---|---|
| Day named `Training Site:Location` / `My SizingPeriod:DesignDay` parses, name kept | PASS |
| `Version,26.2` missing `;` before the first object: error line 1; between two days: the `Version` line | PASS |
| Unknown ignored object `Foo,` missing `;`: error at its line | PASS |
| `Site:Location` missing `;` before `Version,26.2;`: error line 1, "Site:Location has no closing" | PASS |
| Day `;` deleted before next day: error at first day's line | PASS |
| Day `;` typed as `,` before next day, and before a `Site:Location`: first day's line | PASS |
| Name `Site:Location Day` on one line is not flagged | PASS |
| Last `,` running into unknown `Foo;` keeps the extra-fields error | PASS |
| Month `1e999`, `-1e999`, `inf`, `nan`, `Infinity`: DdyParseError with Month line and field name | PASS |
| Daily Dry-Bulb Temperature Range `1e999`: line, field name, "finite" | PASS |
| Latitude `1e999`: line 3, field name | PASS |
| Month `7.0000000000000001`, Day of Month `21.0000000000000001`: DdyParseError with line and field | PASS |
| Month `7`, `7.0`, `0.7e1`, `70e-1`, `+7` accepted as 7; `7.5` rejected | PASS |

Commands: `uv run pytest -q tests/unit/ddy` -> 382 passed; `ruff check`, `ruff format --check .` clean.
Full suite: `uv run pytest -n auto --dist loadfile` is killed for memory in my sandbox (the workers die; same as the developer reported), so CI is the full-suite check. The rest outside tests/eplus and tests/unit/products was also cut off in the sandbox.
Round 1 doc fixes verified in the diff: OWNER_GUIDE says `line 29`; this report uses full model.py/writer.py paths. `model.py`, `writer.py` unchanged in the round 1 diff.
Notes: handoff was clear. The known limit (a day named exactly `SizingPeriod:DesignDay` alone on a line) follows rule (b) as written.
CI: see the card summary.

## Round 2

Tests: `tests/unit/ddy/test_reader_tester_r2.py` (49 cases), all through `read_ddy`.

| Case | Result |
|---|---|
| R2-1/R2-2 Month `1e-9999999999999999999`, `0e9999999999999999999`: exactly `DdyParseError`, Month line, field `Month` | PASS |
| R2-3 Month and Day of Month, 19 extreme values each (`1e999`, `-1e999`, `1e-999`, `inf`, `nan`, `1e+9999999999999999999`, `1E999999999999`, 400-digit integer, negative 400-digit, 400 digits + `.5`, `0.` + 400 zeros + `1`, ...): exactly `DdyParseError` (type checked with `is`), right line, right field name; never `OverflowError` or `InvalidOperation` | PASS |
| R2-5 `7.5`, `7.0000001`, `1e-3`: "whole number", Month line | PASS |
| `7`, `7.0`, `0.7e1`, `70e-1`, `+7`, `7.0000000000000001` read as `int` 7 | PASS |
| Golden file with Month replaced by the extremes: error on the Month line | PASS |
| reader.py has no `Decimal` | PASS |
| R2-7 OWNER_GUIDE line 39 states rules (a), (b) and the two known limits (read) | PASS |

Commands: `uv run pytest -q tests/unit/ddy` -> 434 passed; `ruff check .` and `ruff format --check .` clean.
Full suite: `-n auto` crashes workers in my sandbox (INTERNALERROR KeyError WorkerController), as in round 1; CI is the full-suite check.
Uncovered criteria: none. Handoff was clear.
