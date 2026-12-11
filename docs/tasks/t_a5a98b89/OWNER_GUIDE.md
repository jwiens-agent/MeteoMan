# T32 — Enforce the licensing decision (owner guide, round 1)

## What changed and why
You decided on 2026-12-09 (DATA_LICENSING §8 row 1) to use option (b), and on 2026-12-10 that (b) means a **whole-station switch** (§6.2). Round 0 had built a per-value filter, which gave files that mixed sources. Round 1 replaces it.

- **US station:** used exactly as before.
- **Non-US station, every value in the delivered period has an open-access or CC BY code:** station mode, as before. The CC BY providers are named with the licence name, its URI and a statement that the data were modified (CC BY 4.0 §3(a)).
- **Non-US station, at least one value in the delivered period has any other code (restricted, unknown, or no code):** the whole run switches to reanalysis mode (ERA5 and NASA POWER). This is the same path as choosing reanalysis at the station's coordinates. No station value is used, so no file mixes the two. The report says so: warning `LICENCE_SWITCHED_TO_REANALYSIS`, a "Data licensing" section, and the hours per variable that caused the switch.
- **No ERA5 key:** the usual "ERA5 needs Copernicus CDS credentials" error, with a licensing reason added after the standard message.
- **Source 357** (CC-BY-NC) is not used anywhere. At a US station the value is dropped and handled as a gap (interpolated, filled from ERA5, or set to 0 for precipitation), and the run stays in station mode (warning `LICENCE_SOURCE_357_DROPPED`).
- A variable with values but no `<var>_source_code` column counts as unknown, which is restricted.
- (Cleanup 8: superseded for v1 by `non_us_station_mode = false`; the rules here apply again when it is set to `true`.)
- US territories (RQ, GQ, VQ) stay non-US via `us_station_prefixes` in the TOML, until NCEI replies.
- Only the delivered period is checked, in local standard time, once per hour and variable. A restricted value in the margin year or outside the requested days does not trigger a switch. The values are still removed from the history so they cannot reach the ground-temperature calculation.
- Rules are in `src/meteoman/data/restrictions.toml`; edit it if NCEI relaxes a rule.

**Effect to expect:** before 2026 most non-US station-years carry Res. 40 codes (220–223), so most non-US station runs for those years will now switch to reanalysis.

## What a user sees
- Non-US station in the list: "(may switch to reanalysis: licensing)". After picking it, a notice explains the rule and names the seven CC BY providers (88, 158, 253, 272, 297, 331, 332).
- Report: for a switched run, "Data licensing" says the station was switched to reanalysis because of licensing, with the hours per variable. The report mode is `reanalysis` and no GHCNh source is listed. For a non-US run that kept station mode, it says so and lists the CC BY notices.

## Manual checks
1. `uv run pytest tests/unit/stations/test_restrictions.py -q` → 36 passed.
2. Start the app with fake sources, search "Adelaide". Expected: the "(may switch to reanalysis: licensing)" tag; after picking it, the notice with the provider names. A Chicago station shows neither.
3. Run an AMY for Chicago. Expected: no licensing section.
4. In `tests/unit/stations/test_restrictions.py`, `test_february_amy_counts_only_the_delivered_period_once_per_hour` shows the switched report: mode `reanalysis`, 672 hours for `dry_bulb_c` (28 days × 24) and no more.
5. Edit `restrictions.toml`, move code 220 into `open_access`: the same run stays in station mode (test `test_toml_edit_changes_behaviour_without_code`).

## Files to read, in order
1. `src/meteoman/stations/restrictions.py` – `check_period` (the licence check) and `remove_restricted`.
2. `src/meteoman/pipeline/history.py` – check first, then `_switch_to_reanalysis`; the module docstring has the order.
3. `src/meteoman/products/{amy,tmy,ddy}.py` – take the mode from the history, so the report shows `reanalysis`.
4. `src/meteoman/report/{model,codes,attribution,markdown}.py`, `products/common.py` – section, warnings, CC BY notices.
5. `src/meteoman/api/{app,schemas}.py` – `licence_hint`, and the CC BY provider list in `/api/config`.
6. `frontend/src/features/{location,job}/` – the notice and the report section.
7. `tests/unit/stations/test_restrictions.py` – the tests.

## Known limits
- The check looks at each variable's own code column. A single restricted wind value in the period switches the run.
- A US station is recognised by its ID prefix only.
- `licence_hint` is a hint for every non-US station, even one whose values are all open-access.
- Round 0's tester file `tests/unit/test_restrictions_tester.py` tested the removed per-value behaviour and is deleted; the tester writes the new cases.
- `frontend/e2e` was not changed. The wheel packaging of `restrictions.toml` was not tested (`pyproject.toml` is off limits).
