# T21 round 1: Test handoff

Branch `feat/t21-tmy3-selection`, PR #13. Architect findings: PR #13 comment 7538410371.

## Setup
```
git fetch origin && git checkout feat/t21-tmy3-selection && git pull --ff-only
uv sync --locked
```

## Full suite
```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
```
Expected: all pass, 725 tests (local count before the final CI run; take counts from the CI run).

## Cases

### 1. Hour 24 belongs to the earlier day (`tmy/fs.py daily_indices`)
`uv run pytest -q tests/unit/tmy/test_tmy3.py -k "daily_indices"` passes (4 tests: 1 plain + tz 0, +4.5, -6).
Probe: build a frame with UTC interval-end index 2023-06-01 01:00 to 2023-06-03 00:00 (48 hours, tz 0), columns DRY_BULB, DEW_POINT, WIND_SPEED, GHI, DNI; `daily_indices(df, 0)` returns two rows, 2023-06-01 and 2023-06-02. A spike placed at the 2023-06-02 00:00 instant counts toward 2023-06-01. Same at tz +4.5 (index shifted by -4.5 h) and -6. Covers item 1.

### 2. `dni_low` criterion
- `tmy3.CRITERIA == ("db_hot", "db_cold", "ghi_low", "dni_low")`.
- `test_dni_low_persistence_alone_changes_chosen_year`: random.Random(8) history, 8 years: with all 4 criteria chosen year 2005; with `CRITERIA` limited to the first three it is 2000; 2000's only exclusions are `*:dni_low`.
- Quantile: pooled long-term DNI, `np.quantile(..., 0.33)` (linear), strict `<`, same as `ghi_low`.
- Fixture: `python3 tests/fixtures/tmy/gen_handcheck.py` (plain Python, independent of the code) was rerun; `handcheck_ranking.csv` changed (only two rows: 2003 gains `longest_run:dni_low`, 2002 gains `most_runs:dni_low`; no other exclusion changed). Chosen year 2004 unchanged. Rerunning the script must leave `git status` clean. Covers item 2.

### 3. Unique-maximum most-runs rule
`uv run pytest -q tests/unit/tmy/test_tmy3.py -k persistence` passes. Probe: runs `(3, 3, 1)` with longest runs `(1, 1, 5)` on one criterion: `persistence_exclusions` gives no `most_runs` for any candidate, and `longest_run` only for the third. A unique maximum (7, 3, 3, 1) excludes only the first candidate. All-zero runs exclude nobody for longest/most (zero_runs only). Longest-run, zero-runs and the first-ranked fallback are unchanged. Covers item 3.

### 4. Docs
`grep -rn "offline" src/meteoman/tmy docs/tasks/t_95b450ab/OWNER_GUIDE.md` shows no "not available offline" text. Docstrings in `tmy/fs.py` and `tmy/tmy3.py` and the OWNER_GUIDE cite eq. 1 p. 11, Table 2-1 p. 13, §2.2 and §2.3 p. 14, and describe `dni_low` and the unique-maximum rule. Covers item 4.

## Edge cases
- FS `disjoint = 1` override is intentionally unchanged.
- `test_tmy3_tester.py` oracle was extended with DNI and the unique-maximum rule; it still agrees with the code on 6 random histories.
- Files outside `src/meteoman/tmy`, `tests/unit/tmy`, `tests/fixtures/tmy`, and the docs listed in the card are untouched (`git diff --stat origin/main...` check).
