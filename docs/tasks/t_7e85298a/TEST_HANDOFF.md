# Test handoff: Cleanup 9 (card t_7e85298a), branch chore/cleanup-9

Setup (from the checkout of branch `chore/cleanup-9`):

```
mkdir -p ~/scratch/t_7e85298a_test && export TMPDIR=~/scratch/t_7e85298a_test
unset CDSAPI_KEY
uv sync
```

Full suite: `uv run pytest -n auto --dist loadfile` (external tests are deselected by default). Expected: all pass, 0 failures. Also `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py`.

## Item 1: AC7 gate on the unrounded mean
Code: `scripts/validate_reference.py`, `ac7_centroid` (the `pass` field now uses the unrounded mean; `centroid_offset_min` is still rounded to 2 decimals for display).

| Case | Input (20 clear days) | Expected |
|---|---|---|
| T1.1 | raw offset +10.004 and -10.004 | `pass` is False, displayed value is exactly 10.0 / -10.0 |
| T1.2 | ±9.99 and 0.0 | `pass` is True |
| T1.3 | ±10.0 (built a hair inside the limit, `x * (1 - 1e-9)`, because float noise of ~1e-14 makes an exact 10.0 impossible to construct) | `pass` True, displayed ±10.0. The exact endpoint itself is tested through `_centroid_ok(±10.0)` (existing tests). |
| T1.4 | 19 clear days; 0 clear days | `pass` None (not evaluable); no offset for 0 days |

Run: `uv run pytest -q tests/unit/test_validate_reference_cleanup9.py` -> 9 passed. Mutation check: with the old script (`git stash` the script only) the two T1.1 cases fail. Make your own synthetic cases too (see the `_history` helper in that file).

Stored results must not change: `uv run python scripts/validate_reference.py doc --out "/Volumes/Samsung USB/hermes/data/MeteoMan/validation/2026-12-11"` renders from the stored `results.json` (offsets -2.02, +1.58, +3.50). Expected: `git status` shows `docs/VALIDATION.md` unmodified, i.e. byte-identical to the committed file. (I ran it: identical.)

## Item 2: narrower skip in `tests/external/test_validation_round1_tester.py`
Skip only for `CredentialsMissing`, `DataDirMissing`, `CdsRequestError` (ERA5 cache miss: the adapter went on to a CDS download that failed) and `GhcnhError` (GHCNh cache miss, download failed). `Era5FormatError`, `GhcnhFormatError` and a bare `SourceUnavailable` now fail. No change to `src/meteoman/`.
- `uv run pytest -q -m external tests/external/test_validation_round1_tester.py -k "malformed or only_missing"` -> 2 passed. `test_malformed_cached_era5_csv_fails_not_skips` feeds a malformed CSV to the real `parse_csv`; `Era5FormatError` must propagate out of `_build_history`.
- `tests/unit/test_validate_reference_round3_tester.py::test_external_skip_helper_fails_on_invalid_cache_key` was updated to the new rule.
- Missing drive/key still skip: run `METEOMAN_EXTERNAL_DIR=/nonexistent uv run pytest -q -m external tests/external/test_validation_round1_tester.py` with `CDSAPI_KEY` unset; the stored-run tests skip (the module's helper tests still run).
- Full external run with the drive plugged in and `CDSAPI_KEY` unset: `uv run pytest -q -m external tests/external`. Expected: no failures. (A skip from a cache miss is acceptable; report which.)

## Items 3-5 (read)
- `docs/tasks/t_fbb231d3/OWNER_GUIDE.md` `check` comment: placeholder only with a complete ERA5 cache; on a miss CDS rejects it.
- `docs/tasks/t_fbb231d3/TEST_REPORT.md` last line: 49358565008 labelled predecessor (104049c); 49359955396 for e98728f added.
- `docs/PLAN.md`: T33 Build (reanalysis mode, placeholder key), AC2 note (A2, Q-D, C1), AC7 (B2, centroid ±10 min, ≥ 20 clear days, peak-hour diagnostic), §9.3, and changelog row 22. Check `timeout-minutes: 15` and "≤ 15 min" and row 21 still read 15 (`grep -n "15 min\|timeout-minutes" docs/PLAN.md .github/workflows/ci.yml`).

## Finish
Push with `git push origin HEAD:chore/cleanup-9`. Before PASS: PR head SHA equals your final HEAD and `ci` is green on that SHA.

## Developer run note
Ruff, format and licences are clean. In my sandbox `uv run pytest -n auto --dist loadfile` was killed (SIGKILL, out of memory: other cards were using ~5.5 GB, workers "not properly terminated" in unrelated api/epw tests), so I ran every test file in its own pytest process: no failures in any file (external and live tests are deselected by default). CI is the authoritative full run.
