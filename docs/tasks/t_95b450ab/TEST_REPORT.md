# T21 TMY3 selection: Test report (PR #13)

Developer head c111bfb. Tester additions: `tests/unit/tmy/test_tmy3_tester.py`, `docs/tasks/t_95b450ab/tester/recompute.py`, this report.

## Verdict: FAIL on acceptance criterion 1 (FS = 1 for disjoint). Everything else passes.

## Sandbox results (fresh `uv sync --locked`)
Commands: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`
- Lint, format, licence check: clean.
- Full suite: 716 passed, 3 xfailed (the 3 xfails are my AC1 cases below, strict).
- `uv run pytest -q tests/unit/tmy`: 40 passed, 3 xfailed.

## Cases
| Criterion | Evidence | Result |
|---|---|---|
| FS = 0 identical | dev `test_fs_identical_*`; mine `test_fs_bounds_and_endpoints` | pass |
| FS = 1 disjoint | mine `test_fs_disjoint_is_one_literal_ac` (3 params) | **FAIL (xfail)** |
| Hand-check FS/WS to 1e-9 | `python3 docs/tasks/t_95b450ab/tester/recompute.py` (stdlib only): all 60 FS + 6 WS vs `handcheck_expected.csv`, max abs diff 0.0. WS 2001..2006 = 0.202361111, 0.123092593, 0.097398148, 0.062416667, 0.106666667, 0.183101852 | pass |
| 5 candidates + ranking | mine `test_handcheck_matches_independent_oracle` (stdlib oracle of PLAN §3.6 for ranking, persistence, choice) | pass |
| Persistence longest / most / zero runs | dev tests + oracle agreement on handcheck and 6 random histories | pass |
| Fallback | dev `test_fallback_*` | pass |
| Excluded months | mine `test_random_history_matches_oracle_and_excluded_month` (6 seeds): excluded year absent from candidates, `ws_by_year`, `long_term_years`; results equal the oracle on the reduced history | pass |
| Weights | mine `test_default_weights_are_the_plan_values` (1/20, 2/20, 5/20 per PLAN); dev validation tests | pass |

## AC1 failure detail
`fs_statistic(cand, lt)` uses the candidate's own CDF versus the long-term CDF at the candidate's days.
- `fs_statistic([10.0], [1,2,3])` = 0.0 and `fs_statistic([10,10,10], [1,2,3])` = 0.0: a candidate wholly above the long-term sample gives 0, not 1.
- `fs_statistic([0.0,0.5,0.7], [1,2,3])` = 2/3, not 1 (distinct days wholly below).
- Only tied/single-day candidates wholly below give 1.
The developer flagged this. The card and PLAN T21 say "FS ... of disjoint ones is 1". As implemented that holds only in one narrow case, and the result is asymmetric (below gives high FS, above gives 0). Needs an owner decision: either amend the criterion to the literal Finkelstein-Schafer behaviour, or change FS so disjoint gives 1. I did not change app code.

## Source check (Wilcox & Marion 2008)
The report is not available offline, so I checked the rules only against PLAN §3.6, which the implementation matches: weights 1/20 (DB max/min, DP max/min, wind max/mean), 2/20 (DB mean, DP mean), 5/20 (GHI, DNI); 5 lowest-WS candidates; rank by mean and median GHI closeness; persistence on 33rd/67th percentiles of daily mean DB and 33rd of GHI with longest, most, zero runs. Not verified against the report itself: the rank-sum ranking rule, tie handling, and that persistence percentiles are per calendar month (the developer also flags these). The docstrings carry no page numbers.

## Handoff notes
Handoff was followable. The `FS = 1` row in TEST_HANDOFF.md already hedges; it is the item above.

## Exact-head CI
See the section appended after the push.

## Round 2 (head 2caaf20 re-verified)

### Sandbox (fresh `uv sync --locked`)
- ruff check, ruff format --check, check_licenses.py: clean. `uv run pytest -q`: 719 passed.
- `docs/tasks/t_95b450ab/tester/recompute.py` (stdlib only): max abs diff vs CSV over 60 FS + 6 WS = 0.0.
- AC1: my three former xfail disjoint cases now pass as ordinary tests (disjoint above/below = 1, identical = 0).
- All other ACs unchanged and passing (ranking, persistence x3, fallback, excluded months, weights).
- Caveat: rank-sum ranking rule and per-month percentiles remain unverified against Wilcox & Marion (not available offline). Disjoint=1 is a defined special case.

### Exact-head CI
See the final section appended after the push.
