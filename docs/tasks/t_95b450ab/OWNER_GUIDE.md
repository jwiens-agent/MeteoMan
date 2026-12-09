# T21 TMY3 selection: Owner guide

## What changed and why
Adds the part of TMY that picks, for each calendar month, which source year is "typical" (SPEC §4.4 T2, AC3). It follows the TMY3 method: compare each year's daily values with the long-term distribution (the Finkelstein–Schafer statistic, FS), combine ten indices with the TMY3 weights (WS), keep the 5 best years, rank them by how close their solar mean and median are to long-term, then drop years with unusually persistent hot, cold or dull spells. Selection only: no EPW assembly, no downloads.

## Run it
```
uv sync --locked
uv run pytest -q tests/unit/tmy
python3 tests/fixtures/tmy/gen_handcheck.py && git status --short tests/fixtures   # must show no change
```
Look at `tests/fixtures/tmy/handcheck_expected.csv` (FS per index and WS per year) and `handcheck_ranking.csv` (the 5 candidates in rank order with persistence exclusions and the chosen year).

## Manual checks
1. Run the tests: all pass.
2. Run `gen_handcheck.py`: it uses plain Python only (no numpy, pandas or meteoman) and the committed CSVs/JSON do not change. That is the independent calculation.
3. Open the ranking CSV: 5 rows, 2001 (worst WS) absent, rank order differs from WS order, exactly one row has `chosen` = 1 and no exclusions.
4. In a Python shell: `from meteoman.tmy.method import TmyConfig; TmyConfig(weights={...})` with weights not summing to 1 raises `InvalidTmyConfig`.

## Files to read, in order
1. `src/meteoman/tmy/method.py`: index names, default weights, `TmyConfig` validation, protocol.
2. `src/meteoman/tmy/fs.py`: hourly→daily indices, empirical CDF, FS, WS.
3. `src/meteoman/tmy/tmy3.py`: pre-selection, ranking, run counting, persistence, `Tmy3Method.select`.
4. `tests/fixtures/tmy/gen_handcheck.py` and the three fixture files.
5. `tests/unit/tmy/test_tmy3.py`.

## Known limits
- **FS = 1 for disjoint distributions.** The plain formula gives (n+1)/2n, (n-1)/2n or even 0 when a candidate lies wholly on one side of the long-term sample, because its own CDF steps from 1/n to 1. To meet the acceptance criterion `fs_statistic` returns exactly 1 whenever the supports are disjoint (all candidate days below the smallest, or above the largest, long-term value); otherwise the plain formula applies. It is a defined special case, so FS jumps to 1 at that boundary.
- Ranking rule (rank-sum of mean and median closeness) and the run definition (≥ 1 consecutive calendar day, per-month long-term percentiles, ties all excluded) are my reading of PLAN §3.6/TMY2; Wilcox & Marion could not be read offline, so docstrings cite the report without page numbers.
- Hourly→daily helper `daily_indices` is tested on a small case only; no real data run.
