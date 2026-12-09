# T19 round 1: owner guide

## What changed and why
The architect found three places where the report model did not fit the tasks that build on it, plus one wording problem. Fixed:
1. NaN and infinity are now rejected when a report is built (they used to be written as `null` and then fail to load).
2. `job.request` now holds the full JobRequest JSON (nested location, period, options). The Markdown lists one line per top-level key.
3. `mode` may be empty, and must be empty exactly for `ddy_upload` (uploaded EPW). Markdown then says "Mode: not applicable (uploaded EPW)".
4. Licence labels shown to users no longer mention internal documents (`DATA_LICENSING §x`).

The schema file and the Markdown/JSON samples were regenerated from the code. Also done: placeholder filling in one pass, and table cells escape `|` and newlines.

## Run it
```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/t_06dd7f22
uv sync --locked
uv run pytest tests/unit/report -q
```
Expect 33 passed.

## Manual checks
1. Open `tests/fixtures/report/example_report.md`. Expect a Request section with one line each for location, mode, options, period, product, and licence lines without "DATA_LICENSING".
2. Run `uv run python -c "from meteoman.report.model import DesignDayEntry; DesignDayEntry(name='x', kind='heating', values={'a': float('nan')})"`. Expect a ValidationError.
3. Change a field name in `model.py`, rerun the tests: `test_schema_snapshot` fails. Revert with `git checkout src/meteoman/report/model.py`.

## Files to read, in order
1. `src/meteoman/report/model.py`: finite floats, request type, mode rule.
2. `src/meteoman/report/markdown.py`: request lines, mode line, safe table cells.
3. `src/meteoman/report/attribution.py`: clean licence labels, docstring on quoted vs composed texts, single-pass fill.
4. `tests/unit/report/test_report.py`: the new tests at the end.
5. `schemas/report.schema.json`, `tests/fixtures/report/*`: regenerated.

## Limits
Reviewer nits 7-9 and site-name escaping were not done (non-blocking).
