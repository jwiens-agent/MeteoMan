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

---
## Round 1 (card t_3cca75f3), developer head 1acdd31

New tests appended to `tests/unit/sources/test_era5_batch_tester.py` (my own fake `cdsapi` module through the real `CdsApiClient`, not the developer's helper).

| Case | Result |
|---|---|
| R1 transport failures through the wrapper (requests ConnectionError "Max retries exceeded", ConnectTimeout, ReadTimeout, ConnectionResetError, and a ConnectionError whose text says "too large cost limit exceeded"): 3 years -> exactly 1 retrieve, no "rejected the request"/"splitting" log, `CdsRequestError` raised | PASS x5 |
| R1b real size rejection ("cost limits exceeded") through the wrapper still splits (>1 retrieve, first is the 3-year span, split logged) | PASS |
| R2 `split_csv_by_year` raises `Era5FormatError` for: too-short row, short row with valid_time in a later column, no `valid_time` column, unreadable time, `+02:00`, `-05:00`, empty text | PASS x7 |
| R2b BOM-prefixed header accepted, split by year | PASS |
| R2c no offset / `Z` / `+00:00` all assigned by UTC year | PASS |
| R2d malformed reply through `fetch_years` -> `Era5FormatError`, nothing cached | PASS |
| R3 README and OWNER_GUIDE read | PASS (see below) |

Decision on offsets: non-UTC offsets are **rejected** (clear message); UTC spellings accepted. Acceptable per the card ("assign by UTC year, or reject clearly; say which") and stated in the guide.

Docs read: README "ERA5 requests and timing" and OWNER_GUIDE now say that a job without elevation sends an extra one-year preflight request (cold job = 2 requests, 1 with `elevation_m`), that the INFO line is not shown by default, and give a `logging.basicConfig(level=INFO)` launch command, plus progress text. Consistent with the code.

Two of my first-draft assertions were wrong (not product bugs): a row `valid_time,...` with valid_time first and fewer columns is not a split error (the later parser raises `Era5FormatError` for missing columns, which I confirmed), and the split log text is "rejected the request ... splitting", not "rejected the size".

Commands: `uv run pytest -q -n 0 tests/unit/sources` -> 441 passed; `ruff check .`, `ruff format --check .`, `scripts/check_licenses.py` clean. Full suite not run locally (xdist/memory crashes in the sandbox as before); CI is the gate.
Uncovered: optional `live_check.py.txt` hardening was skipped by the developer (optional). No live CDS requests made.
