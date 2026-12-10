# TEST_REPORT t_08af0a60 (T30 e2e and demo mode) - re-test at head df780d6

Tester tests: frontend/e2e/flow.tester.spec.ts (3 cases: health on 127.0.0.1, foreign Host rejected, non-EPW upload rejected). All pass.

## Sandbox (kept separate from CI)
Fresh `npm ci`, `uv sync --locked`, `npm run build`, then `npm run e2e`.
Browser: Chromium from Playwright 1.65.2 (build 1255).
- `npm run e2e`: 7 passed (23.7 s): AMY, TMY, DDY downloads (EPW and bundle pass read_epw via check_epw.py), upload tmyx_small.epw -> DDY, plus 3 tester cases.
- Break test: fixture tests/fixtures/epw/tmyx_small.epw renamed locally (restored, nothing committed): 1 failed, 6 passed, with `ENOENT ... tmyx_small.epw`. Clear failure.
- package.json diff vs main: only the line `"e2e": "playwright test"`. The earlier gap (no npm run e2e) is closed. README and OWNER_GUIDE use `npm run e2e`.
- Frontend lint, typecheck, check:types, check:licenses pass; vitest 171/171 pass (no check-licenses timeouts this run).
- `uv run pytest -q -n auto --dist loadfile`: 2718 passed, 11 skipped (516 s).
- e2e is not referenced under .github (not in CI).

## Uncovered criteria
None.

## Notes
- /tmp tmpfs filled up during the session (Playwright transform cache, other leftovers); not a product issue.

## CI (exact head)
Head df780d6 = PR #43 headRefOid. Run 48561569664, job `ci`: pass (6m1s).
