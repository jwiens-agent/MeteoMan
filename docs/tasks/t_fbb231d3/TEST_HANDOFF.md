# T33 tester handoff: reference-station validation

Branch `feat/t33-validation` (from main 25dd5bd). Files: `scripts/validate_reference.py`,
`docs/VALIDATION.md`, `tests/external/test_validation_outputs.py`. Nothing in `src/` changed.

## Setup (exactly as typed)

```
cd <worktree>            # branch feat/t33-validation
export TMPDIR=~/scratch/<your-card-id> && mkdir -p $TMPDIR
uv sync --locked
export METEOMAN_EXTERNAL_DIR="/Volumes/Samsung USB/hermes/data/MeteoMan"
ls "$METEOMAN_EXTERNAL_DIR/validation/2026-12-11" "$METEOMAN_EXTERNAL_DIR/comparison"
```

The stored run is `validation/2026-12-11/` (folders `chicago/ frankfurt/ singapore/` with `amy/ tmy/
ddy/`, plus `results.json`, `run_*.log`). The TMYx `.epw` files are in `comparison/`. Do not
re-download ERA5 (re-running `run` is resumable and would skip finished products anyway).

## Cases

1. **Stored-run test** (AC1, AC2, AC7, AC5 file). `uv run pytest -m external tests/external -q`
   Expected: `16 passed`. It re-reads the stored EPWs, recomputes AC2 from the stored TMY and the
   TMYx file, recomputes AC7, checks the AC5 CSV has 12 months, and checks no CDS key is in the stored files.
2. **Skips without the drive.** `METEOMAN_EXTERNAL_DIR=/nonexistent uv run pytest -m external tests/external -q`
   Expected: `16 skipped`.
3. **Default run ignores it.** `uv run pytest tests/external -q` -> `16 deselected`.
4. **Recompute the numbers in docs/VALIDATION.md.** In `uv run python`, load
   `meteoman.epw.reader.read_epw_file` for `chicago/tmy/MeteoMan_TMY_*.epw` and
   `comparison/USA_IL_Chicago.OHare.Intl.AP.725300_TMYx.2011-2025.epw` (use `check_rows=False` for
   TMYx). Monthly mean of `dry_bulb_c` (groupby `month`) minus the same for TMYx must give the
   "DB mean delta" row of the Chicago table (March -3.66). Same for GHI (sum `ghi_wh_m2` / 1000 per
   month) and for Frankfurt or Singapore `dew_point_c`.
5. **AC7 on Chicago.** `uv run python scripts/validate_reference.py check --stations chicago --out "$METEOMAN_EXTERNAL_DIR/validation/2026-12-11"`
   (offline: only cache hits) rewrites `results.json`; Chicago AC7 must read 39 of 45 days = 86.7 % (**FAIL**, criterion >= 90 %).
   Back up `results.json` first if you do not want it replaced; the content is deterministic.
6. **AC1 equality spot-check.** Open `chicago/ac1_observed_hours.csv.gz` (columns variable,
   utc_interval_end, month, day, hour, regularised, epw), sample 20 random rows of `dry_bulb_c`;
   `regularised` and `epw` must be equal within 0.05.
7. **AC5 CSV exists.** `cat "$METEOMAN_EXTERNAL_DIR/validation/2026-12-11/chicago/chicago_monthly_cooling_db_0.4pct.csv"`: header + 12 rows (months 1-12).
8. **Hygiene.** `git grep -i "cdsapi\|\.onebuilding" -- . ':!docs/VALIDATION.md'` shows no key; the key
   value must not occur anywhere in `git log -p` or in `docs/`; `git ls-files | grep -i tmyx` must be empty;
   no `.epw` of TMYx data is tracked. VALIDATION.md contains only numbers, file names and URLs.
9. **EnergyPlus.** With `ENERGYPLUS_DIR` set to an EnergyPlus 26.2.0 install,
   `uv run python scripts/eplus_check.py <epw> <ddy>` for e.g. `chicago/amy/*.epw` and `chicago/ddy/*.ddy`: 0 severe, 0 fatal. (Developer ran all 6 EPW and 3 DDY pairs: all pass.)

## Expected outcomes recorded in VALIDATION.md (not defects of the test)

| Station | AC1 | AC2 DB | AC2 dew point | AC2 GHI | AC7 |
|---|---|---|---|---|---|
| Chicago (station) | PASS | **FAIL** (March -3.66 K; mean 0.84 K) | PASS | PASS | **FAIL** 86.7 % |
| Frankfurt (reanalysis) | PASS | **FAIL** (mean 1.12 K) | **FAIL** (mean 1.29 K) | **FAIL** (December -15.4 %) | PASS 94.9 % |
| Singapore (reanalysis) | PASS | PASS | PASS | PASS | not evaluable, 0 clear days |

The failures are findings raised to the owner, not bugs to fix here; tolerances must not change.

## Failure paths

- Missing `comparison/` file: the AC2 test skips with the file name. Missing `results.json`: all skip.
- `scripts/validate_reference.py run` with no `CDSAPI_KEY`: prints `BLOCKED (capability)`, exit 3. Drive missing: `BLOCKED (needs_input)`, exit 3.

## Full suite

`uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -n auto --dist loadfile -q`
Expected: `2843 passed, 11 skipped` (the 16 external tests are deselected by default). CI must not use the network or the drive.

## Round 1 (supersedes the cases and expected outcomes above where they differ)

The owner decided "A2 B2" (2026-12-11): AC2 is judged by the same-year comparison, AC7 by the
clear-day centroid; the old typical-year table and the peak-hour rule stay as reported diagnostics.
Tolerances are unchanged. Cases 1-3 now give: stored-run test `34 passed, 1 skipped` (35 tests; the
skip is the key-leak test when there is no `.env`); with `METEOMAN_EXTERNAL_DIR=/nonexistent`:
`2 passed, 33 skipped`; default run: `35 deselected` for `tests/external`. Cases 4 and 5 below replace
the old 4 and 5. The stored `results.json` and `docs/VALIDATION.md` were regenerated offline by `check` and `doc`.

Setup: as above (`export METEOMAN_EXTERNAL_DIR=...`; `uv sync --locked`).

R1. **`.env` is ignored.** `touch .env; git check-ignore -v .env; rm .env`. Expected: a line naming `.gitignore` and `.env`. (Item 1.)
R2. **Same-year AC2, independent recompute (use your own code, not the script's CSVs).** For Chicago and Frankfurt, at least 3 months each:
    read `comparison/<TMYx>.epw`; the source year of a month is the most frequent value of the `year` column in the rows of that month;
    build the 2008-2022 hourly history with `meteoman` (or read `validation/2026-12-11/<station>/amy` only for the structure;
    the history comes from `build_history` as in `history_frame()`); monthly mean DB, dew point and GHI sum / 1000 of that source year
    minus the TMYx month. Expected (VALIDATION.md, delta = MeteoMan - TMYx): Chicago Apr DB +0.09, DP -0.36, GHI -5.2 %; Feb 2011 GHI -26.3 % (**outside 15 %**);
    May DB +0.38; Frankfurt Jan DB -0.14, Mar DB -0.62, Jul DB -1.00 (source years 2016, 2020, 2014). Chicago Mar (2024) and Aug (2023) are "not comparable". (AC2.)
R3. **Chicago result.** AC2 DB PASS, DP PASS, GHI **FAIL** (only Feb); 10 of 12 months compared. Frankfurt: all three PASS, 9 of 12. Singapore: all PASS, 9 of 12. 8 of 36 station-months not comparable. (AC2.)
R4. **AC7 centroid, independent recompute.** For each station on the history's clear days (daily GHI >= 0.65 x daily `etr_horiz_wh_m2`, 24 rows per day): centroid of hourly GHI with hour h placed at h - 0.5, minus the same for `etr_horiz_wh_m2`, in minutes, averaged. Expected: Chicago -2.0 (1332 clear days), Frankfurt +1.6 (438), Singapore +3.5 (27); all PASS (limit +-10 min, at least 20 clear days). (AC7.)
R5. **AC1 on all observed variables.** In `results.json`, `stations.chicago.ac1.equality.variables` has 11 variables (dry bulb, dew point, station pressure, wind speed, wind direction, total and opaque sky, visibility, ceiling, precipitation, snow depth), each with 0 mismatches. Spot-check 20 random observed Chicago hours per variable in `chicago/ac1_observed_hours.csv.gz` (`regularised` and `epw` equal within the stated tolerance; wind direction on the circle, ceiling 77777 for 22000 m or more). Say plainly in the report that `regularised` is the pipeline's own `regularise()` run a second time: it checks that QC, fill and the EPW writer keep the values, not the regulariser. The exclusion list is in VALIDATION.md Method. (AC1.)
R6. **`check` keeps stored EnergyPlus results.** Back up `results.json`; run `uv run python scripts/validate_reference.py check --stations chicago --out "$METEOMAN_EXTERNAL_DIR/validation/2026-12-11"` WITHOUT `ENERGYPLUS_DIR`; `stations.chicago.eplus` still reads `pass` and the log says "EnergyPlus results kept". (Item 4.)
R7. **Commit recorded.** New `run` stages write `meteoman_commit` and `git_dirty` into `DONE.json` (read the code in `_run_product`/the DONE marker, covered by no drive test). The stored run predates it; VALIDATION.md says "The commit that made the products was not recorded". `results.json` has `check_commit`. (Item 4.)
R8. **Attribution (PLAN 9.2).** VALIDATION.md shows per station "Attribution in the EPW COMMENTS": Chicago ERA5, GHCNh, POWER present; Frankfurt and Singapore ERA5, POWER present. (Item 4.)
R9. **Docs.** VALIDATION.md has no "independent regularisation" wording; the Findings are rewritten (8 items; the typical-year Chicago March -3.66 K and the peak-hour 84.7 % are described as diagnostics).

Edge cases: a TMYx month whose source year is outside the history is `n/c`, never pass or fail; with fewer than 20 clear days AC7 is "NOT EVALUABLE"; `python scripts/validate_reference.py doc` twice gives an identical file.

Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -n auto --dist loadfile -q`. Expected: `2852 passed, 11 skipped` (the 35 external tests are deselected). New unit tests: `tests/unit/test_validate_reference_criteria.py` (9 tests).

## Round 2 (owner decisions C1 and Q-D of 2026-12-12; supersedes Round 1 where it differs)

Setup: as above. **Unset the key first:** `unset CDSAPI_KEY` (and keep no `.env` with a key), then
`export METEOMAN_EXTERNAL_DIR="/Volumes/Samsung USB/hermes/data/MeteoMan"`.

Counts (measured by the developer):
- `uv run pytest -m external tests/external -q`, drive present, key UNSET: `51 passed, 2 skipped`
  (skips: key-leak test needing a key, and the one needing a `.env`). Key exported: `52 passed, 1 skipped`.
- `METEOMAN_EXTERNAL_DIR=/nonexistent`: `3 passed, 50 skipped`. No `-m external`: `53 deselected`.
- `uv run pytest -q tests/unit/test_validate_reference_criteria.py`: `32 passed`.
- Zero CredentialsMissing failures with the key unset (the round-1 tester module sets a placeholder key
  for itself, restored afterwards; it is never sent anywhere on a cache hit).

Cases:
- T1. **Waiver.** `docs/VALIDATION.md`: Chicago summary GHI cell reads `PASS with 1 waived month`; the
  Feb GHI cell is `**-26.3** (waived)`; the paragraph "Waived month: February 2011 GHI -26.3 % ...
  **FAIL (waived by owner)**" is present. In `results.json`, `stations.chicago.ac2.months[1].ghi_ok` is
  false, `ghi_waived` true, `failed_months.ghi == [2]`, `verdict == "PASS with 1 waived month"`. Frankfurt
  and Singapore: `verdict == "PASS"`, `waived == []`. Tolerances in `TOL` unchanged.
- T2. **Waiver is narrow.** Edit a copy of the data (or call `ac2_same_year` yourself): the same -26 %
  month at another station, with source year 2012, or for DB, is not waived and the station FAILs.
- T3. **Minimum coverage.** A station with 5 comparable months: `evaluable False`, `pass None`,
  `verdict "not evaluable"`, rendered `**NOT EVALUABLE**`; 6 comparable months are evaluated.
- T4. **Feb 29.** A history February of 29 days with a 40 C leap day: February delta is computed over 28
  days only.
- T5. **Boundaries.** DB month 1.5 K, DP 2.0 K, DB mean 0.8, DP mean 1.0, annual GHI 8 %, GHI month 15 %
  (>= 20 kWh/m2) and 3 kWh/m2 (< 20), centroid 10 min, 20 clear days. Nudge a limit in `TOL` or the AC7
  constants locally (do not commit): the matching test must fail.
- T6. **`check` without a key** (`env -u CDSAPI_KEY uv run python scripts/validate_reference.py check
  --out <run>`): prints `BLOCKED (capability)` with a CDSAPI_KEY message, exit 3, no traceback. Choice:
  `check` still needs the key, because the ERA5 adapter in `src/` reads it even on cache hits; changing
  that needs a `src/` edit, out of scope.
- T7. **Stored run.** `check` and `doc` re-run offline give a `VALIDATION.md` equal to the committed
  one; `results.json` has no top-level `meteoman_commit`; the test uses `sys.executable`.

Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -n auto --dist loadfile -q`. Expected: `2875 passed, 11 skipped` (measured here with `-n 4`; the 53 external tests are deselected).
CI time: the new unit tests take well under 1 s; no CI time added (external tests are deselected).

## Round 3 (fix round: raw versus waiver-adjusted result, centroid gate, narrow skip)

Setup, exactly as typed (from the worktree root; the drive must be plugged in for the stored-run checks):

```
uv sync --locked
export METEOMAN_EXTERNAL_DIR="/Volumes/Samsung USB/hermes/data/MeteoMan"
unset CDSAPI_KEY
```

- R3-1. **Raw versus adjusted (items 1, 2).** `uv run pytest -q tests/unit/test_validate_reference_criteria.py -k "raw_and_waiver or without_the_waiver or unwaived or render_never"`:
  all pass. They check: Chicago-style data gives `ghi.pass_months is False`, `failed_months.ghi == [2]`,
  `ghi.pass_months_after_waivers is True`, `ghi.pass True`, verdict `PASS with 1 waived month`; the same month
  without the waiver entry (other station, or `AC2_WAIVERS` emptied) gives verdict `FAIL`; the rendered GHI
  sentence has no `months PASS` when a month was waived.
- R3-2. **Stored run.** In `$METEOMAN_EXTERNAL_DIR/validation/2026-12-11/results.json` each station's
  `ac2_same_year.ghi` (key `ac2` under `stations.<name>`) has both fields. Chicago: `pass_months` false,
  `pass_months_after_waivers` true, `pass` true. Frankfurt and Singapore: both true.
  `grep -n "months PASS" docs/VALIDATION.md` must not list the Chicago GHI sentence (Chicago reads
  `GHI: months **FAIL** (1 month outside tolerance: Feb, waived by owner, see below)`); `grep -c "PASS with 1 waived month" docs/VALIDATION.md` is at least 1.
- R3-3. **Wording (item 3).** `grep -rn "within 5 %" scripts docs` finds nothing; the waiver reason and
  VALIDATION.md say `about 5 % (-5.2 % to +4.3 % on Feb 4, 10, 18 and 19)` (with the real minus sign in the
  script reason). Test: `-k about_5_percent`.
- R3-4. **Centroid gate (item 4).** `-k centroid_ok`: `_centroid_ok` is True at 10.0, -10.0, 0.0 and False at
  10.01, -10.01. The older synthetic-day centroid tests still pass.
- R3-5. **Narrow skip (item 5).** `uv run pytest -q -m external tests/external/test_validation_round1_tester.py -k only_missing`:
  passes. An `InvalidCacheKey`, `CacheError` or plain `MeteoManError` from `build_history` is re-raised (test
  fails); `CredentialsMissing`, `DataDirMissing` and `SourceUnavailable` skip.
- R3-6. **External tests with the key unset** (`unset CDSAPI_KEY`): `uv run pytest -m external tests/external -q -rs`.
  Expect no failures; skips only for missing prerequisites. Note: the round1 tester file builds the
  2008-2022 history and needs several GB of memory; in the developer's sandbox the process was killed
  (exit 137, out of memory) in those tests, so run them on a machine with enough RAM.
- R3-7. **Docs (item 6).** Read OWNER_GUIDE.md "Run it on the Mac": each command says whether it needs
  `CDSAPI_KEY`; no pinned suite counts remain. TEST_REPORT.md Round 3 must hold the exact-head `ci` run link.
- R3-8. **Stored run regenerated, not hand-edited.** `check` (key placeholder, cache only) then `doc` rewrite
  `results.json` and `VALIDATION.md`; the second `doc` run leaves `git diff` empty.

Full suite and checks: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -n auto --dist loadfile -q`.
Expect all tests to pass (no pinned count); in the sandbox `-n auto` can crash with the known xdist INTERNALERROR,
`-n 3` ran clean (developer: 2901 passed, 11 skipped).
