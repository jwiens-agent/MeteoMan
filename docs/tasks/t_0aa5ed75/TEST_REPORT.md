# TEST_REPORT: ERA5 one CDS request per job (t_0aa5ed75)

Tester file: `tests/unit/sources/test_era5_batch_tester.py` (9 tests, own fake client on top of `support.era5_fake.csv_for`).

| Case | Result |
|---|---|
| T1 15 uncached years -> exactly 1 retrieve (`2011-01-01/2025-12-31`) | PASS |
| T2 2011-13 and 2017 cached -> 2 calls (2014-16, 2018-25) | PASS |
| T3 size/cost/limit error (3 wordings) -> split, success, per-year entries right, <=7 calls | PASS x3 |
| T4 every request rejected -> terminates with `CdsRequestError`, <=5 calls | PASS |
| T5 batched entries read by `fetch_year` as cache hits, identical frames, no call; `fetch_year` entry read by `fetch_years` | PASS |
| T6 ERA5T clamp (`2025-01-01/2026-03-03`), 2026 re-fetched a day later, 2025 not | PASS |
| T7 dummy key in env never in any sidecar; sidecars are valid JSON | PASS |

## Commands
- `uv run pytest -q tests/unit/sources/test_era5_batch_tester.py` -> 9 passed
- `uv run ruff check .`, `ruff format --check .`, `scripts/check_licenses.py` -> clean
- Full suite: `pytest -n 4 --dist loadfile` crashed xdist in my sandbox (6 GB RAM, workers "not properly terminated", same as the developer reported). Run per directory with `-n 0` instead: every directory passed (core, ddy, design, epw, jobs, pipeline, preprocess, products, report, solar, sources 407, stations, tmy, eplus 13+11 skipped, loose tests 835) except `tests/unit/api/test_api.py::test_all_products_run_and_download`, which hit `BrokenProcessPool` (worker killed, memory) and **passes alone** (1 passed). Not related to ERA5. CI is the gate.

## Live evidence (developer's, not re-run)
`live_check.log` is consistent with the handoff: 1 retrieve, 2019-01-01/2021-12-31, 83.9 s, frames and sidecar keys identical to per-year entries. No key in the log or in `docs/tasks`. Only a `CDSAPI_KEY=...` placeholder in OWNER_GUIDE. I did not re-run live.

## Criteria
All card criteria are covered (call counts, split, cache both ways, clamp, no credentials, existing tests unchanged, history uses batch only for ERA5 via the developer's `test_history_era5_batch.py`). Not covered by a tester test: progress reporting (covered only by the developer's tests) and the live check.

## Unclear in the handoff
`-n auto` / `-n 4` instability is sandbox-specific; the handoff already says so.

## CI
See the verdict in the card.
