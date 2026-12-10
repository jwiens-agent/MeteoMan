# T32 — Enforce the licensing decision (owner guide)

## What changed and why
You decided on 2026-12-09 (DATA_LICENSING §8) to use option 1(b). This card makes the program follow it.

- **US station:** used exactly as before.
- **Non-US station:** a value is kept only if its GHCNh source code is open-access or CC BY. Any other value is dropped and filled from ERA5, the same way a gap is.
- **Source 357** (CC-BY-NC, University of Bern) is dropped everywhere, US stations included.
- The code lists are in `src/meteoman/data/restrictions.toml`, with the DATA_LICENSING section for each list. If NCEI's written reply relaxes a rule, edit the TOML. No code change is needed.
- The filter works on each value's own `<var>_source_code` column, not on a mark on the station.

## What a user sees
**US station (e.g. Chicago O'Hare, USW00094846).** Nothing new. The station list has no licensing hint and the report has no licensing section. The one exception is source 357: if any value comes from it, that value is replaced, and a "Data licensing" section and a warning appear.

**Non-US station (e.g. Adelaide, Madrid).**
- The station list says "(partly reanalysis: licensing)". After you pick the station, a notice explains that only open-access and CC BY observations are used and the rest comes from ERA5.
- The report has a "Data licensing" section with the number of replaced values per variable. Those values are counted as "restricted" or as "source 357".
- The warning `LICENCE_VALUES_REPLACED` appears.
- The seven CC BY providers (88, 158, 253, 272, 297, 331, 332) are named in the report, the EPW COMMENTS and the UI.

If a non-US station has restricted values and there is no `CDSAPI_KEY`, the existing T18 rules apply: a long gap in a core variable stops the job with the usual "reanalysis key missing" error. Short gaps are interpolated. I added no new failure mode.

## Manual checks
1. Run `uv run pytest tests/unit/stations/test_restrictions.py -q`. Expected: all pass.
2. Start the app with the fake sources and open the station search. Expected: a Spain/Australia station shows "(partly reanalysis: licensing)" and a US station doesn't.
3. Run an AMY job for a non-US fake station. Expected: the report shows a "Data licensing" section, the warning appears, and the EPW header COMMENTS names the CC BY providers.
4. Open `restrictions.toml`, add a code from `restricted` to `open_access`, and run the job again. Expected: fewer replaced values, with no code change.

## Files to read, in order
1. `src/meteoman/data/restrictions.toml` – the rules and the code lists.
2. `src/meteoman/stations/restrictions.py` – loads the rules and filters the values.
3. `src/meteoman/pipeline/history.py` – the single call that applies the filter, before the gap-filling.
4. `src/meteoman/report/{model,codes,attribution,build,markdown}.py` and `products/common.py` – the report section, the warning and the CC BY attribution.
5. `src/meteoman/api/{app,schemas}.py` – the `licence_hint` on stations.
6. `frontend/src/features/{location,job}/` – the notice and the report section.
7. `tests/unit/stations/test_restrictions.py` – the tests.

## Known limits
- A US station is recognised by its station-ID prefix (`us_station_prefixes` in the TOML). I did not check unusual IDs.
- A code that is in no list, or a value with no code, is treated as restricted at a non-US station (`unknown_code = "restricted"`).
- `licence_hint` is only a hint: it is set for every non-US station, even one whose values are all open-access.
- The Playwright e2e suite was not touched (T30 owns it).
- The wheel-packaging check of `restrictions.toml` was not tested; `pyproject.toml` is off limits to this card.
