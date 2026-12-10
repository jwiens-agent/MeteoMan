# T27 test report

Developer head tested: `0c76bee`. Tester adds only `frontend/src/shell.tester.test.tsx`, `frontend/src/api/client.tester.test.ts` and this report.

## Sandbox results (fresh `uv sync --locked`, `npm ci`; sandbox Node v26.13.1, handoff asks for 24)

| # | Case | Result |
|---|------|--------|
| 1 | Shell renders in vitest (7 steps in order, heading, Back disabled on 1, Next disabled on 7, step-list jump, `aria-current`) — `App.test.tsx` and `shell.tester.test.tsx` | PASS |
| 2 | `npm run build` output served at `/` by a real `python -m meteoman serve --port 18765`: Host `localhost:18765` → 200 with `id="root"`; `127.0.0.1:18765` → 200; `evil.example` → 400; `/assets/index-*.js` → 200; `/api/health` → 200 | PASS |
| 3 | Stale types: appended line to `types.ts` → `check:types` prints "src/api/types.ts is stale", exit 1; `gen:types` restores, `git diff --stat` empty, twice (deterministic) | PASS |
| 4 | Licence check: `check:licenses` exit 0 (MIT 3, BSD-2-Clause 1); fake `GPL-3.0` dependency via `--start <dir>` exits 1 naming `fake@1.0.0`; unit test in `npm test` passes | PASS |
| 5 | Nothing under `frontend/` references `report.schema` (grep empty) | PASS |
| 6 | Dev proxy: `METEOMAN_API_URL=http://127.0.0.1:18765 npm run dev -- --port 15173`, `curl localhost:15173/api/health` → `{"status":"ok","version":"0.1.0"}` | PASS |
| 7 | Without `frontend/dist`, `serve` starts: `/` 404, `/api/health` 200 | PASS |
| 8 | API client (tester): JSON parse, `ApiError` status/detail, non-JSON body, job id encoding (3 tests) | PASS |
| 9 | README host rule reads "`0.0.0.0` or `::` allows any and warns" | PASS |

Commands: `npm run check:types && npm run lint && npm run typecheck && npm test && npm run build && npm run check:licenses` (all exit 0; vitest 5 files, 13 tests); `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q` → 2650 passed, 11 skipped, 7 deselected.

Sandbox note: `/tmp` was 100% full (512 MB tmpfs), which first made `check:types`, the licence unit tests and background processes fail with ENOSPC. Rerun with `TMPDIR` under `$HOME`, all passed. This is an environment issue, not a T27 defect.

## Exact-head CI

See the final section appended below after the run finished.

## Uncovered criteria
None. Case 7 of the handoff (CI) is covered by the CI section.

## Handoff notes
- Handoff says Node 24; sandbox has Node 26 and everything still passes (`engines` is `>=24`).
- The dev proxy case needed a free port and a running API; works as written.
