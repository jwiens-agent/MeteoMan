# T6 TEST_REPORT (tester)

Verdict: **FAIL (changes requested)**. Two real third-party TMYx quirks are rejected.

## Sandbox results (own sandbox, `uv sync --locked`, developer head 8038140)
Note: sandbox /tmp was full, so I ran with TMPDIR on disk; before that, 24 tmp_path tests failed with ENOSPC (environment only).
- `ruff check`, `ruff format --check`, `scripts/check_licenses.py`: clean.
- `pytest -q`: 630 passed, 1 warning (developer head).
- Handoff case 1 (round trip on goldens): pass (pytest). Case 2 (TMYx fixture typical, codes name + month_years; real_year_small not typical): pass.
- Case 3, 8 malformed fixtures: output matches the handoff exactly; I checked that the named line holds the defect for 01, 02, 03, 05, 06, 07, 08 (sed on the line); 04 reports end of file at line 28.
- Case 4 tolerance (CRLF, BOM, trailing commas, extra header comments): pass (test_reader.py).
- Case 5 no evaluation: grep shows only docstring words; an ast test exists. Pass.
- Case 6 to_hourly: pass (test_convert.py).
- Manual real-file check: downloaded the public San Francisco TMYx EPW from climate.onebuilding.org (sandbox only, not committed).
  `read_epw_file` FAILS:
  1. `line 4, field ground layer 1: '' is not a number`. Real files write `GROUND TEMPERATURES,3,.5,,,,10.80,...` with blank conductivity, density and specific heat.
  2. After working around 1 locally: `line 142, field 20 (Zenith Luminance): value 10175 is outside the valid range 0 to 9999`. Real files hold values up to at least 12884 in many rows (15+ in the first pass).
  The CRLF, trailing comma on DESIGN CONDITIONS and the COMMENTS quoting parsed fine.
- New tests `tests/unit/epw/test_reader_tester.py` (2 cases, derived in memory from the hand-built fixture): both FAIL on this head with the errors above.

## Acceptance criteria
- Round trip on T5 goldens: covered, pass.
- TMYx-layout fixture typical, both reasons: covered, pass.
- 8 malformed fixtures, line named: covered, pass.
- Never executes input: covered, pass.
- Accepts real third-party EPWs (CRLF, BOM, trailing commas, extra comments): synthetic variants pass, but a real TMYx file is rejected. Not met.
- Uncovered: none beyond the above.

## Unclear or wrong in the handoff
Nothing wrong. It says the ranges are in `validate.RANGES`: the real-data failures come from that table (field 20) and from `_ground` in reader.py.
Blank ground-layer values: `GroundTemperatureLayer` fields are floats, so blank may need a T5 model change (architect decision) or a documented default.

## CI results on the exact head
See the end of this file (filled in after the push).
