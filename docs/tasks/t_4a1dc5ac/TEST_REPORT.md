# T6 round 1 test report (tester)

Developer head tested: 8a55ee0. Tester file added: `tests/unit/epw/test_reader_round1_tester.py` (18 cases).

## Sandbox (fresh `uv sync --locked`)
Commands: `uv sync --locked`; `uv run ruff check .`; `uv run ruff format --check .`; `uv run python scripts/check_licenses.py`; `uv run pytest -q`.
- Lint, format, licences (46 packages): clean.
- Full suite on developer head 8a55ee0: 658 passed, 1 warning. With my file: 676 passed (final count is in the CI section).

| Case | Result |
|---|---|
| hour `1.5` rejected, line 10 / field Hour | pass |
| hour `1.0` accepted | pass |
| records per hour `1.5`, `1e999`, `-1e999`, `nan`, `inf` rejected, DATA PERIODS line / `records per hour` | pass (5) |
| number of data periods `1.5`, `1e999` rejected | pass (2) |
| ground layer count `1.5`, `1e999` rejected / `number of ground layers` | pass (2) |
| LOCATION latitude, longitude, time zone, elevation `1e999` rejected, line 1 with the field name | pass (4) |
| year `1e999` rejected, line and field Year (`check_rows=False`) | pass |
| 400-period DATA PERIODS header rejected in under 5 s, DATA PERIODS line, "more than one year" | pass |
| blank soil fields read as None, written as `GROUND TEMPERATURES,1,0.5,,,,`, `epw_equal` after re-read | pass |

No raw OverflowError or ValueError escaped in any probe.

Real file (sandbox only, not committed; downloaded to my home dir, outside the repo): San Francisco Intl AP 724940 TMYx 2009-2023 EPW from climate.onebuilding.org.
- `read_epw`: reads.
- `detect_typical`: is_typical True, codes ('name', 'month_years') (both reasons).
- `to_hourly`: 8760 values rows and 8760 flag rows.
- Ground layers: 3 layers, all soil properties None. `write_epw` gives `GROUND TEMPERATURES,3,0.5,,,,11.57,...` (blanks kept). `epw_equal` on the re-read file: True.

Item coverage: 1 (integral and finite) covered; 2 (bounded sequence) covered, and the existing missing/duplicate/out-of-order/extra-row/truncation tests still pass in the suite; 3 (blank soil None, explicit numbers round trip, build.py golden in test_writer.py) covered by the developer's tests plus mine. Uncovered criteria: none.

Handoff notes: the handoff was accurate. Layers are at `epw.header.ground_temperatures`. /tmp in my sandbox was full (512M tmpfs), so I worked from the home dir.

## Exact-head CI
See the section appended after the push.
