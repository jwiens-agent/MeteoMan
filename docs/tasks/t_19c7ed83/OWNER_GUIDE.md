# T36 owner guide: AC11 harness and EnergyPlus reference capture

## What changed and why
The DDY chart must match EnergyPlus hour by hour (AC11). EnergyPlus cannot run on our Macs/sandboxes, so CI runs it and we commit its answers as reference files. T36 builds that machinery; the engine that is compared against it comes in T37. Nothing user-visible changes.

- Two invented case files (`north.ddy`: 7 design days, `south.ddy`: 4 days) cover every humidity type and solar model, a heating day, a half-hour time zone, DST, a replaced pressure, and so on.
- `scripts/ddy_profile_check.py` runs them through EnergyPlus (design days only, 1 and 4 timesteps per hour) and writes 4 CSVs plus `manifest.json`.
- A new CI test checks the run is clean (0 severe/fatal), each day has 24 hourly values of 8 variables, and the committed CSVs equal the fresh results to an absolute 1e-9 (the same unit as each variable, no relative slack). The reader refuses a CSV whose hour labels are not 1..24 in order.
- `ci.yml` gets one env var, one failure-only upload step, and (round 1) an `id: tests` on the `Tests` step plus `if:` conditions so the EnergyPlus steps still run after a failed `Tests` step. A changed reference can then be downloaded from CI instead of typed by hand.

## How to look at it
- PR #56, CI run on the final head: open the `EnergyPlus check` step; find `AC11 capture: 4 EnergyPlus runs in N s` and the PASSED lines.
- Offline: `uv run pytest -q tests/unit/ddy/test_ac11_manifest.py` (expect all pass).
- Open `tests/fixtures/ddy/eplus_reference/north_ts1.csv`: hour 1..24 per day, temperatures, solar, pressure.

## Findings recorded (PR description has the run link)
- Variable names: all 8 §17.2 names exist unchanged in `eplusout.rdd` (rdd lines look like `Zone,Average,Site Outdoor Air Drybulb Temperature [C]`).
- 26.2 Linux install ships `WeatherData/*.ddy`: yes, 5 TMY3 files (San Francisco, Golden-NREL, Tampa, Chicago O'Hare, Sterling-Washington Dulles).
- Time added (historical, first run): the 4 case runs took about 1.4 s; the whole eplus pytest step was 34 s. Round-1 reviewed run: see "Round 1" below.

## Refreshing the references (verified route, round 1)
1. Change a case DDY (or the EnergyPlus version) and push. CI fails: the offline manifest check in `Tests` complains, but the EnergyPlus steps still run (they are skipped only when Lint, licence or front-end checks failed first).
2. In the failed run, download the artifact `eplus-references` (3 days retention): four CSVs and a `manifest.json` with the new sha256.
3. Copy them into `tests/fixtures/ddy/eplus_reference/`, commit, push. CI is green.
CI runs that proved this: 49484463057 (red on purpose after a comment-only edit of `north.ddy`, artifact produced), 49485487136 (green with the artifact's manifest), 49486724048 (green after reverting the demonstration). Details in TEST_HANDOFF "Round 1".

Final reviewed run (49486724048): EnergyPlus step 22 s, `AC11 capture: 4 EnergyPlus runs in 1.1 s`, 22 eplus tests passed. The 1.4 s / 34 s above are first-run figures (historical).

## Round 1 changes (architect's CHANGES)
- `ci.yml`: refresh route fixed as above. Triggers, `paths-ignore`, concurrency, 15-min timeout and the single job `ci` are unchanged.
- `read_reference_csv` checks hour labels 1..24 in order, one contiguous block per day; errors name file, day and row.
- Integrity gate: `compare_days` in `scripts/ddy_profile_check.py`, absolute 1e-9.
- README untouched (T37 owns its section).

## Files to read, in order
1. `docs/PLAN.md` §17 (method) and §20 T36.
2. `tests/fixtures/ddy/ac11/north.ddy`, `south.ddy`: the cases.
3. `scripts/ddy_profile_check.py`: model copy, run, `eplusout.sql` reader, CSV and manifest writer.
4. `tests/eplus/test_ddy_profiles_eplus.py`: the CI checks.
5. `tests/unit/ddy/test_ac11_manifest.py`: offline checks (hashes, SQL reader, reference sanity).
6. `.github/workflows/ci.yml`: env var, `id: tests`, the `if:` conditions, the upload step.
7. `tests/fixtures/ddy/eplus_reference/*`: the references.

## Limits
- The profile engine and its comparison with these references are T37; the `ddy_profile_check.py <file.ddy>` deviation check exits 2 until then.
- The history-DDY and WeatherData DDYs are only listed, not yet run through the profile check.
- Everything EnergyPlus-side was verified in CI only; on this sandbox the full suite is killed by memory pressure (other jobs), so I ran it per folder.
