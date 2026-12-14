# Owner guide: Cleanup 9 (T33 follow-ups and PLAN updates)

## What changed and why
After T33 was accepted, the architect listed four small leftovers. You said "do run the cleanup" and "plan updates are approved". This card does them.

1. **AC7 check is now exact.** The validation script used to round the clock-offset average to two decimals before judging it against ±10 minutes, so an offset of 10.004 minutes slipped through as "10.0". It now judges the unrounded number and rounds only for display. The stored results (-2.02, +1.58, +3.50 minutes) are far inside the limit, so no verdict changes.
2. **The drive-only test no longer hides real errors.** It used to skip whenever a data source was "unavailable", which also hid a damaged cached ERA5 file. It now skips only for a missing key, a missing drive, or a cache miss that needed a download. A damaged cached file fails the test.
3. **Placeholder-key wording.** The guide now says a placeholder `CDSAPI_KEY` works only when the ERA5 cache on the drive is complete. If something is missing, `check` tries to download, and the Copernicus server rejects the placeholder.
4. **Test report link.** The older CI run is labelled as the predecessor and the run for the final T33 commit is added.
5. **PLAN.md** now records your decisions (A2/B2, Q-D, C1) in T33 and section 9.3, plus a change-log row 22. The 15-minute CI timeout edits are untouched.

## How to run and check
```
cd <checkout of chore/cleanup-9>
export TMPDIR=~/scratch/cleanup9 && mkdir -p $TMPDIR
uv run pytest -q tests/unit/test_validate_reference_cleanup9.py
```
Expected: `9 passed`.

```
uv run python scripts/validate_reference.py doc --out "/Volumes/Samsung USB/hermes/data/MeteoMan/validation/2026-12-11"
git status --short docs/VALIDATION.md
```
Expected: no output from `git status`, meaning VALIDATION.md is byte-identical (I checked: it is).

```
uv run pytest -q -m external tests/external/test_validation_round1_tester.py -k "malformed or only_missing"
```
Expected: `2 passed`.

## Files worth reading, in order
1. `scripts/validate_reference.py` (around line 676 to 690): the AC7 fix, three lines.
2. `tests/unit/test_validate_reference_cleanup9.py`: the ±10.004 / ±10.0 / ±9.99 tests.
3. `tests/external/test_validation_round1_tester.py` (lines 68 to 150): the narrower skip and the malformed-cache test.
4. `tests/unit/test_validate_reference_round3_tester.py`: older skip test updated to the new rule.
5. `docs/PLAN.md`: T33 Build, AC2 note, AC7, section 9.3, row 22.
6. `docs/tasks/t_fbb231d3/OWNER_GUIDE.md` and `TEST_REPORT.md`: the wording and link fixes.

## Known limits
- "Cache miss" is detected by the download failing (`CdsRequestError` for ERA5, `GhcnhError` for GHCNh). With a real key a missing year would simply download, which the test does not prevent. I did not change `src/meteoman/`.
- An exact ±10.0 offset cannot be built from floating-point data, so the on-the-limit case is tested just inside the limit and, for the exact number, through the helper `_centroid_ok`.
- I ran no new downloads and did not run the full external suite against live data.
