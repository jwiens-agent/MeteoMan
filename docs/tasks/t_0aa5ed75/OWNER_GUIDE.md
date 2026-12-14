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
Use a scratch cache folder so your real cache stays as it is:
```bash
mkdir -p /tmp/owner-era5 && export METEOMAN_DATA_DIR=/tmp/owner-era5
export CDSAPI_KEY=...            # your key, not written anywhere
uv run python -m meteoman serve  # http://127.0.0.1:8000
```
1. **First run.** Start a reanalysis job for Frankfurt for about 3 years. In the server log look for
   `ERA5 request: dataset=... dates=2019-01-01/2021-12-31 (3 year(s))`. There is **one** line. In the
   job page the status text reads `fetch: waiting for the CDS to deliver ERA5 2019-2021`; the bar moves
   to about half of the fetch step when the request goes out and to the end when it returns.
   Old behaviour (main): three `ERA5 request` lines, one per year, each with its own wait.
2. **Cached run.** Start the same job again. There is **no** `ERA5 request` line and the fetch step
   finishes at once. The files are in `/tmp/owner-era5/cache/era5/<lat,lon>/<year>.gz` plus `<year>.json`,
   one pair per year.
3. **Partly cached.** Ask for one more year at the front, for example 2018–2021. Only one request, for
   `2018-01-01/2018-12-31`, is sent.
4. **Count the jobs** (old vs new): `grep -c "ERA5 request" <server log>` after a cold 15-year job:
   old = 15, new = 1 (2 if a gap of cached years splits the range).
5. **Too-large split** cannot be provoked on purpose with the real CDS. It is covered by the offline tests
   (`test_too_large_error_splits_in_half_down_to_what_fits`); in the log it shows as `splitting into`.

## Files worth reading, in order
1. `src/meteoman/sources/era5.py`: `fetch_years`, `_fetch_run` (one request, split on size errors, write the per-year cache), `split_csv_by_year`, `is_size_error`.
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
