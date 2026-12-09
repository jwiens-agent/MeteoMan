# T7 DDY model and writer: TEST_REPORT (tester)

PR: https://github.com/jwiens-agent/MeteoMan/pull/11. Developer head under test: dd21db4.
I changed no application code. Added: `tests/unit/ddy/test_writer_tester.py` (41 cases), `docs/tasks/t_8815f7d5/tester/check_idd.py`.

## A. Sandbox results (fresh `uv sync --locked`, Linux aarch64, Python 3.12)

Commands:
```
uv sync --locked
curl -sL https://raw.githubusercontent.com/NREL/EnergyPlus/v26.2.0/idd/Energy%2B.idd.in -o ~/idd/idd.in   # 4,567,636 bytes, not committed
uv run python docs/tasks/t_8815f7d5/tester/check_idd.py ~/idd/idd.in
uv run pytest tests/unit/ddy -q                      # 85 passed
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py   # all OK
uv run pytest -q                                     # 608 passed, 1 warning
```
(The tag `v26.2.0` resolves to commit 4bd7a1f26fb749a83257855aba6760e26c8a3c8f, as the fixture header says.)

### IDD extract vs official 26.2 file (check_idd.py output)
```
fixture body lines 253 official lines 253 identical: True
design day IDD fields 28 writer fields 28
design day names+units match: True
site IDD fields 6 writer 5
site first 5 match: True
```
Verbatim identical to `Site:Location` and `SizingPeriod:DesignDay` in the official file. Every writer field name and unit matches the IDD, in order. Site:Location writes 5 of 6 fields (the sixth, Keep Site Location Information, is optional): fine.
Note: I compared against `Energy+.idd.in` (the source of the released `Energy+.idd`, as the handoff says). A built `Energy+.idd` was not downloaded; EnergyPlus not installed.

### Cases (all PASS)
| Case | Result |
|---|---|
| IDD extract has 28 / 6 fields; header names source URL and tag v26.2.0 | pass |
| Written field names and units equal the IDD, 4 day types (cooling/heating x DB/enthalpy) | pass |
| Site:Location comments match IDD prefix | pass |
| Object ends with a single `;` at the last field | pass |
| Names for all 12 months x cooling/heating; enthalpy name; integer percentile (`1%`, `99%`) | pass (26) |
| DB day: WetBulb in field 10, humidity ratio/enthalpy/schedule/wb range blank | pass |
| Enthalpy day: Enthalpy in field 13, others blank | pass |
| ASHRAEClearSky; clearness 1.0 cooling, 0.0 heating; taub/taud/beam/diffuse blank; rain/snow/DST No | pass |
| Cooling clearness override is written | pass |
| Day types SummerDesignDay/WinterDesignDay; day of month 21 | pass |
| Heating: non-zero range written, Max DB - range = percentile (T_p), DefaultMultipliers | pass |
| Golden file: independent parse of all four days, field by field (type, max DB, range, humidity type, wb, enthalpy, clearness, blanks) | pass |
| `write_ddy` bytes equal `ddy_text`, no `\r` | pass |

Golden day values checked against the handoff: cooling DB 33.3/10.2/WetBulb 23.8/1.0; cooling enthalpy 30.5/9.1/Enthalpy 78500.0/1.0; heating DB -12.2/8.4/WetBulb -13.5/0.0 (min -20.6); heating enthalpy -13.7/8.4/Enthalpy -9650.0/0.0. All match.

## B. Acceptance criteria coverage
| Criterion | Covered by |
|---|---|
| Golden file, 4 day kinds | developer `test_golden_file_matches_exactly`; tester golden field test |
| Names per 3.7 | developer `test_names`; tester names x 12 months |
| WetBulb/Enthalpy in right fields, others blank | both suites |
| ASHRAEClearSky, clearness 1.0 / 0 | both suites |
| Field count and order vs vendored IDD extract | developer test; tester test; plus check_idd.py against the official file |
| Heating range non-zero, Max DB = T_p + range | model/writer tests; tester heating test |

Uncovered criteria: none.

## C. Handoff notes
- The handoff was followable. Case 1 says the file is `Energy+.idd.in`; the task text says `Energy+.idd`. This is a wording difference only; the objects are identical and carry no substitutions.
- Environment: `/tmp` in my sandbox is full (512M tmpfs), so I downloaded the IDD to `~/idd`. Not a project issue.
- CI result: see section D.

## D. Exact-head CI results
Head e3ed812 (developer dd21db4 + tester tests + report): run 48204055265, job `ci` conclusion success, 608 passed, 1 warning. This report commit is docs only; its own CI run is recorded in the card verdict.

---

# Round 1 (head 4437be4 + tester tests)

## R1-A. Sandbox results (fresh `uv sync --locked`)
Tests: `tests/unit/ddy/test_ddy_tester_r1.py` (23 cases, all pass). Commands: `uv run ruff check .`, `uv run ruff format --check .`, `uv run python scripts/check_licenses.py`, `uv run pytest -q`: all clean, full suite 1260 passed.

| Case | Result |
|---|---|
| h=0, T=0 and h=130000, T=30 stay `Enthalpy` (`0.0`, `130000.0`), no comment | pass |
| h=-0.1 (T=-10), h=130000.1 (T=60), golden h=-9650 (T=-13.7): `HumidityRatio`, W equals independent eq. 30 within 1e-6 and in 0..0.03, enthalpy/wet-bulb/dewpoint blank, name unchanged, comment lines above with 130000 limit and original h | pass |
| W out of range (h=-0.1 T=0; h=-20000 T=0; h=200000 T=30) raise `ValueError` "humidity ratio", no clamping | pass |
| Golden: cold Jan day is `HumidityRatio` 0.001669 with 2 `!` lines above; July day stays `Enthalpy` 78500.0; regenerating `GOLDEN_FILE` equals the fixture | pass |
| Heating sky_clearness 0.9 rejected; 0.0 accepted; cooling 0.9 still written | pass |
| Site name `""`, `"   "`, `",;!"` rejected | pass |
| Elevation 8900, 8900.5, inf, nan, -300.1 rejected; 8899.99 and 8899.999 written `8899.99`; -300 and 201.8 unchanged | pass |

Original T7 acceptance criteria (golden four day kinds, names, field order vs IDD extract, blank fields, clearness, heating range) remain covered by the round-0 suites, which still pass. Uncovered criteria: none.

EnergyPlus 26.2 is not installed in my sandbox, so the golden DDY was not run through it (not a failure; T8).

## R1-B. Handoff notes
Handoff was followable. Note: the W formula is pressure independent, so the pressure in "W(Max DB, h, pressure)" has no effect; the implementation documents this.

## R1-C. Exact-head CI results
See the card verdict (recorded after push).
