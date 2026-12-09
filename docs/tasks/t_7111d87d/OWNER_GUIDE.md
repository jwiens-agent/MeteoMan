# T19 Report model and renderers: owner guide

## What changed and why
MeteoMan now has a report: one data model (`Report`, `schema_version: 1`) that records where the data came from, how it was cleaned and filled, which months were excluded, what the outputs are (with SHA-256) and which warnings apply. It renders two ways: JSON (what the UI will read) and Markdown (what a person reads). The attribution texts for GHCNh, ERA5, NASA POWER, timezonefinder and OpenStreetMap live in one table (`attribution.py`), so both renderings carry the same wording and a later change touches one file. No other module calls the report yet; products (T20+) will.

## Run it
```
cd /Users/jwiens/hermes-workspace/repos/MeteoMan/.worktrees/t_7111d87d
uv sync --locked
uv run pytest tests/unit/report -q
```
To see a rendered report: open `tests/fixtures/report/example_report.md` (the sample, committed). Its JSON twin is `example_report.json`.

## Manual checks
1. Run `uv run pytest tests/unit/report -q`. Expect all tests pass.
2. Open `example_report.md`. Expect sections: Site, Request, Warnings, Data sources and attribution (five sources), Quality control, Gap filling, Excluded months, Solar radiation, TMY, Design days, Output files, Software.
3. Find the ERA5 line: "Contains modified Copernicus Climate Change Service information 2008–2022" and DOI 10.24381/1cf1ad76. Find the POWER sentences and the ODbL / OpenStreetMap lines. The ERA5, POWER and OpenStreetMap texts and the GHCNh citation are quoted from `docs/DATA_LICENSING.md`. The GHCNh and timezonefinder notices and the licence labels (for example "CC0-1.0 (NOAA waiver)") are composed, and show no internal document references.
4. Change one field name in `src/meteoman/report/model.py` (for example `elevation_m`) and rerun the tests. Expect `test_schema_snapshot` to fail. Revert with `git checkout src/meteoman/report/model.py`.
5. Warning codes: `src/meteoman/report/codes.py`. Two are emitted on main today (`FILL_UNCORRECTED_REANALYSIS`, `MONTH_EXCLUDED`, both in `preprocess/fill.py`). Four more are named in the plan but not emitted yet (`REANALYSIS_SMOOTHS_EXTREMES`, `SOLAR_FALLBACK_ERA5`, `FEW_YEARS`, `TYPICAL_YEAR_INPUT`); they have messages ready and an empty `emitted_by`.

## Excerpt of the sample report
```
## Warnings
- **MONTH_EXCLUDED**: 2012-10: 25.3% of core hours not observed
  - A calendar month had too large a share of non-observed hours ...

## Data sources and attribution
### ERA5 hourly time-series data on single levels (Copernicus Climate Change Service)
- Licence: CC-BY (CDS catalogue); Licence to use Copernicus Products
- Attribution: Contains modified Copernicus Climate Change Service information 2008–2022
- Citation: Hersbach et al., 2023. ERA5 hourly time-series data on single levels from 1940 to present. ... doi:10.24381/1cf1ad76
```
Full text: `tests/fixtures/report/example_report.md`.

## Files worth reading, in order
1. `src/meteoman/report/model.py`: the `Report` model and `render_json`.
2. `src/meteoman/report/attribution.py`: the source texts, one entry each; `todo` fields point at open `DATA_LICENSING.md` §8 items.
3. `src/meteoman/report/codes.py`: warning codes with human messages.
4. `src/meteoman/report/build.py`: `source_info()` builds a source entry from the table and fills the year, date and version.
5. `src/meteoman/report/markdown.py`: the Markdown renderer.
6. `schemas/report.schema.json`: the committed JSON schema snapshot.
7. `tests/unit/report/test_report.py` and `tests/fixtures/report/`: tests and golden files.

## Known limits
- The wording is only what `DATA_LICENSING.md` states. Open items (non-US / Res. 40 GHCNh data, source 357, legal review, ERA5 Citation tab, ODbL data in a public image) are marked `todo` and are not resolved here.
- The ERA5 notice uses a year range ("2008–2022") where the licence text shows a single [Year]; the licence accepts a "similar notice", but this is not legal advice.
- If the year, POWER version or access date is not supplied, the text keeps a visible placeholder ("[Year]", "2.x.x", "YYYY/MM/DD").
- Nothing builds a report from real pipeline data yet; the example is hand-made. Unknown warning codes still render, with a generic message; a test checks that codes emitted under `src/` are all known.
- `docs/PLAN.md` is not edited.
