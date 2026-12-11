# Cleanup 8 — Test handoff

Kanban card t_ccb46fd1. Branch `chore/cleanup-8` (worktree branch `wt/t_ccb46fd1`).

## Setup
```
cd <worktree>
export TMPDIR=$HOME/scratch/t_ccb46fd1; mkdir -p $TMPDIR
uv sync --locked
(cd frontend && npm ci && npm run build)
```
Keep TMPDIR under ~/scratch (`/tmp` is 512 MB).

## Full suite (expected)
```
uv run ruff check src tests && uv run ruff format --check src tests
uv run python scripts/check_licenses.py
uv run pytest -n 4 --dist loadfile -q        # 2826 passed, 11 skipped
cd frontend && npm run typecheck && npm run lint && npm run check:types && npm run check:licenses
npm test                                      # 193 tests (21 files) passed
npm run e2e                                   # 9 passed
```
New backend tests: `tests/unit/test_cleanup8.py` (23). `tests/unit/test_cleanup7_round1.py` has 7 tests (was 6). New frontend test: "v1: a non-US station is shown as running on reanalysis" in `LocationStep.test.tsx`.

## What changed (items)
A. v1: no non-US GHCNh data. `restrictions.toml` has `non_us_station_mode = false`.
B. DDY minimum on the server (3 usable years; warning under 10).
C. Station-mode POWER lag limit: unchanged (no code).
D. Very humid DDY: loud failure kept (no code).
E. PR #46 M1 (test rewritten), m1 (singular test), n1 (docstring line), DN1 (demo labels).

## Test cases

### A. Non-US station → reanalysis
1. `uv run pytest tests/unit/test_cleanup8.py -q` → `23 passed`.
2. All-open non-US station (`ASN00023034`, every dry-bulb code `88`), station mode, with an ERA5 key (fakes): `h.stats.mode == "reanalysis"`, `licence_switched`, one `LICENCE_SWITCHED_TO_REANALYSIS` warning mentioning "outside the US", and the station adapter got **no** call (`test_all_open_non_us_station_runs_on_reanalysis_without_fetching_the_station`).
3. Same without an ERA5 key: `CredentialsMissing`, text has the CDS sentence once and "data licensing" + "no GHCNh observations from stations outside" (`..._without_key_gives_credentials_missing_with_the_reason`).
4. US station (`USW00094846`) unchanged: station mode, no switch; code 357 still dropped (`LICENCE_SOURCE_357_DROPPED`).
5. US territories `RQ…`, `GQ…`, `VQ…` are non-US: `licence_hint == "reanalysis_only"`.
6. Hints: `USW00094846` → `observed`; `ASN00023034`, `UKM00003772` → `reanalysis_only`. Search (`GET /api/stations?q=ADELAIDE`) still lists non-US stations, each with `reanalysis_only`.
7. `GET /api/config` → `cc_by_providers == []`. A switched AMY report has `licensing.cc_by_providers == []`, report.md says "uses no GHCNh observations from stations outside the US", and has no "CC BY providers" and no provider name.
8. Flip locally (do not commit): in `src/meteoman/data/restrictions.toml` set `non_us_station_mode = true`. T32 is back: ASN station with all-open codes runs in station mode, hint `may_use_reanalysis`, providers listed in `/api/config`. (`test_flipping_the_toml_flag_restores_t32` does this through the `t32_rules` fixture.) Revert the edit afterwards (`git checkout src/meteoman/data/restrictions.toml`).
9. UI: pick a non-US station (demo mode, search "ADELAIDE"): notice "…reanalysis mode (ERA5 and NASA POWER) at the station's coordinates…", no CC BY provider list; the nearby list says "(runs on reanalysis: licensing)".
10. `docs/DATA_LICENSING.md` ends the §8 section with "v1: non-US GHCNh data excluded entirely (owner, 2026-12-10); NCEI letter optional; restore via restrictions.toml."

### B. DDY minimum
11. `POST /api/jobs` product `ddy`, period 2022–2023 → HTTP 422, text "A DDY needs at least 3 years of data; the range 2022-2023 has 2." Period 2021–2023 → 202. (`test_api_refuses_a_two_year_ddy_with_422`)
12. Direct `run_ddy` with 1 or 2 years → `RequestError` "at least 3 years … has N".
13. Three years requested but March of two of them excluded (too much filled data): `RequestError` "Only 1 usable year(s) in 2021-2023; a DDY needs at least 3." Counting is the TMY's (fewest usable years over the twelve months).
14. 5 years (2019–2023): report warning `FEW_YEARS_DDY` ("Only 5 usable year(s) … fewer than 10"), also in report.md. 10 years: no such warning.
15. UI: the UI already blocks DDY below `limits.tmy_min_years` (3) and warns under 10 years; unchanged. Check in the demo: DDY with 2 years → Run is blocked with "A DDY needs at least 3 years…".
16. DDY from an uploaded EPW still works (no minimum, single year by nature): `test_ddy_from_upload_stays_allowed`; e2e "upload an EPW → DDY from the upload".

### E. PR #46 follow-ups
17. M1: `uv run pytest tests/unit/test_cleanup7_round1.py -q` → 7 passed. Mutant: in `src/meteoman/pipeline/history.py` change `if not (core_gap and core_removed):` to `if not core_removed:` → `test_removed_values_without_a_core_gap_give_the_plain_message` fails. Revert with `git checkout src/meteoman/pipeline/history.py`.
18. m1: `test_reason_uses_the_singular_for_one_removed_value` ("removed 1 value of core variables").
19. n1: `licensing_section` docstring in `products/common.py` says `synthetic=True` returns None.
20. DN1: demo (`fake_sources=True`) `/api/config` sources: "NOAA GHCNh (synthetic stand-in)", "NASA POWER (synthetic stand-in)", "ERA5 (CDS)". Real mode: "NOAA GHCNh", "ERA5 (CDS)", "NASA POWER".

## Edge cases
- The T32 tests (`test_restrictions*.py`, `test_history*.py`, `test_cleanup7*.py`) run under `t32_rules` (`tests/conftest.py`), which writes a temp copy of the TOML with only that line flipped. Check that fixture asserts exactly one flag line.
- A TOML without `non_us_station_mode` defaults to `true` (T32 behaviour).
- US station + 357 + no key: unchanged messages from Cleanup 7.
- Upload DDY must not emit `FEW_YEARS_DDY`.

## Not done / out of scope
README not edited (card rule). If wanted, one README line: "v1 uses NOAA GHCNh data for US stations only; non-US stations run on ERA5 + NASA POWER." Prettier config and the JobFlow catch-branch test (round 0 follow-ups) are not part of this card's list.

## Round 1 (architect CHANGES, PR #47 comment 7637597603)
Setup: `uv sync --locked` and `(cd frontend && npm ci)`. Follow-ups are labelled PR #46 M1, m1, n1, DN1.
21. Item 1 (UI): `cd frontend && npx vitest run src/features/job/JobFlow.test.tsx`. Case "shows the v1 reason and no list when the run was switched with nothing restricted": `switched_to_reanalysis: true`, `restricted: []` shows "uses no GHCNh observations from stations outside the US", no "does not allow use here", no "Licence restricted hours" list. The existing licensing case (restricted `dry_bulb_c` 120 h) still shows the T32 text and its list.
22. Item 2: `uv run pytest tests/unit/test_cleanup8.py -q` → 24 passed. Mutant: in `src/meteoman/report/markdown.py` replace `if lic.switched_to_reanalysis and not lic.restricted:` with `if False:` → `test_switched_report_names_no_cc_by_provider_and_says_why` fails (the assertion reads only the `## Data licensing` slice). Revert with `git checkout src/meteoman/report/markdown.py`.
23. Item 3: `check_period` no longer sets `station_mode_blocked` (only `history.py` does); `PeriodCheck.station_mode_blocked` stays.
24. Item 4: `DDY_MIN_YEARS = TMY_MIN_YEARS` in `api/schemas.py`. `test_ddy_with_nine_usable_years_warns` expects one `FEW_YEARS_DDY` ("Only 9 usable year(s)"); the 10-year case has none.
25. Item 5 (read): `ddy.py` `_min_years_error` and OWNER_GUIDE say a year is usable unless one of its months is excluded; OWNER_GUIDE no longer overclaims the UI or hedges; `LicensingSection.restricted` comment records the DN1 rule.
Full suite: `uv run pytest -n auto --dist loadfile -q` → 2838 passed, 11 skipped. Frontend: `npm test`, `npm run e2e`.
