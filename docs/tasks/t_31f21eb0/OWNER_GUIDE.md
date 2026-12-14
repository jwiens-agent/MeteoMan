# CI timeout 10 → 15 min

**What changed:** the `ci` job in `.github/workflows/ci.yml` now has `timeout-minutes: 15` (was 10). The last T33 run took 9m44s, too close to the limit. This follows your decision of 2026-12-12 ("raise the limit").
`docs/PLAN.md` was updated in three places (lines 422, 470, 611) and a change-log row 21 was added. README has no mention of the limit; there is no CONTRIBUTING file.

**Check:** `git diff main --stat` shows only the workflow, PLAN.md and this folder. In the PR, the `ci` check should be green; its duration is noted in the PR/test report.

**Read in order:** `.github/workflows/ci.yml` (one line), `docs/PLAN.md` (4 lines).

**Limits:** no code changed; full pytest not run locally (optional per card).

Two existing tests pinned `timeout-minutes: 10`; the first CI run failed on them, so they now expect 15.
