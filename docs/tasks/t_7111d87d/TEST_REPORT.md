# T19 test report

## Sandbox results (fresh `uv sync --locked`, developer head 9975776 + tester tests)
| Case | Result |
|---|---|
| Schema snapshot (`test_schema_snapshot`) | PASS. With `Report.warnings` renamed locally, `test_schema_snapshot` failed (and the goldens, round trip and others); reverted, `git status` clean. |
| Markdown golden | PASS |
| Every code in `codes.py` has a message (developer + `test_every_catalogued_code_has_message`) | PASS |
| Every code emitted under `src/` has an entry (my AST scan of `*Warning(code, ...)` calls, `test_every_emitted_code_has_message`) | PASS. Emitted today: FILL_UNCORRECTED_REANALYSIS, MONTH_EXCLUDED (preprocess/fill.py). No emitters in design/, tmy/, epw/. |
| ERA5, POWER (both sentences), ODbL, OSM texts match DATA_LICENSING.md (`test_licensing_texts_verbatim`, reads the doc) | PASS |
| Attribution of each source in JSON and Markdown (`test_every_source_text_in_both_renderings`) | PASS |
| JSON round trip, idempotent re-render (`test_json_round_trip_and_idempotent`) | PASS |
| schema_version 2 / unknown field rejected | PASS |

Commands: `uv run ruff check . && uv run ruff format --check .` (clean); `uv run pytest tests/unit/report -q` (25 passed); `uv run pytest -q` (full suite, 0 failures).
Added: tests/unit/report/test_report_tester.py (7 cases).

## Acceptance criteria
Schema snapshot, Markdown golden, code messages, attribution in both renderings: all covered. None uncovered.

## Handoff notes
Handoff was clear. Four plan codes (REANALYSIS_SMOOTHS_EXTREMES, SOLAR_FALLBACK_ERA5, FEW_YEARS, TYPICAL_YEAR_INPUT) have no emitter yet; this is stated in codes.py.

## Exact-head CI
(see below, filled after the run)
