# T19 round 1: TEST_REPORT

Developer head cea1dcc. Tester adds `tests/unit/report/test_report_round1_tester.py` (7 cases) and this report.

## Sandbox (fresh `uv sync --locked`)
Commands: `uv run ruff check .`, `uv run ruff format --check .`, `uv run python scripts/check_licenses.py`, `uv run pytest -q`.
- On developer head: ruff clean, format clean, licences OK, 1016 passed.
- `uv run pytest tests/unit/report -q` with my tests: 40 passed.

## Cases (all pass)
1. Probe NaN in DesignDayEntry.values: ValidationError (flipped).
2. inf in ExcludedMonth.filled_share (via Report.model_validate): ValidationError.
3. Probe nested JobRequest-shaped request accepted, JSON round-trips equal, Markdown shows one line per key with compact sorted JSON (flipped).
4. Probe ddy_upload without mode accepted, prints `Mode: not applicable (uploaded EPW)`, round-trips (flipped).
5. Mode rules: ddy_upload+mode fails, tmy/amy without mode fails, invalid mode fails.
6. No `DATA_LICENSING` or `§` in SOURCES strings, fixture licence/attribution/citation values, Markdown or JSON output.
7. Golden JSON/Markdown and schema equal code output. Mutation check: adding a field `zz_probe` locally made test_schema_snapshot, test_example_json_golden and my case 7 fail; reverted (git checkout).

## test_report_tester.py edits by developer
None (`git diff 3938093 HEAD` on the file is empty). No assertion weakened.

## Acceptance coverage
Items 1-4 and regeneration all covered. Optional items (single-pass fill, cell escaping) covered by developer tests. Nothing uncovered.

## Handoff notes
Accurate. Nits 7-9 and site-name escaping skipped by the developer (non-blocking).

## Exact-head CI
