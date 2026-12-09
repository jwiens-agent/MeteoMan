# T6 round 1: test handoff

Setup (fresh):
```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan
git fetch origin && git checkout feat/t6-epw-reader && git pull
uv sync --locked
```
Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q` (expect no lint errors; all tests pass, 658 locally at hand-off; use the CI run's count in the PR body as final).

New tests: `tests/unit/epw/test_reader_round1.py` (run alone: `uv run pytest -q tests/unit/epw/test_reader_round1.py`).

## 1. Whole and finite numbers (architect item 1)
Derive inputs from `tests/fixtures/epw/real_year_small.epw` (edit one value; line numbers 1-based). Each must raise `EpwValidationError` with `.line` and `.field` as shown, never OverflowError/ValueError:
| Edit | Expected line / field |
|---|---|
| data row (line 10): hour `1.5` | 10 / `4 (Hour)` |
| data row: month or day `1.5`, minute `0.5` | field `2 (Month)`, `3 (Day)`, `5 (Minute)` |
| data row 9: year `1e999` | 9 / `1 (Year)` (read with `check_rows=False`) |
| data row: dry bulb `1e999` | field `7 (Dry Bulb Temperature)` |
| DATA PERIODS records per hour `1.5` or `1e999` | DATA PERIODS line / `records per hour` |
| DATA PERIODS count `1.5` or `1e999` | `number of data periods` |
| GROUND TEMPERATURES count `1.5` or `1e999` | `number of ground layers` |
| LOCATION latitude/longitude/time zone/elevation `1e999` | line 1 / `latitude`, `longitude`, `time zone`, `elevation` |
| ground value `1e999` | `ground layer 1` |
Accepted: hour `1.0`, counts `1.0` (file reads).

## 2. Bounded sequence check (item 2)
- DATA PERIODS with 400 periods of `Data,Sunday,1/1,12/31`: rejected at once, line = DATA PERIODS line, field `data periods`, message contains "more than one year".
- Two full-year periods: same rejection.
- Existing missing, duplicate, out-of-order, extra-row and truncation tests still pass (`tests/unit/epw/test_reader.py`).

## 3. Blank soil = None (item 3)
- Replace `0.5,1.4,1800.0,1200.0` by `.5,,,` in the GROUND TEMPERATURES line: layer fields are `None`; `write_epw` output line starts `GROUND TEMPERATURES,1,0.5,,,,`; reading that back is `epw_equal`.
- Unmodified fixture: 1.4, 1800.0, 1200.0 round-trip as numbers.
- `build.py` still writes numbers (`tests/unit/epw/test_writer.py` golden passes).

Edge: the real SF TMYx check is the tester's sandbox step (not committed).
