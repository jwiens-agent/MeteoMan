# Test handoff t_31f21eb0
Setup: `git fetch origin && git checkout chore/ci-timeout-15` (or this worktree).
1. `git diff origin/main --stat` → only `.github/workflows/ci.yml`, `docs/PLAN.md`, `docs/tasks/t_31f21eb0/*`, and two test files that asserted the old value (`tests/unit/test_ci_skeleton_tester.py:54`, `tests/eplus/test_eplus_tester.py:111`).
2. `git diff origin/main -- .github/workflows/ci.yml` → exactly one changed line: `timeout-minutes: 10` → `15`. No other workflow change.
3. `grep -n "10 min\|timeout-minutes: 10" docs/PLAN.md README.md` → no CI-limit hit (line 649 "within 10 min of an hour boundary" is unrelated). PLAN lines 422, 470, 611 say 15; change-log row 21 exists.
4. `gh run list --branch chore/ci-timeout-15` → `ci` run for the exact head is green; record its duration. Confirm headRefOid == final HEAD.
5. `uv run ruff check . && uv run ruff format --check .` → clean.
Push: `git push origin HEAD:chore/ci-timeout-15`. Must not use [skip ci].
