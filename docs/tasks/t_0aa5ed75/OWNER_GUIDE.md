# Owner guide: ERA5 one CDS request per job (t_0aa5ed75)

## What changed and why
Before, a job for several years sent one CDS request per year that was not yet cached. CDS runs
them one after another, so every year stood in the CDS queue on its own. Now a job sends **one
request per run of consecutive missing years** (usually one for the whole job). The answer is
cut into the same per-year cache files as before, so the cache did not change: old entries are
used by the new code and new entries by the old code. If CDS says a request is too large, the code
splits it in half and tries again (down to single years, and it stops if one year still fails).
Dates after "today minus 7 days" are never requested, as before; the partial current year is
handled exactly as before.

I tested it live once: 3 years for Frankfurt (2019–2021) went out as **one** request and came back in
83.9 s. The data is byte-for-byte what the three one-year requests had saved earlier.

## How to see the difference
**Two things to know first.**
- The batching applies to the *history* fetch. If your job gives no elevation, MeteoMan first sends a
  separate one-year request for the first requested year to estimate the elevation (the "preflight"). That year is then cached,
  so a cold job without elevation is **two** requests (first year, then the rest in one). **Give an elevation in the
  job** (for Frankfurt: 112 m) and a cold job is exactly **one** request.
- The `ERA5 request: ...` line is an INFO log, and `meteoman serve` does not print it. Jobs run in
  *spawned* worker processes, so a `logging.basicConfig` typed into `python -c` only reaches the parent
  and the workers stay silent. Use the launcher file `docs/tasks/t_0aa5ed75/serve_with_era5_log.py`: it sets
  up logging at the top of the file, so every worker that re-imports it gets the same set-up.

**Start the server** (from the repository root; it keeps running, so use a second shell for the `curl` commands):
```bash
unset METEOMAN_CACHE_DIR METEOMAN_JOBS_DIR            # no overrides: the cache lives under the data dir
mkdir -p "/Volumes/Samsung USB/hermes/data/MeteoMan/owner-era5-new"   # a cold, empty folder for the branch run
export METEOMAN_DATA_DIR="/Volumes/Samsung USB/hermes/data/MeteoMan/owner-era5-new"
export CDSAPI_KEY=...                                 # your key, not written anywhere
uv run python docs/tasks/t_0aa5ed75/serve_with_era5_log.py
```
Use a **different** empty folder for the same job on `main` (for example `owner-era5-main`), otherwise the second
run finds the first run's cache. Without a key, add `export ERA5_OFFLINE_FAKE=1` before the last line: every ERA5
request is then answered by a built-in fake and logged as `FAKE CDS retrieve: <dates>` (no CDS key and no CDS request; this is how it was tested). The job still fetches solar data from NASA POWER over the
internet, so the demo needs a network connection either way, and the server log then also shows `POWER request` lines.

**Send a job.** The web page cannot send `elevation_m`, so use `curl` (the server is on port 8000):
```bash
curl -s -X POST localhost:8000/api/jobs -H 'Content-Type: application/json' \
  -d '{"product":"tmy","mode":"reanalysis","location":{"lat":50.03,"lon":8.54,"elevation_m":112},"period":{"start_year":2019,"end_year":2021}}'
```
It answers `{"job_id":"..."}`. Poll `curl -s localhost:8000/api/jobs/<job_id>` until `"state":"succeeded"`.
The counts below (1 request with elevation, 2 without) hold for a **cold, unsplit** run: an empty cache and no
too-large rejection from the CDS.

1. **First run, branch.** Start a reanalysis job for Frankfurt (lat 50.03, lon 8.54, **elevation 112**), years 2019-2021.
   In the server's output you see one line `ERA5 request: dataset=... dates=2019-01-01/2021-12-31 (3 year(s))` (with the fake also `FAKE CDS retrieve: 2019-01-01/2021-12-31`). The job page shows
   `fetch: waiting for the CDS to deliver ERA5 2019-2021`; the bar moves to about half of the fetch step when the request goes out and to the end when it returns.
   Without `elevation_m` (and a new point, e.g. lat 48.14, lon 11.58) you see first a one-year line (`dates=2019-01-01/2019-12-31`), then `2020-01-01/2021-12-31`.
   Before this change the same job sent three requests, one per year, each with its own wait (not re-run here).
2. **Cached run.** Send the same `curl` again. No `ERA5 request` line, and the fetch step finishes at once.
3. **Partly cached.** Send the same `curl` with `"start_year":2018`. One request, for `2018-01-01/2018-12-31`.
4. **Count without any log.** `ls $METEOMAN_DATA_DIR/cache/era5/*/` after the first run shows one `<year>.gz` and `<year>.json` per year
   (2019, 2020, 2021). The number of requests is not in the files; the log line or the progress text is the evidence.
   For a cold 15-year job with elevation: old = 15 requests, new = 1 (2 if a gap of cached years splits the range).
5. **Too-large split** cannot be provoked on purpose with the real CDS. The offline tests cover it
   (`test_too_large_error_splits_in_half_down_to_what_fits`); in the log it shows as `splitting into`.
   A broken connection is **not** a size problem: it fails the way it did before, with no extra requests and no `splitting` line.

## Round 1 changes (after review)
- A connection failure or timeout is no longer mistaken for "too large": it makes no extra requests and no split. Only wording like
  "too large", "cost" or "limit(s) exceeded" from the CDS splits the request.
- A damaged CDS file (a short row, no `valid_time` column, an unreadable time) now gives a clear `Era5FormatError`, not a crash.
  A file that starts with a BOM is accepted. A time with an offset other than UTC (`+02:00`) is **rejected** with a clear message
  (the choice: refuse, not convert); `Z` and `+00:00` are fine.

## Files worth reading, in order
1. `src/meteoman/sources/era5.py`: `fetch_years`, `_fetch_run` (one request, split on size errors, write the per-year cache), `split_csv_by_year`, `is_size_error`, `CdsTransportError`.
2. `src/meteoman/pipeline/history.py`: `_fetch_years` has a new branch for adapters with `fetch_years` (only ERA5).
3. `tests/unit/sources/test_era5_batch.py` and `tests/unit/pipeline/test_history_era5_batch.py`: the cases above.
4. `tests/support/era5_fake.py`: a fake CDS client used by those tests.
5. `README.md`: new section "ERA5 requests and timing".

## Known limits
- While one batched request waits at CDS, the bar sits at the half-way point of the share; it cannot show
  the CDS queue position (cdsapi is run quiet).
- The sidecar's `request` field of a batched entry shows the whole batched date range (the truth), while a per-year
  entry shows its own year. Nothing reads that field for decisions.
- A very long run (the whole 1940–today) may be refused as too large by CDS; the split then costs a few
  extra requests. I did not test that against the real CDS.
- `products/common.py` still calls `fetch_year` for single years (pressure check); unchanged.
- One unrelated EPW reader test crashed a worker once on the developer sandbox and passed when rerun; CI is the check.

## Round 2 changes (after the second review)
- Only a *rejection by the CDS* splits a request. Every connection, timeout, chunked-transfer, decoding or local file error
  (`OSError` except an HTTP error status) is a transport error: one request, no split, however its text reads.
- A damaged CDS reply is never cached and always raises `Era5FormatError`: a row with the wrong number of fields (for
  example a truncated last row), an empty or non-numeric value, a non-finite coordinate, a date that does not exist
  (`2021-02-30`), bad UTF-8 or a broken zip. Times with and without `Z` may be mixed in one year.
- The demo above now works as written: it was run against a local server with the offline fake (output in `TEST_HANDOFF.md`).
