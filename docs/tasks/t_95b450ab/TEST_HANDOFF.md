# T21 TMY3 selection: Test handoff

Card t_95b450ab, branch `feat/t21-tmy3-selection`. Selection only (no EPW assembly, no data sources).

## Setup
```
cd <your checkout of the branch>
uv sync --locked
```

## Full suite
```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
```
Expected: everything passes. Take counts from the CI run on the final head, not from this file.
T21 tests only: `uv run pytest -q tests/unit/tmy`.

## Cases (all in `tests/unit/tmy/test_tmy3.py`)
| Criterion | What to check | Expected |
|---|---|---|
| FS = 0 identical | `test_fs_identical_distributions_is_zero` | exactly 0.0 |
| FS = 1 disjoint | `test_fs_disjoint_distributions_is_one`, `test_fs_disjoint_distinct_days_follow_the_formula` | 1.0 for a candidate whose days are tied or single-day and entirely on one side of the long-term sample. For n distinct days the literal formula gives (n+1)/2n or (n-1)/2n. **Interpretation to confirm**, see OWNER_GUIDE "Known limits". |
| Hand-checked FS/WS | `test_handcheck_fs_and_ws_match_independent_csv` | all 6 years × 10 indices + WS equal `handcheck_expected.csv` to 1e-9 |
| 5 candidates, ranking, choice | `test_handcheck_candidates_ranking_and_choice_match_csv` | years/ranks/exclusions/chosen equal `handcheck_ranking.csv` (2001 is dropped; ranking differs from WS order) |
| Persistence | `test_persistence_excludes_longest_run / _most_runs / _zero_runs`, `test_run_stats_*` | the crafted candidate is excluded with reason `longest_run:*` / `most_runs:*` / `zero_runs:*` |
| Fallback | `test_fallback_to_first_ranked_when_all_candidates_excluded` | `fallback` True, chosen = rank 1 |
| Excluded months | `test_excluded_month_never_candidate_nor_in_long_term`, `test_exclusion_is_per_month_not_per_year` | not a candidate, not in `ws_by_year` / `long_term_years`, results equal to the history with that month deleted |
| Weights | `test_default_weights_*`, `test_custom_weights_*`, `test_invalid_weights_rejected` | defaults = TMY3 (1/20, 2/20, 5/20, sum 1); bad sum, negative, NaN, bool, missing/unknown keys raise `InvalidTmyConfig` |

## Independent recompute
`python3 tests/fixtures/tmy/gen_handcheck.py` (plain Python, no numpy/pandas/meteoman) regenerates the JSON and both CSVs; `git diff` must stay empty. Recompute at least three FS and one WS from `handcheck.json` with your own script and compare to the CSV.

## Edge cases
- Fewer than 5 years: all years are candidates. All years of a month excluded: `InsufficientHistory`.
- Check §3.6 weights and the persistence rule against Wilcox & Marion 2008. Rule as implemented: per criterion (day mean DB > long-term 67th percentile, < 33rd, daily GHI < 33rd; per calendar month, linear quantiles), exclude the candidate(s) with the longest run, with the most runs, and with zero runs; ties are all excluded; pick the best-ranked survivor, else rank 1. Ranking is by sum of the mean-diff rank and median-diff rank of daily GHI, ties broken by lower WS, then earlier year.
