# T30 TEST_REPORT (tester)

Developer head tested: 04497164. Browser: Chromium via Playwright 1.65.2 (build 1255, /opt/playwright), headless.

## Sandbox results (kept separate from CI)
Setup: `uv sync --locked`, `cd frontend && npm ci && npm run build`, TMPDIR under ~/scratch/t_08af0a60/tmp.

| Case | Result |
|---|---|
| `npm run e2e` | **FAIL**: `Missing script: "e2e"` (frontend/package.json has no such script) |
| `npx playwright test` (same suite): AMY, TMY, DDY downloads, upload -> DDY (4 developer tests) | PASS, 4 passed (about 23 s); EPW and bundle parsed by `read_epw` through check_epw.py |
| flow.tester.spec.ts: health on 127.0.0.1 | PASS |
| flow.tester.spec.ts: foreign Host header rejected (status >= 400) | PASS |
| flow.tester.spec.ts: non-EPW upload not accepted (no "File accepted", alert shown) | PASS |
| Combined run | 7 passed |
| Break: tmyx_small.epw renamed locally | test 4 fails clearly (`ENOENT ... tmyx_small.epw`), tests 1-3 pass; restored |
| Break: frontend/dist moved away | config throws "frontend/dist is missing: run `npm run build` first"; restored |
| Break: port already in use | not run (sandbox blocked my helper command); developer claim unverified |
| e2e not in CI | PASS: `grep -rniE "e2e\|playwright" .github` has no matches |
| `npm run lint`, `typecheck`, `check:types`, `check:licenses`, `build` | PASS |
| `npm test` | 135 passed (14 files). Note: under load (run alongside pytest) 8-19 check-licenses tests hit the 5 s timeout; alone they pass |
| `uv run pytest -n auto --dist loadfile -q` | 2718 passed, 11 skipped (360 s) |

## Acceptance / coverage
- AMY, TMY, DDY runs and downloads, read_epw check, upload -> DDY, README Demo mode, not in CI: covered and passing.
- **Not met: "`npm run e2e` passes locally"** (PLAN section 8 acceptance, card body). The script does not exist; adding `"e2e": "playwright test"` to frontend/package.json was forbidden for the developer and I may not edit application/config code. Needs an owner/architect decision.

## Handoff notes
- Handoff accurately flagged the missing script. Everything else was accurate.
- Playwright cache in /tmp (tmpfs) filled /tmp during my run; not a product issue.

## CI (exact head)
See the card summary; filled in at verdict time.
