# T19 test handoff

## Setup
```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/t_7111d87d   # or your own checkout of feat/t19-report
uv sync --locked
```
Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`. Expect everything to pass (take the count from the final head's CI run, not from this file).
Report tests only: `uv run pytest tests/unit/report -q`.

## Test cases
| # | What | How | Expected | Criterion |
|---|---|---|---|---|
| 1 | Schema snapshot | `test_schema_snapshot` compares `Report.model_json_schema()` (json, indent 2, sorted keys) with `schemas/report.schema.json`. | Passes. Rename a field in `model.py` locally: it fails. Revert. | schema snapshot |
| 2 | Markdown golden | `test_markdown_golden`: `tests/fixtures/report/example_report.json` rendered equals `example_report.md`. | Passes. Edit a word in the `.md`: fails. Revert. | Markdown golden |
| 3 | Codes have messages | `test_every_code_has_message`; `test_codes_emitted_in_src_are_known` | Every code in `codes.py` has non-empty text; every `...Warning("CODE", ...)` under `src/` is in `CODES` with that module in `emitted_by`. Today: `FILL_UNCORRECTED_REANALYSIS`, `MONTH_EXCLUDED` (both `meteoman.preprocess.fill`). | codes |
| 4 | Attribution in both renderings | `test_attribution_in_both_renderings[ghcnh/era5/power/timezonefinder/osm]` | Each source's attribution (and citation if any) is in the JSON `sources[].attribution` and in the Markdown. | attribution |
| 5 | Licensing wording | `test_licensing_texts_verbatim`; compare by eye with `docs/DATA_LICENSING.md` §2, §3, §4.1, §5 | ERA5 notice, DOI 10.24381/1cf1ad76, both POWER sentences, ODbL, "© OpenStreetMap contributors" match word for word (placeholders filled). | attribution |
| 6 | JSON round trip | `test_json_round_trip` | `Report.model_validate_json(render_json(r)) == r`. | model |
| 7 | Strictness | `test_schema_version_is_fixed`, `test_unknown_field_rejected` | `schema_version: 2` and unknown fields are rejected. | model |

## Edge cases
- Minimal report (no TMY, design days, fill, QC, warnings, outputs, sources): `test_minimal_report_renders` shows "None." under Warnings and omits the TMY and design-day sections.
- Placeholders stay visible when data is missing: `test_source_info_placeholders_stay_visible`, `test_single_year_attribution`.
- Unknown warning code renders with the generic message "Unrecognised warning code ...".
- Regenerating goldens (only after reviewing the diff): `UPDATE_GOLDEN=1 uv run pytest tests/unit/report -q`.
- Scope: the diff should touch only `src/meteoman/report/`, `schemas/`, `tests/unit/report/`, `tests/fixtures/report/`, `docs/tasks/t_7111d87d/`.
