# TEST_HANDOFF: ERA5 one CDS request per job (t_0aa5ed75)

Branch `perf/era5-batch` (worktree branch `wt/t_0aa5ed75`), from main 2077edf.

## What changed
- `Era5Adapter.fetch_years(site, years, variables, progress=None)` (new, `src/meteoman/sources/era5.py`):
  cache lookup per year → contiguous runs of missing years → one `retrieve` per run (end clamped
  to `latest_available_date`) → CSV split by UTC year (`split_csv_by_year`, lines kept verbatim) →
  per-year `SourceData` and per-year cache entries. `fetch_year` is untouched.
- Too-large / cost / limit CDS error (`is_size_error`) → run split in half, retried, logged
  (`splitting into …`), down to single years; a single year that still fails is raised. Other errors
  (licence, rate limit) are raised at once.
- `history.py::_fetch_years` uses `fetch_years` when the adapter has it (only ERA5 does). GHCNh, POWER
  and the fakes keep the per-year loop.
- Progress (my choice): coarse. A request in flight counts half of its years and the stage text is
  `fetch: waiting for the CDS to deliver ERA5 2011-2025`; it jumps to the full share when the reply arrives.
- Sidecar `request` of a batched entry is the request really sent (e.g. `2019-01-01/2021-12-31`);
  all other fields, key set and `end` are the per-year ones.

## Setup (exactly as typed)
```bash
cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/t_0aa5ed75   # or your checkout of perf/era5-batch
mkdir -p ~/scratch/<your-card-id>/tmp && export TMPDIR=~/scratch/<your-card-id>/tmp
uv sync
```

## Full suite
```bash
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py
uv run pytest -n 4 --dist loadfile -q
```
Expected: 2972 passed, 11 skipped (2945 before this card + 27 new). Note: with `-n auto` on the
developer's many-core Docker sandbox, xdist crashed (`INTERNALERROR … KeyError: WorkerController`), and once with `-n 4` a
worker died on `tests/unit/epw/test_reader.py::test_full_year_round_trip_exact[2024-8784]`; that test passes
alone and is unrelated (sandbox, not code). Use `-n 4` or fewer workers if you see this.
Offline: the new tests use a fake client; none touches the network.

## Test cases (all offline, `tests/unit/sources/test_era5_batch.py` unless noted)
| # | Test | Input → expected | Criterion |
|---|---|---|---|
| 1 | `test_15_uncached_years_make_one_request` | years 2011–2025, empty cache → exactly 1 retrieve, date `2011-01-01/2025-12-31`, 15 cache entries | 15 years → 1 call |
| 2 | `test_cached_years_split_the_runs` | 2011–2013 and 2017 cached → exactly 2 calls: `2014-01-01/2016-12-31`, `2018-01-01/2025-12-31` | cached years split runs |
| 3 | `test_too_large_error_splits_in_half_down_to_what_fits` | max 2 years per request, 5 years → 5 calls (5 rejected, 2 ok, 3 rejected, 1, 2), 2 `splitting` log lines, 5 correct per-year entries | split then success |
| 4 | `test_split_ends_with_single_year_error_and_never_loops` | every request "too large" → 3 calls then `CdsRequestError` | never loops |
| 5 | `test_batched_entries_are_read_back_by_fetch_year` | after `fetch_years`, `fetch_year` = cache hit, identical frame, no new call | batched → `fetch_year` |
| 6 | `test_per_year_entries_are_read_by_fetch_years` | `fetch_year(2021)` then `fetch_years([2021,2022])` → only 2022 requested | `fetch_year` → batched |
| 7 | `test_batched_values_equal_the_per_year_path` | same data via both paths, `check_exact=True` | identical values |
| 8 | `test_batched_payload_is_the_one_year_csv_text` | cached 2022 text == the one-year CSV text | split is verbatim |
| 9 | `test_year_spanning_the_latency_is_clamped_and_not_kept_forever` | now 2026-03-10: request `2025-01-01/2026-03-03`; sidecar `end` 2026-03-03; a day later only 2026 is fetched again | R2 clamp as before |
| 10 | `test_fully_unpublished_year_is_empty_sends_nothing_and_is_not_cached` | now 2026-01-03: 2026 empty, not cached, no call when only 2026 | unpublished years |
| 11 | `test_sidecars_have_the_per_year_shape_and_no_credentials` | same key set as a per-year sidecar; dummy key never in files | sidecar shape, no key |
| 12 | `test_other_error_is_raised_without_splitting`, size-error wording tests | licence/rate-limit errors are not split | split only on size errors |
| 13 | `test_year_missing_in_the_reply_raises_but_keeps_the_good_years` | reply lacks 2021 → `Era5FormatError`, 2020 and 2022 cached, 2021 not | no empty entries |
| 14 | `test_progress_reports_half_credit_while_waiting_then_full` | events `(1.0,4,None)`, then half credit with note, last `(4.0,4,None)` | progress moves |
| 15 | `tests/unit/pipeline/test_history_era5_batch.py::test_multi_year_reanalysis_job_makes_one_cds_request_then_none` | 3-year reanalysis job → 1 request; progress stage `fetch: waiting for the CDS…`, monotonic; second job 0 requests | history uses the batch |
| 16 | `…::test_registry_without_batch_method_still_goes_year_by_year` | fake reanalysis (no `fetch_years`) works as before | GHCNh/POWER/fakes unchanged |

Existing history, product and ERA5 tests pass unchanged (no existing test file was edited).

## Edge cases to try
- Years given unsorted or twice → handled (sorted, de-duplicated).
- Year < 1940 or > this year, or an unknown variable → `ValueError` before any request.
- `fetch_years([])` returns `{}`.

## Live check (developer, 2026-12-14, one request)
Script: 3 years 2019–2021, Frankfurt airport point (+50.03,+8.54), real key from the environment, cache written to
`/Volumes/Samsung USB/hermes/data/MeteoMan/cache-batchcheck/` (not the main cache).
- CDS accepted the multi-year single-point request on `reanalysis-era5-single-levels-timeseries`:
  **1 retrieve call, `2019-01-01/2021-12-31`, wall time 83.9 s** (83.2 s inside `retrieve`). The queue time is not visible
  (cdsapi runs quiet); queue + processing + download together were 83 s.
- Compared with the per-year entries already in `…/MeteoMan/cache/era5/+50.03,+8.54/` (2019, 2020, 2021):
  frames identical with `check_exact=True` (8760, 8784, 8760 rows), elevation estimates identical (207.6, 207.5, 207.4),
  and the unzipped cached CSV bytes of all three years are byte-identical to the per-year ones.
- Sidecar keys equal to the per-year sidecar (`dataset end grid_lat grid_lon request retrieved_utc sha256 size_bytes url`).
  The CDS key does not appear in the log or any sidecar.
Re-run (optional): the key must be in your environment, never printed:
Copy `docs/tasks/t_0aa5ed75/live_check.py.txt` to a `.py` file in your scratch folder, change `YEARS` and the target folder, and run it with `uv run python <file>`. The log of my run is `live_check.log` in the same folder.

## Round 1 (fix round, card t_3cca75f3)
Setup: `git fetch origin && git checkout perf/era5-batch && git pull --ff-only origin perf/era5-batch`; set `TMPDIR` under your scratch folder.
All new tests are in `tests/unit/sources/test_era5_batch.py`; run `uv run pytest -q tests/unit/sources/test_era5_batch.py` (expect 43 passed, 0 failed).

| # | Test | Input | Expected | Criterion |
|---|------|-------|----------|-----------|
| R1 | `test_connection_failure_through_the_real_wrapper_is_one_retrieve_and_no_split` | real `CdsApiClient`, fake `cdsapi` raising `requests.exceptions.ConnectionError("...Max retries exceeded with url...")`, years 2019-2021 | `CdsTransportError` raised, exactly 1 retrieve (`2019-01-01/2021-12-31`), no `splitting` log | change 1 |
| R2 | `test_size_rejection_through_the_real_wrapper_still_splits` | same wrapper, fake raises `Exception("the request is too large...")` | splits: calls `2019-2021`, then `2019` only; `splitting` logged | change 1 (positive case) |
| R3 | `test_loose_wording_is_not_a_size_error` | "Max retries exceeded", "exceeds", "over the limit", and a `CdsTransportError` containing "too large" | `is_size_error` is False | change 1 |
| R4 | `test_malformed_csv_raises_era5_format_error`, `test_short_row_after_a_header_with_valid_time_in_column_two` | short row, no `valid_time`, bad time text, `+02:00` and `-05:00` offsets | `Era5FormatError`, never `IndexError` | change 2 |
| R5 | `test_bom_header_is_accepted_and_the_piece_parses` | CSV starting with a BOM | split by year; each piece parses with `parse_csv` | change 2 |
| R6 | `test_utc_spellings_are_routed_by_year`, `test_offset_timestamp_is_refused_through_fetch_years` | no offset, `Z`, `+00:00`; and a whole reply with `+02:00` | first three go to 2021; the last raises `Era5FormatError` ("non-UTC offset") and caches nothing | change 2 (decision: reject non-UTC offsets, not convert) |

`CdsTransportError` and `is_size_error` are in `meteoman.sources.era5`. Docs to read: `OWNER_GUIDE.md` ("How to see the difference") and `README.md` ("ERA5 requests and timing"). They must say that a job without elevation sends one extra preflight request, and how to make the INFO lines show (start the server through `logging.basicConfig(level=logging.INFO)`).
Full suite: `uv run pytest -n auto --dist loadfile` (CI is the gate; the pass count is in the card summary).
