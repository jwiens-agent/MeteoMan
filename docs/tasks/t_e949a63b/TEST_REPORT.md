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

# Round 1

Reviewed head e105417 (developer) plus tester tests. Sandbox results and exact-head CI are kept separate.

## Sandbox results (fresh `uv sync --locked`, `npm ci`, TMPDIR under `$HOME`)

| # | Case | Result |
|---|------|--------|
| 1a | `createJob` types: `src/api/createJob.tester.test.ts` (`expectTypeOf`: `JobCreated` equals the `paths` 202 body, differs from `JobStatus`, `createJob` resolves to `JobCreated`, takes `JobRequest`; runtime posts JSON and resolves to `{job_id}`) | PASS |
| 1b | Probe (not committed): `const j: JobStatus = await api.createJob(req)` in `src/zz_probe_a.ts` → `npm run typecheck` exit 2, `TS2739: Type '{ job_id: string; }' is missing the following properties ... files, product, progress, state, warnings` | PASS |
| 2 | Licence wrapper, fake package `probepkg@2.3.4` via `--start`: pass `(MIT OR Apache-2.0) AND ISC`, `GPL-3.0 OR MIT`, `MIT OR (GPL-3.0 AND LGPL-3.0)`, `BSD-3-Clause AND (MIT OR GPL-2.0)`, `ISC+`; fail (exit 1, package named) `(MIT OR Apache-2.0) AND GPL-3.0`, `GPL-3.0 OR LGPL-3.0`, `MIT AND (GPL-3.0 OR AGPL-3.0)`, `MIT WITH Classpath-exception-2.0`, `Proprietary`, empty, array `["ISC","AGPL-3.0"]`; override `probepkg@2.3.4` passes, override for `@2.3.5` still fails. File `scripts/check-licenses.round1.tester.test.mjs` (the developer's list in `check-licenses.test.mjs` also passes) | PASS |
| 2b | Rules compared with `scripts/check_licenses.py::expression_ok` by reading: same tokenising, OR/AND precedence, `+` suffix, `WITH` fails by leftover token | PASS |
| 3 | `.github/workflows/ci.yml`: order Lint, Licence, node steps, Tests (`pytest -n auto --dist loadfile --durations=15`), EnergyPlus serial; `timeout-minutes: 10` unchanged; `pyproject.toml` diff is one line (`pytest-xdist>=3.8.0`) | PASS |
| 3b | Local `uv run pytest -n auto --dist loadfile -q` → 2650 passed, 11 skipped in 311.6 s (5m11s on this Mac) | PASS |
| 4a | Probe: `process.env.FOO` in `src/zz_probe_b.ts` → `npm run typecheck` `TS2591: Cannot find name 'process'` | PASS |
| 4b | Probe: conditional `useState` in `src/zz_probe_c.tsx` → `eslint` error `react-hooks/rules-of-hooks` | PASS |
| 4c | `vite.config.ts` (uses `process.env`) still typechecks via `tsconfig.node.json`; `npm run typecheck` clean | PASS |
| 5 | Docs: OWNER_GUIDE says 29 tests (developer count; with tester files the run is 45); TEST_HANDOFF lists `eslint-plugin-react-hooks` (MIT) and `pytest-xdist` (MIT) | PASS |

Commands: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -n auto --dist loadfile`; `cd frontend && npm run check:types && npm run lint && npm run typecheck && npx vitest run && npm run build && npm run check:licenses` (all exit 0; vitest 7 files, 45 tests).

## Exact-head CI
Run on the head that contains this report. Because `**/*.md` and `docs/**` are in `paths-ignore`, a report-only push would not run CI, so the durations and conclusion are quoted in the kanban summary and in a PR comment, not here.

## Uncovered criteria
None for items 1–5.

## Handoff notes
- The developer edited `tests/unit/test_ci_skeleton_tester.py` (one line, `pytest-xdist` added to `SECTION5_DEV`), outside the allowed paths. It is needed because that test pins the dev dependencies exactly; I accept it as a bounded, necessary deviation. No other Python test failed under xdist.
- `process` in `src/` is caught by `typecheck` only (typescript-eslint turns `no-undef` off); lint does not flag it. The handoff says this correctly.
- Prettier is not part of the npm checks; `prettier --check` reports style differences in 13 files, so it is not enforced.
