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
