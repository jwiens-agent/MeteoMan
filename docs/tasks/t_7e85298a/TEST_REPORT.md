# Test report: Cleanup 9 (card t_7e85298a), PR #50

Tester file: `tests/unit/test_validate_reference_cleanup9_tester.py` (18 test items). Developer head under test: ae418ec.

## Cases
| # | Case | Result |
|---|---|---|
| T1 | `ac7_centroid` on synthetic 20-clear-day history, raw +10.004, -10.004, +10.0051, -10.0051 | PASS (`pass` False; ±10.004 display as 10.0) |
| T2 | Exactly ±10.0: weights 8/16 at 11.5/12.5 h give a centroid of exactly 12 ± 1/6 h, so the mean is exactly ±10.0 | PASS (`pass` True) |
| T3 | ±9.99, ±9.9999, 0.0 | PASS (`pass` True) |
| T4 | 19 clear days | PASS (`pass` None, not evaluable) |
| T5 | `doc` stage re-render from the stored run (`results.json`, key unset) into a copy of VALIDATION.md | PASS: byte-identical to committed `docs/VALIDATION.md`; stored offsets -2.02, +1.58, +3.50 unchanged |
| T6 | Real `parse_csv` on a malformed ERA5 CSV, through the external helper `_build_history` | PASS: `Era5FormatError` propagates (fails, not skips) |
| T7 | `CredentialsMissing`, `DataDirMissing`, `CdsRequestError` through `_build_history` | PASS: each skips |
| T8 | `METEOMAN_EXTERNAL_DIR=/nonexistent`, key unset, run the external module | PASS: no failures, tests skip |
| T9 | PLAN text: same-year A2, Q-D 6 months, C1 waiver list, B2 ±10 min / 20 clear days / peak-hour diagnostic, reanalysis mode, placeholder key, §9.3, row 22 citing A2/B2, Q-D, C1 and 2026-12-11/12 | PASS (read and asserted) |
| T10 | CI timeout still 15 (`ci.yml`, row 21, no other "10 min" timeout text) | PASS |
| T11 | t_fbb231d3 OWNER_GUIDE wording (placeholder only with complete cache, CDS rejects it) and TEST_REPORT labels (49358565008 predecessor 104049c; 49359955396 for e98728f) | PASS |

Mutation check: with the pre-change `scripts/validate_reference.py` (0421cd2) the two T1 ±10.004 cases fail; everything else passes. The script was restored afterwards (`git status` clean apart from my new files).

## Commands
- `uv run pytest -q -n 0 tests/unit/test_validate_reference_cleanup9_tester.py` -> 18 passed
- `uv run pytest -q -n 0 -m external tests/external` (CDSAPI_KEY unset, drive present) -> 53 passed, 2 skipped. Both skips are about the key (`test_validation_outputs.py:213` "CDSAPI_KEY not set", `test_validation_tester.py:146` "no .env to read the key from"), not cache misses.
- `uv run ruff check .`, `ruff format --check .`, `scripts/check_licenses.py` -> clean
- Full suite `uv run pytest -q -n 2 --dist loadfile` -> **2944 passed, 11 skipped** (`-n auto` not used: the host is shared and memory is tight)

## Acceptance criteria coverage
Items 1 (T1-T5), 2 (T6-T8), 3 and 4 (T11), 5 (T9, T10). All covered; none uncovered. The item 3 wording was also read: plain and correct.

## Notes on the handoff
- The handoff says an exact ±10.0 cannot be built from float data. It can (T2), so the endpoint is now tested through `ac7_centroid` itself, not only `_centroid_ok`.
- The cache-miss signal is the exception type (`CdsRequestError`, `GhcnhError`), so a CDS or GHCNh request failure for another reason (for example a rejected key) also skips. This matches the handoff's stated rule and `src/meteoman/` is untouched; I treat it as acceptable.
- The `doc` stage re-renders in place, so a `--doc` copy must already exist.

## CI
Recorded in the card verdict (exact-head run for the pushed head).
