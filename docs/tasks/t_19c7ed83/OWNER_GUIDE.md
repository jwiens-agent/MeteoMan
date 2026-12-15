# T36 owner guide: AC11 harness and EnergyPlus reference capture

## What changed and why
The DDY chart must match EnergyPlus hour by hour (AC11). EnergyPlus cannot run on our Macs/sandboxes, so CI runs it and we commit its answers as reference files. T36 builds that machinery; the engine that is compared against it comes in T37. Nothing user-visible changes.

- Two invented case files (`north.ddy`: 7 design days, `south.ddy`: 4 days) cover every humidity type and solar model, a heating day, a half-hour time zone, DST, a replaced pressure, and so on.
- `scripts/ddy_profile_check.py` runs them through EnergyPlus (design days only, 1 and 4 timesteps per hour) and writes 4 CSVs plus `manifest.json`.
- A new CI test checks the run is clean (0 severe/fatal), each day has 24 hourly values of 8 variables, and the committed CSVs equal the fresh results to 1e-9.
- `ci.yml` gets one env var and one failure-only upload step, so a changed reference can be downloaded from CI instead of typed by hand.

## How to look at it
- PR #56, CI run on the final head: open the `EnergyPlus check` step; find `AC11 capture: 4 EnergyPlus runs in N s` and the PASSED lines.
- Offline: `uv run pytest -q tests/unit/ddy/test_ac11_manifest.py` (expect all pass).
- Open `tests/fixtures/ddy/eplus_reference/north_ts1.csv`: hour 1..24 per day, temperatures, solar, pressure.

## Findings recorded (PR description has the run link)
- Variable names: all 8 §17.2 names exist unchanged in `eplusout.rdd` (rdd lines look like `Zone,Average,Site Outdoor Air Drybulb Temperature [C]`).
- 26.2 Linux install ships `WeatherData/*.ddy`: yes, 5 TMY3 files (San Francisco, Golden-NREL, Tampa, Chicago O'Hare, Sterling-Washington Dulles).
- Time added: the 4 case runs take about 1.4 s; the whole eplus pytest step was 34 s on the first run, well under the 60 s target.

## Files to read, in order
1. `docs/PLAN.md` §17 (method) and §20 T36.
2. `tests/fixtures/ddy/ac11/north.ddy`, `south.ddy`: the cases.
3. `scripts/ddy_profile_check.py`: model copy, run, `eplusout.sql` reader, CSV and manifest writer.
4. `tests/eplus/test_ddy_profiles_eplus.py`: the CI checks.
5. `tests/unit/ddy/test_ac11_manifest.py`: offline checks (hashes, SQL reader, reference sanity).
6. `.github/workflows/ci.yml`: the 11 added lines.
7. `tests/fixtures/ddy/eplus_reference/*`: the references.

## Limits
- The profile engine and its comparison with these references are T37; the `ddy_profile_check.py <file.ddy>` deviation check exits 2 until then.
- The history-DDY and WeatherData DDYs are only listed, not yet run through the profile check.
- Everything EnergyPlus-side was verified in CI only; on this sandbox the full suite is killed by memory pressure (other jobs), so I ran it per folder.
