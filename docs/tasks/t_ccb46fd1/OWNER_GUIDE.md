# Cleanup 8 — Owner guide

Kanban card t_ccb46fd1 · branch `chore/cleanup-8`.

## What changed and why
- **US-only station data (v1).** Your 2026-12-10 decision: no non-US NOAA GHCNh data. Any station whose ID does not start with `US` (including Puerto Rico, Guam and the Virgin Islands) now always runs in reanalysis mode (ERA5 + NASA POWER), even if every source code is open or CC BY. The report and the error message say it was for data licensing. No GHCNh request is made for such a station. US stations are unchanged (code 357 is still dropped). Search still lists non-US stations, marked "runs on reanalysis: licensing". The report panel in the UI shows the same reason as `report.md` (this version uses no station observations outside the US; the whole run used ERA5 and NASA POWER), with no empty list. The old T32 text and its list of restricted hours appear only when the flag is `true` and hours were actually restricted. CC BY providers are no longer named in the pre-run notice or the report, because none is used.
- **One switch.** `src/meteoman/data/restrictions.toml` has `non_us_station_mode = false`. Set it to `true` and the T32 rules (per-value source codes, whole-station switch) are back, with no code change.
- **DDY minimum.** The server now refuses a DDY with fewer than 3 years (HTTP 422, same wording as the UI) or fewer than 3 usable years (a year is usable unless one of its months is excluded: too large a share of hours the mode's rule rejects). Fewer than 10 usable years adds a report warning (`FEW_YEARS_DDY`). A DDY from an uploaded EPW is a single year by nature and stays allowed.
- **PR #46 follow-ups (M1, m1, n1, DN1).** The test that was supposed to cover "removed values, no core gap" really does now (it fails against the mutant); a test for "1 value" wording; a docstring line; the demo `/api/config` labels NOAA GHCNh and NASA POWER as synthetic stand-ins.

## Owner decisions (recorded, no code)
- C. Station-mode POWER lag limit: kept unchanged.
- D. Very humid DDY: the loud failure stays for v1; the WetBulb fallback is after v1.

## Run it
```
uv sync --locked && (cd frontend && npm ci && npm run build)
METEOMAN_FAKE_SOURCES=1 uv run python -m meteoman serve    # demo mode; open http://127.0.0.1:8000
```

## Manual checks
1. Demo mode, search "ADELAIDE": the notice says this version uses no observations outside the US and the run is on reanalysis; no CC BY list. Expected: also "(runs on reanalysis: licensing)" in the nearby list.
2. Search "CHICAGO O'HARE" (US): no notice; station mode as before.
3. DDY with a 2-year range: blocked in the UI. Via API (`POST /api/jobs`) you get 422 "A DDY needs at least 3 years…".
4. DDY with 5 years: runs; report.md shows the `FEW_YEARS_DDY` warning.
5. DDY from an uploaded EPW: works.
6. Open `/api/config` in demo mode: sources show "(synthetic stand-in)" for GHCNh and POWER.
7. Edit the TOML flag to `true` and restart: ADELAIDE hint goes back to "may switch to reanalysis". Revert afterwards.

## Files worth reading, in order
1. `src/meteoman/data/restrictions.toml` — the new flag and its comment.
2. `src/meteoman/stations/restrictions.py` — `station_mode_blocked`, new hint `reanalysis_only`.
3. `src/meteoman/pipeline/history.py` — blocked station goes straight to reanalysis; new reason text.
4. `src/meteoman/products/ddy.py` — `MIN_YEARS`, usable-year count, `FEW_YEARS_DDY`.
5. `src/meteoman/api/schemas.py`, `api/app.py` — 422 rule, hint type, providers, demo labels.
6. `src/meteoman/report/markdown.py`, `report/codes.py` — report text and new warning code.
7. `frontend/src/features/location/LocationStep.tsx` — the new notice.
8. `tests/unit/test_cleanup8.py`, `tests/unit/test_cleanup7_round1.py`, `tests/conftest.py` (`t32_rules`).
9. Docs: `docs/DATA_LICENSING.md` (one line), fixes in `docs/tasks/{t_a5a98b89,t_86779d0c}/`.

## Known limits
- The T32 tests now run with the flag flipped (`t32_rules`), so they guard the restorable behaviour; the v1 behaviour is guarded by `test_cleanup8.py`.
- The frontend stops counting at the form; the "usable years" rule (excluded months) can only fail on the server, as a failed job with a message.
- README not changed (card rule): a line about US-only station data would fit there.
- Prettier config and the JobFlow catch-branch test (round 0 follow-ups) are still open.
