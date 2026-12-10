# T20 AMY product: test report

Tester card t_9ff8e83c, PR #33, developer head 4bf7aa6. Tests: `tests/unit/products/test_amy_tester.py` (11 cases, fakes only, no network).

## Sandbox results (Linux aarch64 docker, `uv sync --locked`)

| Case | Result |
|---|---|
| Leap Feb `2024-02-01`→`2024-02-29`: 1 file, 696 rows, leap Yes, period 2/1–2/29, no zip | pass |
| Non-leap Feb `2023-02-01`→`2023-02-28`: 672 rows, leap No, ends 2/28 | pass |
| Single partial month `2023-06-01`→`2023-06-30`: 720 rows, month 6 only, no NaN, no zip | pass |
| Year crossing `2023-12-30`→`2024-01-02` at tz −6, −10, +9.5: two 48-row files, 2023 ends 12/31 h24, 2024 starts 1/1 h1, leap No/Yes, periods start 12/30 and end 1/2, header time zone, zip has report files | pass (3) |
| Full year 2023: 8760 rows, no NaN in the 8 core fields | pass |
| Report: `job.request` equals request verbatim, `mode` = reanalysis, one output; JSON re-validates | pass |
| Bad periods (end before start, invalid date, >30 years) raise `RequestError` | pass (3) |

The developer's own 35 tests also pass (two-year 2023-03-15→2024-02-10 case, OBSERVED equality, attributions, GAPS_UNFILLED, local_fields).

Commands:
- `uv run pytest tests/unit/products -q`: 46 passed.
- Gate: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest`: ruff clean, licences OK, **2194 passed, 8 skipped, 7 deselected**, 0 warnings.
  Note: a first full run showed 105 `OSError: No space left on device` because the sandbox /tmp (512 MB) was full of other files. A rerun with `TMPDIR` and `--basetemp` under ~/scratch passed. Sandbox issue, not code.
- EnergyPlus: arm64 Linux 26.2.0 (the Ubuntu24.04-arm64 release; the sandbox is Linux aarch64, not macOS) in ~/scratch/t_9ff8e83c. Full-year fake-source AMY EPW (2023-01-01→2023-12-31) with `tests/fixtures/ddy/golden_four_days.ddy`:
  `ENERGYPLUS_DIR=... uv run python scripts/eplus_check.py <epw> <ddy>` gave sizing run OK (0 severe, 0 fatal, 0 warnings) and annual run OK (same). Exit 0.

## Acceptance coverage

All criteria are covered: partial years, leap flag, zip and report (developer test plus mine); 8760 rows with no NaN (mine and developer's); OBSERVED equality (developer's); attributions incl. ERA5 and POWER text (developer's); `read_epw` validation (every test reads the files back); report fill counts, GAPS_UNFILLED, `job.request` and `mode` (developer's plus mine); `local_fields` delegating (developer's). Uncovered: none.

## Handoff notes

The handoff was clear and followable. No wrong statements found.

## Exact-head CI

Separate from the sandbox results above. See the verdict on the card (the final head's sha cannot be written inside the commit it describes).
