# T15 QC: test report

Developer head tested: 37c2c8c. Tester adds `tests/unit/preprocess/test_qc_tester.py` (16 cases) and this report.

## Sandbox results (fresh `uv sync --locked`, local)
Commands: `uv sync --locked`; `uv run ruff check .`; `uv run ruff format --check .`;
`uv run python scripts/check_licenses.py`; `uv run pytest -q`;
`uv run pytest tests/unit/preprocess/test_qc.py tests/unit/preprocess/test_qc_tester.py -q`.

Full suite with my tests: 1129 passed, 0 failed (developer's test_qc.py: 32 passed; mine: 16 passed). Lint, format, licences green.

| Case (test_qc_tester.py) | Result |
|---|---|
| QcConfig defaults equal every PLAN 3.3 value (ranges, 1.1×ETR+50, steps 10/10/1000, stuck 12, wind 0 excluded, band 0.5) | PASS |
| Step threshold: DB 10.0 passes / 10.5 fails; DP 10.5 fails; pressure 1000 passes / 1001 fails (5 cases) | PASS |
| Downward spike flags only the spike hour, NaN + MISSING, neighbours kept | PASS |
| Sustained +12 K jump not flagged | PASS |
| Stuck: 11 h pass, 12 h and 20 h fail and are counted fully (3 cases) | PASS |
| Wind speed stuck at 4 m/s (12 h) fails; 20 h of 0 m/s calm untouched | PASS |
| DP+0.3 corrected and counted; DP+2.0 fails; DP+0.5 corrected; DB untouched | PASS |
| GHI at lim+1 fails, DNI at ETR_DNI+1 fails (limits computed from solar interval_sun) | PASS |
| Input unchanged; frame with only some columns works | PASS |
| Counts use the LST month (Aug 1 LST at UTC+1) | PASS |

## Acceptance criteria coverage
- each check positive and negative: covered (developer's range/step/stuck/consistency tests plus mine).
- spike flags only the spike hour: covered. 20 h calm not stuck: covered. DP +0.3 K corrected/counted, +2 K fails: covered.
- GHI above limit fails, limit from solar/ ETR: covered.
- §3.3 defaults vs code: checked, all match.
- Uncovered: none.

## Notes on the handoff
- Followed as written; no errors. Step is implemented as a same-direction spike vs both neighbours; this matches "flag the spike, not the neighbours". A two-hour-wide spike is not flagged (a consequence of that reading; stated in OWNER_GUIDE). Judged acceptable.
- The PR body is the owner guide plus Verification; I updated its Verification section with the final counts.

## Exact-head CI results
