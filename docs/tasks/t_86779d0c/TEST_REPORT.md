# Cleanup 7: test report (card t_86779d0c, PR #46)

Developer head tested: `ee0ac8b`. Tester added only test files and this report.

## A. Sandbox results (fresh `uv sync --locked`, `npm ci`, `npm run build`, TMPDIR under ~/scratch)

| # | Case | Result |
|---|---|---|
| 1 | PR45 m1: AMY partial year, non-US station, restricted values removed, no key → `CredentialsMissing` with the standard CDS text, then `Reason: ... licensing` (`test_cleanup7_tester.py::test_amy_partial_year_no_key_error_has_licensing_reason_and_standard_text`) | pass |
| 2 | Same period, all values open, no key → station mode, no error | pass |
| 3 | Same period, with key → station mode | pass |
| 4 | PR45 m3: reason comes after the standard message (asserted by position) | pass |
| 5 | PR45 m2: 357 message says precipitation is set to 0 | pass |
| 6 | Design note 1: AMY/TMY/DDY with `fake_sources=True`: marker in EPW, DDY, report.json, report.md; no NOAA/NASA/Copernicus/ECMWF/NCEI in any text file | pass |
| 7 | EPW marker on the single `COMMENTS 1` line; DDY marker on line 1; report.md marker | pass |
| 8 | `fake_sources=False`: no "synthetic" text in any file | pass |
| 9 | PR44 m1 poll guard (`JobFlow.pollguard.tester.test.tsx`): a late FAILED answer of job1 does not mark job2 failed; job2's own answers still shown | pass (2 tests) |
| 10 | Mutation: `JobFlow.tsx` reverted to 8eea290 locally → developer test #6 and both of my tests fail (3 failed); restored | as expected |
| 11 | Mutation: `history.py` reverted to 8eea290 → case 1 fails; restored | as expected |
| 12 | e2e `demo.tester.spec.ts`: banner on every step; the downloaded bundle's DDY/report files carry the marker, no real provider | pass |
| 13 | `npm run e2e`: 9 passed (4 flow, 3 flow.tester, 2 demo.tester) | pass |
| 14 | Temp dir after a passing e2e run: none left in TMPDIR | pass |
| 15 | Forced failure (`E2E_PORT=1`): 1 failed; prints `e2e data kept for inspection: <dir>`; the dir exists | pass |
| 16 | `E2E_DATA_DIR` set by caller: run passes, directory not deleted | pass |

Commands:
```
uv run pytest -p no:cacheprovider -rw -q tests/unit/test_cleanup7_tester.py tests/unit/stations/test_restrictions.py   # 45 passed
cd frontend && npx vitest run src/features/job/JobFlow.pollguard.tester.test.tsx
cd frontend && npm run e2e ; E2E_PORT=1 npx playwright test e2e/flow.tester.spec.ts ; E2E_DATA_DIR=<dir> npx playwright test e2e/flow.tester.spec.ts
```

Full suite (sandbox): `uv run pytest -p no:cacheprovider -rw -q` serial on the developer head: **2783 passed, 11 skipped, 0 warnings**. The tester file alone (7 tests) ran separately: passed.
Frontend: ruff, ruff format, licence check, `typecheck`, `lint` clean; vitest 192 passed (21 files).

**Sandbox limitation:** `pytest -n auto` (and `-n 4`) crashes xdist workers here ("node down: Not properly terminated", INTERNALERROR in the loadscope scheduler) at roughly 45% of the run. This is the sandbox's memory/process limit, not the code; I used the serial run above and rely on CI for the xdist run.

**Warnings:** a full run prints none. A single-file run of `test_restrictions.py` prints one `StarletteDeprecationWarning` (httpx with `starlette.testclient`, from fastapi's package, not repo code); it matches the handoff.

## B. Acceptance criteria coverage
All card items are covered: PR43 M1 (14-16), design note 1 (6-8, 12; banner also by e2e), PR44 m1 (9-10), PR45 m1-m3 (1-5). README m1/m2/nits and docs fixes are text changes; I read the diff and they match the handoff, but no behavioural test applies. Uncovered: none that has behaviour. The skipped items listed in the handoff are all stated with reasons and none is in the card's required list.

Handoff notes: the handoff's forced-failure recipe (`E2E_PORT=1`) works as written. The handoff said "no new directory in `$TMPDIR`"; the config uses `os.tmpdir()`, which follows TMPDIR, so this holds only when TMPDIR is set.

## C. Exact-head CI
The head with these tests cannot name its own CI run in this file (a later commit would change the head). The exact-head `ci` result, run id and sha are in the card's completion summary. The developer's run 48663008621 on `ee0ac8b` was green.

# Round 1 (head 22e4118)

Fresh `uv sync --locked` and `npm ci`; TMPDIR under ~/scratch. My tests: `tests/unit/test_cleanup7_round1_tester.py` (6 tests, behavioural, no source-text checks).

| # | Case | Result |
|---|---|---|
| 1 | No key, station AMY, licensing removed core values: CDS sentence appears exactly once, "Reason:" once, after the sentence | pass |
| 2 | No key, all values open but solar lacks the year, so ERA5 is needed: plain message, CDS once, no "Reason", no "licens" | pass |
| 3 | `__cause__` of the raised error is the original `CredentialsMissing` with the CDS sentence | pass |
| 4 | Demo mode (`fake_sources=True`), Madrid and Adelaide, station mode: `report.licensing` is None; json+md contain no "CC BY" and no `cc_by_providers` name | pass (2) |
| 5 | Real mode, Madrid, station mode: licensing section lists providers, "CC BY" in report.md, no demo marker (unchanged) | pass |
| 6 | Mutation: `history.py` and `common.py` reverted to 4d1579f: cases 1 and 4 fail (3 failed); restored | as expected |
| 7 | m4 by reading: "7 passed" is now 9 in both OWNER_GUIDEs, "4 passed" in t_08af0a60 TEST_HANDOFF now 9 (the files the architect named). The older `t_08af0a60/TEST_REPORT.md:8` still says "7 passed", true when written; a dated record not named by m4 | pass |
| 8 | m3 by reading: `playwright.config.ts` comment and OWNER_GUIDE "Known deviation" explain config-time creation, reporter cleanup, the `--reporter`/`--list` leftover and the `E2E_DATA_DIR` escape | pass |
| 9 | `npm run e2e`: 9 passed; no `meteoman-e2e-*` left in TMPDIR | pass |

Full suite: `uv run pytest -q -n 2 --dist loadfile` **2802 passed, 11 skipped** (developer's 2796 plus my 6). `-n auto` crashes workers in this sandbox, so I used `-n 2`. Frontend: typecheck, lint clean; vitest 192 passed (21 files). `ruff check` and `ruff format --check` clean.

Coverage: items 1-3 (tests), 4-5 (reading), e2e (run). Uncovered: none. Not tested: DN1 and m6, out of scope. Handoff: accurate.

Exact-head CI: see the card completion summary.
