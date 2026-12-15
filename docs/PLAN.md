# PLAN: MeteoMan v1

Status: revision 1 (2026-12-09), for owner approval. Revision 0 was approved with PR #3.
Requirements live in [SPEC.md](../SPEC.md) (main, commit e9e983d; D5 enthalpy-day encoding as amended by PR #25, owner option A 2026-12-09; PR #25 is open and should merge before or with this revision). This plan says how they get built.
If this plan and SPEC.md disagree, SPEC.md wins and the plan has a defect.

Revision 1 adds the plan notes the architect recorded while T1–T9, T14–T17, T19, T21, T23, T25 and T31 were merged (PRs #4–#24). It changes no merged code. §10 lists each change and its source PR.

Contents:
1. Architecture (components, data flow, interfaces, decisions)
2. Data sources: access decisions (including ERA5 CDS API vs cloud copy)
3. Algorithms pinned down by this plan (time, QC, fill, TMY, design days)
4. Configuration, storage and the external drive
5. Dependencies and licences
6. Testing strategy (offline fixtures, live tests, EnergyPlus check)
7. Risks and open questions for the owner
8. Task list (T1–T34), schedule and parallel lanes
9. Release gate
10. Revision 1 change log

Part II, v1.1 DDY viewer (SPEC §10), added 2026-12-14 for owner approval. It leaves the text of Part I unchanged.

11. Scope and owner choices
12. Architecture (components, data flow, interfaces, decisions)
13. Profile rules (the EnergyPlus design-day model, with citations)
14. Parameter table, V3 order and the "annual" rule
15. API
16. Front end
17. AC11 verification against EnergyPlus
18. Fixtures and licences
19. Risks and open questions
20. Task list (T35–T42) and schedule

---

## 1. Architecture

```
 Browser ── React/TS app (frontend/) ── fetch JSON ──┐
                                                     ▼
                         FastAPI app (meteoman.api) ─────────── static files (frontend/dist)
                          │ stations   │ jobs/uploads/downloads
                          ▼            ▼
              StationCatalog      JobStore (SQLite) + JobRunner (worker pool)
              (GHCNh list +              │ runs one product pipeline per job
               inventory, tz)            ▼
                          products: AMY │ TMY │ DDY (history) │ DDY (upload)
                                         │            │                │
                                         ▼            │                ▼
                              HistoryPipeline ◄───────┘         EpwReader + typical-year check
     acquire → regularise → to LST grid → QC → fill → derive         │
        │                                                             ▼
        ▼                                                    design.stats → design.days
  SourceRegistry ── SourceAdapter (one interface)                     │
     ├─ GhcnhAdapter        (station obs, NOAA NCEI)                  ▼
     ├─ Era5Adapter         (reanalysis, CDS API)            DdyWriter (SizingPeriod:DesignDay)
     ├─ PowerAdapter        (solar, NASA POWER)
     └─ Fake*Adapters       (fixtures; tests and demo mode)
        all use RawCache (METEOMAN_DATA_DIR/cache) and an injected HTTP transport

  EpwWriter / DdyWriter / ReportBuilder (JSON + Markdown) / design-stats CSV → job output dir → zip
```

### Components

| Package (under `src/meteoman/`) | Owns | Imports allowed |
|---|---|---|
| `core` | Canonical variables and units, `Site`, `HourlyData` (values + flags + provenance), `Flag` enum, errors, settings (`config.py`), `RawCache`. | stdlib, numpy, pandas |
| `psychro` | ASHRAE Fundamentals psychrometrics (pure, vectorised). | numpy |
| `timegrid` | LST hour-ending grid, UTC conversions, fractional offsets, interval-mean shifts. | numpy, pandas |
| `solar` | pvlib wrappers: solar position at interval midpoints, extraterrestrial, clear sky, decomposition, closure, illuminance; horizontal IR; sky-cover conversions. | numpy, pandas, pvlib |
| `stations` | Station catalog (GHCNh station list + inventory), search, nearby, completeness, time-zone lookup. | core, httpx, timezonefinder |
| `sources` | `SourceAdapter` protocol, `SourceRegistry`, GHCNh / ERA5 / POWER adapters, fakes. | core, timegrid, httpx, cdsapi |
| `preprocess` | Regularisation (P2), QC (P4), gap fill (P5), derived quantities and ground temperatures (P6, P7). | core, psychro, solar, timegrid |
| `pipeline` | `build_history()` orchestration; `ProgressFn`. | everything above |
| `epw` | EPW data model, writer, reader, validation, typical-year detection. | core, psychro |
| `ddy` | Design-day model and IDF-text writer. | core |
| `tmy` | `TypicalYearMethod` interface, TMY3 FS/selection, assembly and smoothing. | core, numpy, pandas |
| `design` | Monthly design-day statistics and design-day construction. | core, psychro |
| `report` | Report model (pydantic), JSON and Markdown renderers, attribution texts. | core, pydantic |
| `products` | AMY, TMY, DDY, DDY-from-upload: history → files + report. | all domain packages |
| `jobs` | SQLite job store, runner, progress, retention. | core, products |
| `api` | FastAPI routes, request/response schemas, upload handling, static serving. | everything |

Domain packages (`psychro`, `timegrid`, `solar`, `preprocess`, `epw`, `ddy`, `tmy`, `design`, `report`) never touch the network or the job system. Only `sources` and `stations` do network I/O, and only through an injected `httpx.Client` (or the `CdsClient` protocol for ERA5), so every test can run offline.

### Data flow (station-mode TMY, the longest path)

1. `POST /api/jobs` validates a `JobRequest` (pydantic) and stores a queued job. The runner picks it up.
2. `pipeline.build_history(site, years, mode, registry, options, progress)`:
   1. **acquire**: for each UTC year needed (the requested LST years plus the neighbouring year when the time-zone offset pushes LST hours across the UTC year boundary; computed per source with `timegrid.utc_years_needed` and that source's keying, D10a), call `registry.station.fetch_year(...)`, `registry.solar.fetch_year(...)` and, when gaps need it, `registry.reanalysis.fetch_year(...)`. Each adapter reads through `RawCache` first.
   2. **regularise** (P2): GHCNh reports → one value per variable per LST-grid instant.
   3. **align**: gridded sources (POWER, ERA5) → the same LST hour-ending grid (§3.1).
   4. **QC** (P4): failed values become NaN and are counted.
   5. **fill** (P5): short gaps interpolated; long gaps from bias-corrected ERA5; month exclusion computed.
   6. **derive** (P6, P7): RH, wet-bulb, humidity ratio, enthalpy, IR, sky cover, pressure, solar split/closure, illuminance, extraterrestrial, ground temperatures.
   Result: `History` = `HourlyData` on the LST grid + `HistoryStats` (QC counts, fill counts, excluded months, source metadata, warnings).
3. `products.tmy` runs `tmy.select` then `tmy.assemble` → `EpwFile` → `epw.write`.
4. `report.build` → `report.json` + `report.md`; the job directory is zipped.
5. `GET /api/jobs/{id}` reports progress; `GET /api/jobs/{id}/files/{name}` downloads.

Reanalysis mode is the same path with `registry.station` replaced by the ERA5 adapter (no regularisation step, no gap fill from itself). DDY-from-upload skips steps 2.1–2.5: `epw.read` → `epw.convert.to_hourly` → `History` with the flags decoded from the EPW flag field → `design` with the upload eligibility policy T24 defines (§3.7). Values whose provenance is unknown (`?9` → `MODELLED`) are never relabelled `OBSERVED`.

### Key interfaces (fixed by the task that introduces them; later tasks consume them and do not change them without an architect note on the card)

```python
# core/variables.py (T2) — canonical columns, units chosen to match EPW so writers do no conversion
DRY_BULB = "dry_bulb_c"            # °C, instantaneous at interval end
DEW_POINT = "dew_point_c"          # °C
REL_HUMIDITY = "rel_humidity_pct"  # %
PRESSURE = "station_pressure_pa"   # Pa, station level
WIND_SPEED = "wind_speed_ms"       # m/s
WIND_DIR = "wind_dir_deg"          # degrees from north, 0..360; calm = speed 0, dir 0
TOTAL_SKY = "total_sky_cover_tenths"; OPAQUE_SKY = "opaque_sky_cover_tenths"   # 0..10
PRECIP = "precip_mm"               # mm in the interval
GHI = "ghi_wh_m2"; DNI = "dni_wh_m2"; DHI = "dhi_wh_m2"   # Wh/m² over the interval (= mean W/m²)
HORIZ_IR = "horiz_ir_wh_m2"; ETR_HORIZ = "etr_horiz_wh_m2"; ETR_DNI = "etr_dni_wh_m2"
GH_ILLUM = "gh_illum_lux"; DN_ILLUM = "dn_illum_lux"; DH_ILLUM = "dh_illum_lux"; ZEN_LUM = "zenith_lum_cd_m2"
VISIBILITY = "visibility_km"; CEILING = "ceiling_height_m"; SNOW_DEPTH = "snow_depth_cm"
WET_BULB = "wet_bulb_c"; HUMIDITY_RATIO = "humidity_ratio"; ENTHALPY = "enthalpy_j_kg"   # derived

# core/model.py (T2)
class Flag(IntEnum):
    OBSERVED = 0; INTERPOLATED = 1; FILLED_REANALYSIS = 2; MODELLED = 3   # e.g. GHI decomposition
    DERIVED = 4; SOURCE_GRIDDED = 5; MISSING = 9
@dataclass(frozen=True)
class Site:
    lat: float; lon: float; elevation_m: float; tz_offset_h: float   # standard time, no DST; may be fractional
    name: str; country: str | None = None; station_id: str | None = None; wmo_id: str | None = None
@dataclass
class HourlyData:
    values: pd.DataFrame   # index: tz-aware UTC DatetimeIndex of interval END instants on the site's LST grid
    flags: pd.DataFrame    # same shape, uint8 Flag codes
    sources: dict[str, str]  # column -> source name of the majority of values (per-value detail lives in flags)
    qc_failed: pd.DataFrame  # same shape, bool: value failed QC before filling

# sources/base.py (T2 defines the protocol; T11–T13 implement it)
class SourceKind(StrEnum): STATION = "station"; REANALYSIS = "reanalysis"; SOLAR = "solar"
@dataclass
class SourceData:
    source: str; frame: pd.DataFrame   # UTC tz-aware index, canonical columns. Interval quantities are labelled
                                       # with the interval END; instantaneous ones with their instant.
    raw_obs: bool                      # True for station reports needing regularisation (raw-report contract: T11, §2.1)
    meta: dict                         # urls, dataset id/version, grid point used, retrieved_utc, cache hit
class SourceAdapter(Protocol):
    name: str; kind: SourceKind; licence: str; attribution: str; citation: str
    variables: frozenset[str]
    def available_years(self, site: Site) -> range | None: ...
    def fetch_year(self, site: Site, year: int, variables: frozenset[str]) -> SourceData: ...  # one UTC year
class SourceRegistry:   # T18
    station: SourceAdapter; reanalysis: SourceAdapter; solar: SourceAdapter; solar_fallback: SourceAdapter

# core/cache.py (T2)
class RawCache:
    def __init__(self, root: Path): ...                        # root must exist (never created above root)
    def get(self, source: str, key: str, year: int, max_age: timedelta | None) -> bytes | None: ...
    def put(self, source: str, key: str, year: int, payload: bytes, meta: dict) -> None: ...  # gzip + .json sidecar, atomic rename
    # layout: <root>/<source>/<key>/<year>.gz and <year>.json; listing ignores "._*" files

# pipeline/history.py (T18)
ProgressFn = Callable[[str, float], None]          # (stage, fraction 0..1)
def build_history(site: Site, years: range, mode: Literal["station", "reanalysis"],
                  registry: SourceRegistry, options: ProcessingOptions, progress: ProgressFn) -> History: ...

# epw (T5/T6), ddy (T7), tmy (T21), design (T23), report (T19): see each task.
```

### Key decisions (one-line reasons)

| # | Decision | Reason |
|---|---|---|
| D1 | One Python package `meteoman` in `src/` at the repo root, managed with **uv** (`pyproject.toml` + committed `uv.lock`), Python 3.12. | Reproducible locked installs, fast CI cache; one project keeps imports simple. |
| D2 | **T1 adds every known runtime and dev dependency** to `pyproject.toml`/`uv.lock` (and T27 does the same for `frontend/package.json`). Later tasks do not touch them without an architect note. | Lock files are the main merge-conflict hotspot when two cards run in parallel. |
| D3 | Internal time axis: tz-aware **UTC** timestamps of hour-interval **ends**, on a grid aligned to whole hours of the site's **local standard time**. EPW hour `h` of date `d` = interval ending at `d h:00` LST (`h = 24` → next day 00:00). | One rule for every source; fractional zones (India +5:30, Nepal +5:45) work because the grid follows LST, not UTC. |
| D4 | Values are stored in EPW units (°C, Pa, m/s, Wh/m², tenths, mm). | Writers and readers do no unit conversion; adapters convert once at the edge. |
| D5 | Per-value provenance is a parallel `flags` frame (`Flag` enum), not extra columns. | Fill counts per variable/month (P5, G6) become a `groupby` over flags. |
| D6 | **ERA5 via the CDS API dataset `reanalysis-era5-single-levels-timeseries`** (CSV, one request per point per UTC year), not a public cloud copy. Details in §2.2. | Geo-chunked ARCO store behind the API returns a multi-year point series in seconds; cloud copies are time-chunked global files (GBs per point-year) or stale. |
| D7 | NASA POWER hourly point API, JSON, `time-standard=UTC`, `community=RE`, one request per UTC year. | Keyless, global, 2001→NRT; per-year requests match the cache unit and stay small. |
| D8 | GHCNh **by-year PSV** files, parsed by header name (never by column position); stored gzipped in the cache. | No pyarrow dependency (Parquet); 12.6 MB/yr PSV compresses to ~1 MB; the format went from 238 to 329 columns in v1.1.0, so positions are unsafe. |
| D9 | Source adapters receive an injected `httpx.Client` (tests: `httpx.MockTransport` serving recorded fixtures) and ERA5 a `CdsClient` protocol (tests: fake). | Offline unit tests without a mocking library. |
| D10 | Cache unit = (source, location key, UTC year). Years that ended > 90 days ago are permanent; newer years expire after 24 h. | ERA5T and POWER NRT values are revised for ~2–3 months; complete years never change. |
| D10a | (rev. 1, T4/PR #8) **Per-source UTC-year keying.** Each adapter caller computes its years with `timegrid.utc_years_needed(lst_years, tz_offset_h, *, keyed_by, margin_h)`; `keyed_by` has no default. POWER (T12) passes `keyed_by="interval_start"` (its `HH` stamp is the interval start). ERA5 (T13, instantaneous and accumulated) and GHCNh (T11) pass `keyed_by="valid_time"`; GHCNh also passes `margin_h=0.5` for the ±30 min report window of §3.2. The pipeline (T18) uses the same per-source calls. The T4 rule "previous year for positive offsets, next year for negative" holds for `interval_start` only. | A source file for year Y holds valid times in Y (ERA5, GHCNh) or interval starts in Y (POWER); one rule for all three fetched the wrong years at tz ∈ [0, 1). |
| D11 | In station mode ERA5 is still needed for long-gap fill and pre-2001 solar; missing CDS credentials make a station job fail **only if** it needs ERA5, as soon as that is known (after the station data is fetched, before processing), with a clear message. | Users without a CDS key can still run short, gap-free requests; no silent degradation. |
| D12 | Solar: POWER GHI is the master value. Keep POWER DNI/DHI when closure (§3.5) holds; otherwise decompose GHI with **DIRINT** (Erbs if DIRINT fails) and flag `MODELLED`. ERA5 solar uses `ssrd` as GHI and the same decomposition path. | One tested GHI→DNI/DHI path; avoids dividing ERA5 direct horizontal by cos(zenith) near the horizon. |
| D13 | Horizontal IR is computed from dry-bulb, dew point and opaque sky cover with the EnergyPlus/Clark–Allen sky-emissivity formula, for every mode. | Same formula EnergyPlus uses when the field is missing; consistent across sources. |
| D14 | Illuminance and zenith luminance from the Perez (1990) luminous-efficacy model, implemented in-house in `solar/illuminance.py`. | pvlib has no illuminance model; AC1 asks for no missing values. |
| D15 | Fields MeteoMan has no data for use the standard EPW missing codes (visibility 9999, ceiling 99999, present weather 9/999999999, precipitable water 999, aerosol 0.999, snow depth 999, days since snow 99, albedo 999, rain quantity 99). These are not "missing values" for AC1. | They are optional in EPW and EnergyPlus ignores them; documented in the report. |
| D16 | EPW header: DESIGN CONDITIONS `0`, TYPICAL/EXTREME PERIODS `0`, HOLIDAYS/DAYLIGHT SAVINGS `<leap>,0,0,0`, GROUND TEMPERATURES at 0.5/2/4 m (Kusuda–Achenbach from monthly mean DB, with the soil properties the EnergyPlus Weather Converter documents in Auxiliary Programs; cited in code). (rev. 1; T17/PR #15) Soil diffusivity 0.025 ft²/h = 0.0557418 m²/day (Kusuda & Achenbach); the Weather Converter documentation prints the digits `2.3225760E-03` with the wrong time unit (per day instead of per hour). | Spec A2 allows valid empty blocks; ground temperatures are cheap and expected by tools. |
| D17 | Job system: SQLite (stdlib `sqlite3`) job table + in-process `ProcessPoolExecutor` (`METEOMAN_MAX_WORKERS`, default 1); UI polls `GET /api/jobs/{id}` every 1.5 s. | No Redis/Celery; v1 runs locally or in one container (§8); a process pool keeps the API responsive during pandas work. |
| D18 | Reports: JSON (pydantic model, `schema_version: 1`) + Markdown rendered from it. | Spec allows HTML or Markdown; Markdown needs no template engine; UI reads the JSON. |
| D19 | Front end: Vite + React + TypeScript, **Leaflet used directly** (no react-leaflet), OpenStreetMap tiles with a configurable tile URL. | react-leaflet v3+ is under the Hippocratic License (not allowed, §5); Leaflet is BSD-2. |
| D20 | FastAPI serves the built front end (`frontend/dist`) at `/`; in development Vite proxies `/api` to `:8000`. | One process to run; no CORS configuration. |
| D21 | Time zone of a lat/lon from `timezonefinder` + stdlib `zoneinfo`; standard offset = `utcoffset − dst` in January and July (take the one with `dst == 0`). User may override. | Offline and global; EPW needs the standard offset. |
| D22 | Reanalysis-mode elevation: user value if given, else estimated from ERA5 mean `surface_pressure` / `mean_sea_level_pressure` with the hypsometric equation. | Keeps pressure and elevation consistent with the ERA5 model orography; no extra dataset. |
| D23 | Design-day statistics use only `OBSERVED` (and `SOURCE_GRIDDED` in reanalysis mode) hours of included months; TMY uses all hours of included months. | Interpolated and reanalysis-filled values understate extremes. |
| D24 | **Heating design days treat the percentile dry-bulb as the day's minimum**: Max DB field = T_p + daily range. Cooling days treat it as the maximum. See §3.7 and owner question Q1. | With the owner's non-zero heating range (D3 of the spec), using T_p as the maximum would make the day colder than the design level. |
| D25 | A Python licence check (`scripts/check_licenses.py`, stdlib `importlib.metadata`) and an npm licence check run in CI against an allow-list. | Spec §5 requires every dependency to allow commercial hosted use; CI keeps it true. |
| D26 | Live-service tests live in `tests/live/` (marker `live`), drive-dependent tests use marker `external`; both are deselected by default and never run in CI. | Spec §5: unit tests offline; live tests separate. |
| D27 | EnergyPlus check (AC4) runs **in CI** as a step of the single `ci` job, with EnergyPlus 26.2.0 x86_64 cached by `actions/cache` (the extracted install, version-keyed; §6); locally the same test runs against `ENERGYPLUS_DIR` (arm64 build exists). | A minimal sizing + annual run takes seconds; it guards the writers on every PR. |

---

## 2. Data sources

### 2.1 NOAA GHCNh (station observations)
- Station list: `https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh-station-list.csv` (columns `GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE`).
- Inventory: `.../hourly/doc/ghcnh-inventory.txt` (whitespace table `GHCNh_ID YEAR JAN..DEC` = observation counts; ~93 MB). Cached with a 30-day TTL and reduced once to a compact per-station/year summary (`stations/summary.csv.gz` in the cache).
- Data: `.../hourly/access/by-year/{YEAR}/psv/GHCNh_{ID}_{YEAR}.psv` (pipe-separated, UTC `DATE`, per variable: value + `_Measurement_Code`, `_Quality_Code`, `_Report_Type`, `_Source_Code`, `_Source_Station_ID`). Temperatures in °C, pressure in hPa, wind in m/s, visibility in km, precipitation in mm (check units in the GHCNh documentation v1.1.0 Table 1 and assert them in the parser tests).
- Used: `temperature`, `dew_point_temperature`, `station_level_pressure` (else `sea_level_pressure`/`altimeter` reduced to station level, else standard pressure from elevation), `wind_speed`, `wind_direction`, `precipitation`, `sky_cover_layer_1..4` (oktas codes → tenths; total = max layer cover; opaque = total), `visibility`, `ceiling_height`, `snow_depth`.
- Values whose source `_Quality_Code` marks them erroneous/suspect (per documentation Table 3) are dropped at parse time and counted as QC failures.
- **Raw-report contract (rev. 1; T14/PR #17, T31/PR #7).** T11 emits `SourceData(raw_obs=True)` whose frame has one row per report and these columns, which is what `preprocess.regularise` (T14, merged) accepts:
  - `obs_time_utc` (tz-aware UTC, no NaT) and `report_type` (the `_Report_Type` code in the spelling `regularise` ranks: `FM15`, `FM16`, `FM12`; if the PSV writes another spelling, T11 normalises it and tests that);
  - one float64 column per canonical variable, already in EPW units (D4); no id or flag columns, and no string columns other than `report_type` and the source codes below;
  - `precip_mm` comes only from the GHCNh `precipitation` field, with `precip_period_h = 1`; the `precipitation_N_hour` fields are not emitted. Without `precip_period_h` `regularise` leaves precipitation missing (§3.2 rule 4);
  - a 404 year gives an empty frame with the same typed schema (`obs_time_utc` stays tz-aware UTC `datetime64` even when empty);
  - `<var>_source_code` (string) for every variable column: that observation's `<var>_Source_Code`, kept per value, not per station. Licence filtering (DATA_LICENSING.md §8 option 1, T32) needs it. `regularise` accepts only numeric variable columns, so the caller (T18; T32 once merged) applies any source-code filter to the values and then drops the `*_source_code` columns before calling `regularise`.
- Cache location key (rev. 1; T2/PR #5): the GHCN station ID as published (e.g. `USW00094846`), which matches the `RawCache` key rule `[A-Za-z0-9+-][A-Za-z0-9._=+@,-]*`.
- Attribution: Menne et al. 2023, GHCNh, NOAA NCEI, doi:10.25921/jp3d-3v19. Non-US data may carry WMO Resolution 40 conditions → §9 release gate.

### 2.2 ERA5 (Copernicus) — decision: CDS API, time-series dataset
Options considered:

| Option | Point time series for 15 years | Account | Status |
|---|---|---|---|
| **CDS API, `reanalysis-era5-single-levels-timeseries`** (chosen) | Seconds: served from the geo-chunked ARCO Zarr store; nearest 0.25° grid point | Free CDS account + API key; licence accepted once on the dataset page | Live, daily updates; labelled experimental |
| CDS API, `reanalysis-era5-single-levels` (classic) | Minutes to hours per request (queued, GRIB/netCDF per month) | Same | Operational |
| Google ARCO-ERA5 Zarr (public bucket) | Time-chunked (one global field per hour): ~130k chunk reads per variable for 15 years | None | Public |
| AWS `era5-pds` / NCAR RDA copies | Monthly global netCDF per variable: GBs per point-year | None | Partly stale |

The time-series dataset is the only option fast enough for an interactive tool. Variables available there cover everything MeteoMan needs: `2m_temperature`, `2m_dewpoint_temperature`, `surface_pressure`, `mean_sea_level_pressure`, `10m_u_component_of_wind`, `10m_v_component_of_wind`, `total_precipitation`, `total_cloud_cover`, `surface_solar_radiation_downwards`, `surface_thermal_radiation_downwards`.
- Request: one point (`location: {latitude, longitude}`), one UTC calendar year (`date: "YYYY-01-01/YYYY-12-31"`), `data_format: csv`. T13 copies the exact request body from the dataset's download form and pins it in a test. Requests are made **sequentially** (CDS policy; parallel or invalid requests can get the account suspended).
- Conventions: instantaneous variables at the valid time; accumulations (`ssrd`, `tp`) over the hour **ending** at the valid time (J/m² → Wh/m² by /3600; m → mm by ×1000).
- Credentials: `CDSAPI_URL` (default `https://cds.climate.copernicus.eu/api`) and `CDSAPI_KEY` environment variables, read by `cdsapi`. Never a file in the repo, never printed or logged. (rev. 1) The owner has a CDS account; `CDSAPI_KEY` is set in the developer and tester sandboxes, so the T13 live test runs there (it still skips when the variable is unset, and never runs in CI).
- Cache location key (rev. 1; T2/PR #5): the requested point rounded to 0.01°, formatted `f"{lat:+.2f},{lon:+.2f}"` (e.g. `+41.98,-87.90`); the request uses the same rounded point. POWER (§2.3) uses the same key format.
- Licence: the dataset page states CC-BY 4.0 (the spec's "Copernicus licence"; both allow any lawful use with attribution). Attribution: "Contains modified Copernicus Climate Change Service information [year range]" + Hersbach et al., ERA5, doi:10.24381/1cf1ad76.
- Fallback if the time-series entry is withdrawn: implement a second `Era5ClassicAdapter` against `reanalysis-era5-single-levels` (small area, netCDF) behind the same interface (risk R1).

### 2.3 NASA POWER (solar)
- `https://power.larc.nasa.gov/api/temporal/hourly/point?parameters=ALLSKY_SFC_SW_DWN,ALLSKY_SFC_SW_DNI,ALLSKY_SFC_SW_DIFF&community=RE&longitude=..&latitude=..&start=YYYY0101&end=YYYY1231&format=JSON&time-standard=UTC` (≤ 15 parameters per request; no key).
- Verified on 2026-12-08 (Chicago, 2023-06-21): units `Wh/m^2`, `fill_value: -999.0`, sources `SYN1DEG`. POWER timestamps mark the **start** of the hour (POWER FAQ), so the value stamped `HH` is the interval ending at `HH+1` UTC. The probe agrees: solar noon at 17:53 UTC, highest value stamped 17.
- Available 2001-01-01 to near real time. Years before 2001, or a POWER failure after retries, use ERA5 solar with a report warning.
- UTC years to fetch: `utc_years_needed(..., keyed_by="interval_start")` (D10a).
- Licence: "no restrictions on the use … we request that you cite the NASA POWER Project"; AWS Open Data registry lists CC BY 4.0. To be confirmed in T31 (§9).

### 2.4 Not used
Open-Meteo (free API is non-commercial), ladybug-tools (AGPL-3.0), NSRDB (later, if its terms allow).

---

## 3. Algorithms pinned down by this plan

### 3.1 Time conventions (P3)
- Target grid: LST hour-ending instants `t_k`; in UTC, `t_k − tz_offset_h`.
- (rev. 1; T4/PR #8, T15/PR #21) **One conversion path.** `timegrid.to_lst` (UTC → LST) and `timegrid.from_lst` (LST → UTC) are the only conversions between the two, in both directions. Every consumer (alignment, EPW date fields, TMY daily grouping and LST month bucketing, QC/fill counts per LST month, EPW import) calls them instead of adding an offset itself. They use `timegrid._offset`, which rounds `tz_offset_h` to **whole seconds** (`round(tz_offset_h · 3600)` s), so every consumer sees the same instants. The one remaining stand-in, the private `epw.build.local_fields` (T5), is replaced by `timegrid.epw_fields` in T20.
- Instantaneous source values (GHCNh reports, ERA5 instantaneous): GHCNh → nearest report within ±30 min of `t_k` (§3.2); ERA5 at whole UTC hours → linear interpolation in time when the offset has a fractional part.
- Interval values (solar, precipitation): a source interval ending at UTC hour `u` covers `[u−1h, u)`. With **g = (−tz_offset_h) mod 1** (0 for whole-hour zones; e.g. +5.75 → g = 0.25, −0.5 → g = 0.5), the target interval ending at `u0 + g` covers `[u0+g−1, u0+g)`, which overlaps `[u0−1, u0)` for `1−g` hours and `[u0, u0+1)` for `g` hours; the target value is the overlap-weighted mean `(1−g)·I(u0) + g·I(u0+1)` (precipitation: weighted sum). A source interval with weight 0 is not read, so its missing value does not propagate. After shifting, solar is zeroed where the sun is below the horizon for the whole target interval (§3.5).
- POWER `HH` stamp → interval ending at `HH+1` UTC before any of the above.
- Which UTC years each source must fetch: D10a.
- Solar position for an interval is computed at the interval midpoint (pvlib `solarposition.get_solarposition`, NREL SPA), used for decomposition and for the AC7 test.

### 3.2 Regularisation (P2)
(rev. 1: erratum from T14/PR #17; `preprocess/regularise.py` is the reference.) Input: the raw-report contract of §2.1.
1. Drop duplicate reports. The duplicate key is the same `obs_time_utc` **and** every value column, including `precip_period_h`, with NaN equal to NaN. The report type is not part of the key: of a duplicate group, keep the row with the best type rank (FM15 > FM16 > FM12 > other), then the first in input order.
2. For each target instant, candidates = reports within `[t_k − 30 min, t_k + 30 min)`. Per variable, take the non-null value from the report closest in time; ties prefer report type `FM15` (METAR) over `FM16` (SPECI) over `FM12` (SYNOP) over others (codes as they appear in the `_Report_Type` columns), then input order. Hours with more than one report in the window are counted (`multi_report_hours`).
3. Synoptic (3- or 6-hourly) stations end up with gaps; these are handled by fill (§3.4), not by regularisation.
4. Precipitation is **one hourly total, never a sum**: among the in-window reports with `precip_period_h == 1`, take the closest FM15; if there is none, the closest hourly total of any type. Multi-hour totals (3, 6, 24 h, …) are ignored, not distributed (left missing → filled). When the `precip_period_h` column is absent, precipitation stays missing.
5. Other numeric columns pass through as variables with the same nearest-report rule (e.g. the altimeter setting T17 reduces to station pressure). A frame with zero rows gives every instant `MISSING`. The grid must be tz-aware UTC, strictly increasing, with spacing ≥ 1 h.

### 3.3 QC (P4)
Each failed value becomes NaN and is counted per variable, month and check.
- Range: DB −90…+60 °C; DP −90…+35 °C; pressure 30 000…110 000 Pa; wind 0…60 m/s; direction 0…360°; sky cover 0…10; GHI 0…1.1× extraterrestrial horizontal (+ 50 W/m² margin); DNI 0…ETR DNI.
- Step: |ΔDB| > 10 K/h, |ΔDP| > 10 K/h, |Δp| > 1 000 Pa/h, compared with both neighbours (flag the spike, not the neighbours).
- Stuck: same DB, DP or wind speed for ≥ 12 consecutive non-null hours (wind speed 0 excluded: calm spells are real).
- Consistency: DP > DB + 0.5 K → DP fails; DP in (DB, DB+0.5] → DP set to DB (counted as corrected).
- All thresholds live in `QcConfig` with these defaults.
- (rev. 1; T15/PRs #19, #21; `preprocess/qc.py` is the reference) Clarifications:
  - **First check wins.** A value that fails several checks is counted once, under the first failing check in the order range → step → stuck → consistency. Counts are per variable, LST (year, month) (via `to_lst`, §3.1) and check.
  - **Step = spike.** A value fails only when it differs from **both** neighbours by more than the limit **in the same direction**. A sustained jump, a steep monotonic ramp or a two-hour plateau does not flag anything. A value with a missing neighbour cannot be compared and passes. Step, stuck and consistency see the data after the range check, so a range failure never feeds a neighbour comparison.
  - **Stuck** means exactly equal (no tolerance); calm wind (speed exactly 0) is excluded; every hour of the run fails.
  - **Consistency** compares only DB/DP pairs where both values survived the range, step and stuck checks. The band endpoint is inclusive with a float tolerance (`_BAND_TOL_K = 1e-9`): fail if `DP − DB > band + tol`, correct to DB if `0 < DP − DB ≤ band + tol`. A corrected DP keeps its provenance flag (it stays `OBSERVED`) and is counted under `consistency_corrected`, not as a failure.

### 3.4 Gap fill (P5)
- Gaps ≤ `short_gap_hours` (default 6): linear interpolation for DB, DP, pressure, wind speed, sky cover; wind direction via interpolated u/v; precipitation 0. Flag `INTERPOLATED`.
- Longer gaps: ERA5 value at the same instant, bias-corrected. Bias per variable and calendar month from overlapping valid hours (needs ≥ 240 overlap hours): additive for DB, DP, pressure; multiplicative (ratio of means) for wind speed; none for direction, sky cover, precipitation. Without enough overlap the ERA5 value is used uncorrected and a warning is logged. Flag `FILLED_REANALYSIS`.
- Month exclusion: share of non-`OBSERVED` hours over the core variables (DB, DP, wind speed, pressure) > `max_fill_share` (default 0.20) → excluded from TMY candidates and design-day statistics; the report lists each one.
- (rev. 1; T16/PR #16) **Absent-column rule.** The core share is (non-`OBSERVED` core cells) / (4 × hours in the month). A core variable missing from the frame counts as non-`OBSERVED` for every hour, the same as an all-`MISSING` column, and never raises. Bias models and fills use only finite station and ERA5 values; a non-finite corrected value is never written (the gap stays `MISSING`).
- AMY output still contains excluded months (AMY is "what happened", filled), with the warning.

### 3.5 Derived quantities and solar consistency (P6, P7)
- Psychrometrics per ASHRAE Handbook—Fundamentals (2021) ch. 1: saturation pressure (Hyland–Wexler, eqs. 5–6), humidity ratio, RH, enthalpy, wet-bulb (iterative, eq. 33/35), station pressure from elevation (eq. 3).
- Closure: for zenith < 85°, |GHI − (DNI·cos z + DHI)| ≤ max(5 % of GHI, 10 Wh/m²) → keep; else recompute DNI/DHI by decomposition (D12). Night (sun below horizon for the whole interval) → GHI = DNI = DHI = 0.
- (rev. 1; T9/PR #12) **Closure is unchecked at midpoint zenith ≥ 85°.** Present POWER DNI/DHI are kept there. Night zeroing still applies.
- (rev. 1; T9/PR #12) **Night tolerance.** `sun_up` = apparent zenith < 90° + `HORIZON_TOL_DEG` (0.05°) at any of three probes: interval start, interval end and the upper transit clamped into `[end − 1 h, end]`. Interior samples no longer decide `sun_up`; `sun_up_fraction` stays sample-based and does not classify rows. Guarantee, scoped: no false night whenever pvlib's apparent elevation just above its refraction cut-off is ≤ −0.05°, which includes every default-atmosphere call (elevation ≥ −1000 m, 12 °C). Limits: a false day can occur when the sun stays within 0.05° below the horizon all hour; with explicit atmospheres beyond that bound, a false night can occur only within pvlib's refraction jump.
- (rev. 1; T17/PR #15) **Solar flag rule.** GHI keeps its input flag; only DNI and DHI that were decomposed are flagged `MODELLED`. A night value changed to 0 is `DERIVED` (an exact 0 keeps its flag). A NaN DNI/DHI (e.g. daytime GHI missing) is `MISSING`, never left with an `OBSERVED` flag.
- Sky cover in reanalysis mode: `total_cloud_cover × 10`, opaque = total.
- Ground temperatures: D16.
- Psychrometrics near 0 °C (rev. 1; T3/PR #6): ASHRAE eqs. 33 and 35 do not join at 0 °C, so some (T, W) pairs have two valid wet bulbs. `psychro` prefers the water root and documents it; the (T, WB) round-trip criterion is relaxed for |WB| < 1 °C (both roots reproduce W within 1e-7). Out-of-range inputs (supersaturated W, p ≤ pw) are left to QC.

### 3.6 TMY3 (T2–T5 of the spec)
Reference: Wilcox & Marion 2008, NREL/TP-581-43156; method details as in Marion & Urban 1995 (TMY2), which TMY3 reuses. Each function cites the page in its docstring.
- Daily indices per LST day: max/min/mean DB, max/min/mean DP, max/mean wind speed, total GHI, total DNI. (rev. 1; T21/PR #13) The day of an interval-end instant is `(to_lst(t) − 1 h).normalize()`, the same rule as `timegrid.epw_fields`: the interval ending 00:00 LST is hour 24 of the previous day.
- Default weights (sum 1): DB max 1/20, min 1/20, mean 2/20; DP max 1/20, min 1/20, mean 2/20; wind max 1/20, mean 1/20; GHI 5/20; DNI 5/20. Configurable.
- Long-term CDF per calendar month from all included years (excluded months are neither candidates nor part of the long-term CDF). FS = mean over the candidate month's days of |CDF_candidate(x_i) − CDF_longterm(x_i)|; WS = Σ weight × FS. (rev. 1; T21/PR #13) This is the published candidate-point statistic (W&M eq. 1, p. 11): both CDFs count `≤`, so tied readings share the same right-continuous value; there is no separate tie correction. The `disjoint = 1` override in `tmy/fs.py` stays; selection never reaches it, because the pooled long-term data always contain the candidate.
- Pre-select the 5 lowest WS; rank them by closeness of the month's mean and median daily GHI to the long-term mean and median (as in TMY2 step 3). (rev. 1; T21/PR #13, project convention, W&M does not prescribe it) Score = rank by |mean diff| + rank by |median diff| (ties share the better rank); remaining ties go to the lower WS, then the earlier year.
- Persistence: using long-term 33rd/67th percentiles of daily mean DB and the 33rd percentiles of daily GHI and daily DNI (rev. 1; T21/PR #13, W&M §2.2 p. 14; quantiles with NumPy's `linear` method, a project convention), count runs of consecutive days above 67th DB, below 33rd DB, below 33rd GHI and below 33rd DNI. Exclude a candidate with the longest run, with **strictly more runs than every other candidate** (a tie for the most runs excludes none; W&M §2.3 p. 14), or with zero runs for any criterion; select the highest-ranked survivor; if none survive, the first-ranked.
- Assembly: concatenate selected months; Feb 29 removed (8760 h). Smooth ±6 h across each month boundary (and Dec→Jan) for DB, DP, wind speed, wind direction (via u/v), pressure: over the 12 boundary hours, value = (1 − w)·A + w·B with w rising linearly from 1/13 to 12/13, where A continues the earlier month's source year and B the later month's source year (both available in the history). Recompute derived quantities after smoothing. Solar is not smoothed.
- Year column in the EPW = source year of each month (TMY3 convention).
- `TypicalYearMethod` protocol (`select(history, config) -> TmySelection`) so ISO 15927-4 can be added later (spec §8).

### 3.7 Design days (spec §4.5)
For month m, pool all eligible hours (D23) of that month across the years used.
- Percentiles: cooling value exceeded by p % of hours = `numpy.quantile(x, 1 − p/100, method="linear")`; heating value at the 99.6 % / 99 % level = `numpy.quantile(x, 0.004 / 0.010, method="linear")`. Same for enthalpy.
- Coincident means: hours with the design variable within ±0.5 K (DB) or ±1 000 J/kg (enthalpy) of the percentile value; if fewer than 10 hours, double the band up to 4 times; the band and hour count go to the CSV. MCWB / MCDB / mean coincident dew point / mean coincident wind speed are arithmetic means over these hours; coincident wind direction is the modal 10° sector of those hours with speed > 0.5 m/s (ASHRAE PCWD). (rev. 1; T23/PR #14) Sectors are centred on multiples of 10°; north is reported as 360; ties go to the northernmost sector. Only speeds > 0.5 m/s vote, and direction votes only where its own flag is eligible; an hour whose direction is ineligible still counts for all other statistics.
- Daily range: exceedance hours = hours ≥ T_p (cooling) or ≤ T_p (heating). Days = LST days containing at least one exceedance hour and ≥ 20 valid DB hours. Range = mean of (daily max − daily min) DB over those days. (rev. 1; T23/PR #14) The 20-hour minimum counts hours from the all-core eligible pool. Enthalpy rows select days by h and report the range in dry bulb.
- (rev. 1; T6/PR #10, T23/PR #14) Eligibility for uploaded EPWs (DDY from upload, T24): real TMYx/TMY3 files carry `?9` source flags, which T6 maps to `MODELLED`, so the observed-only default leaves no dry-bulb hours. T24 defines the eligibility policy for uploaded values of unknown provenance (recommended in PR #14: any non-`MISSING` finite value), passes it to `design.stats` as an explicit flag set or per-value rule, states it in the report, and proves it with a real-style `?9` fixture. Those values are never relabelled `OBSERVED`. T23's `OBSERVED`-only default (D23) stays unchanged for generated histories.
- Construction (EnergyPlus `SizingPeriod:DesignDay`, day of month 21, `DefaultMultipliers` for the DB range):
  - Cooling DB: Max DB = T_p; range as above; Humidity `WetBulb` = MCWB.
  - Cooling enthalpy: Max DB = MCDB; Humidity `Enthalpy` = h_p.
  - Heating DB (D24): Max DB = T_p + range, so the day's minimum equals T_p. Humidity `WetBulb` = the wet-bulb at Max DB that gives the humidity ratio of (T_p, mean coincident WB), so the moisture content of the design hour is preserved.
  - Heating enthalpy (D24): Max DB = MCDB + range; Humidity `Enthalpy` = h(Max DB, W_p), where W_p = humidity ratio of (MCDB, h_p); the coldest hour then has enthalpy h_p.
  - (rev. 1; T7/PR #11, SPEC D5 as amended by PR #25, owner option A) **Enthalpy-day encoding.** An enthalpy day writes Humidity type `Enthalpy` where EnergyPlus accepts the value (0–130000 J/kg). Outside that range it writes type `HumidityRatio` = W(Max DB, h) in the IDD humidity-ratio slot, leaves the other humidity fields blank, and puts a DDY comment line directly above the object giving the original enthalpy. EnergyPlus simulates the same air state either way. The object name and the CSV value h_p are unchanged. A W outside the IDD range [0, 0.03] raises `ValueError`; values are never clamped and days are never skipped. (`ddy/model.py` `ENTHALPY_RANGE_J_KG`, `HUMIDITY_RATIO_RANGE`.)
  - Barometric pressure = standard pressure at site elevation (ASHRAE eq. 3). Wind: mean coincident speed and PCWD.
  - Solar: cooling `ASHRAEClearSky`, Sky Clearness = `clearness` option (default 1.0); heating `ASHRAEClearSky`, Sky Clearness 0.
  - Day type `SummerDesignDay` (cooling) / `WinterDesignDay` (heating); rain/snow indicators No; DST No.
  - Name: `MeteoMan {Mon} {Cooling|Heating} {DB|Enthalpy} {p}% {MCWB|MCDB}` (e.g. `MeteoMan Jul Cooling DB 0.4% MCWB`, `MeteoMan Jan Heating DB 99.6% MCWB`).
- CSV (D7): one row per month × type × percentile: `month,type,metric,percentile,value,coincident_db_c,coincident_wb_c,coincident_dp_c,coincident_h_j_kg,wind_speed_ms,wind_dir_deg,daily_range_k,band,n_coincident_hours,n_hours,n_years,years,excluded_months`.

---

## 4. Configuration, storage and the external drive

| Variable | Default | Meaning |
|---|---|---|
| `METEOMAN_DATA_DIR` | `./external` if it exists, else **startup error** | Root for `cache/` and `jobs/`. On the dev machine this is `<repo>/external` = `/Volumes/Samsung USB/hermes/data/MeteoMan` (worktrees have no `external` link: set the variable to the absolute path). |
| `METEOMAN_CACHE_DIR` | `$METEOMAN_DATA_DIR/cache` | Raw-data cache (F5). |
| `METEOMAN_JOBS_DIR` | `$METEOMAN_DATA_DIR/jobs` | Job outputs. |
| `METEOMAN_RETENTION_DAYS` | 7 | Job output retention (W2). |
| `METEOMAN_MAX_WORKERS` | 1 | Job worker processes. |
| `METEOMAN_FAKE_SOURCES` | unset | `1` → fixture-backed fake adapters and catalog (demo/e2e, no network). |
| `METEOMAN_TILE_URL`, `METEOMAN_TILE_ATTRIBUTION` | OSM standard tiles | Map tiles (risk R5). |
| `CDSAPI_URL`, `CDSAPI_KEY` | CDS default / unset | ERA5 credentials (never in the repo). |
| `ENERGYPLUS_DIR` | unset | EnergyPlus install for the AC4 tests. |
| `METEOMAN_EXTERNAL_DIR` | `/Volumes/Samsung USB/hermes/data/MeteoMan` | Large test data for `external` tests (comparison TMYs, validation outputs). |

Rules:
- The app never creates `METEOMAN_DATA_DIR` itself or any parent of it; it only creates `cache/` and `jobs/` inside an existing root. A missing root fails with: "MeteoMan data directory <path> does not exist. If it is on the external drive, the drive may be unplugged. Set METEOMAN_DATA_DIR." Developers report an unplugged drive; they never relocate data.
- Anything under the drive ignores `._*` files (macOS metadata, unreadable in the sandbox).
- `.gitignore` covers `/external`, `.venv/`, `node_modules/`, `frontend/dist/`, `__pycache__/`, `*.epw`/`*.ddy` outside `tests/fixtures/`.
- Unit tests use `tmp_path` for every directory; CI never sees the drive.

---

## 5. Dependencies and licences

All allow commercial hosted use. The CI licence checks (D25) enforce the allow-list `MIT, BSD-2-Clause, BSD-3-Clause, Apache-2.0, ISC, 0BSD, PSF-2.0, Python-2.0, MPL-2.0, Unlicense, CC0-1.0, CC-BY-4.0, BlueOak-1.0.0` and reject anything else (GPL/LGPL/AGPL, SSPL, BUSL, Hippocratic, any non-commercial licence) unless the owner approves an override in `licenses-overrides.toml` / `frontend/license-overrides.json`.

### Python runtime
(rev. 1; T1/PR #4) Matches `uv.lock` as locked on main 6b9ddb9: 11 direct runtime dependencies (`pyproject.toml`), the rest transitive. `scripts/check_licenses.py` checks 46 installed packages on Linux, 4 of them via `licenses-overrides.toml`.

| Package | Licence | Use |
|---|---|---|
| fastapi (+ annotated-doc MIT, opentelemetry-api Apache-2.0, typing-inspection MIT) | MIT | HTTP API |
| starlette | BSD-3-Clause | (fastapi) |
| pydantic, pydantic-core (+ annotated-types MIT, typing-extensions PSF-2.0) | MIT | schemas, report model |
| uvicorn (+ click BSD-3-Clause; colorama BSD-3-Clause on Windows only) | BSD-3-Clause | ASGI server |
| python-multipart | Apache-2.0 | EPW upload |
| httpx, httpcore, anyio, h11, certifi (MPL-2.0), idna (BSD-3) | BSD-3 / MIT / MPL-2.0 | HTTP client |
| numpy | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 (override: all permissive) | arrays |
| pandas (+ python-dateutil BSD-3-Clause, tzdata Apache-2.0) | BSD-3-Clause | time series |
| pvlib (+ scipy BSD-3, h5py BSD-3, requests Apache-2.0 with urllib3 MIT and charset-normalizer MIT, pytz MIT) | BSD-3-Clause | solar position, clear sky, DIRINT/Erbs |
| cdsapi, ecmwf-datastores-client (+ attrs MIT), multiurl | Apache-2.0 | ERA5 CDS API |
| tqdm (via cdsapi) | MPL-2.0 AND MIT | progress bars (unmodified; MPL is file-level copyleft, fine for hosted use) |
| timezonefinder (+ timezonefinder-data, flatbuffers Apache-2.0, cffi MIT-0 (override) with pycparser BSD-3-Clause) | MIT (override: free-text licence); timezonefinder-data boundary data ODbL-1.0 (override) | lat/lon → time zone (ODbL attribution in the report and UI). timezonefinder 9.2 no longer uses h3. |

### Python dev/test
pytest (MIT; + iniconfig MIT, pluggy MIT, packaging Apache-2.0 OR BSD-2-Clause, Pygments BSD-2-Clause), ruff (MIT), psychrolib (MIT; cross-check in T3 tests only).

### Front end (runtime)
react, react-dom (MIT); leaflet (BSD-2-Clause). Not allowed: react-leaflet (Hippocratic-2.1).

### Front end (dev/test)
typescript (Apache-2.0), openapi-typescript (MIT), vite (MIT), @vitejs/plugin-react (MIT), vitest (MIT), @testing-library/react (MIT), jsdom (MIT), eslint (MIT), typescript-eslint (MIT), @playwright/test (Apache-2.0), license-checker-rseidelsohn (BSD-3-Clause).

### Tools, data and services (not shipped as code)
EnergyPlus 26.2.0 (BSD-3-Clause-style EnergyPlus licence; test only). GHCNh (US government data; non-US WMO Res. 40 question, §9). ERA5 (CC-BY 4.0). NASA POWER (no restrictions, citation requested). OpenStreetMap tiles (ODbL data; OSMF tile usage policy limits heavy use).

---

## 6. Testing strategy

- **Layout:** `tests/unit/<package>/…` (offline, default), `tests/live/` (marker `live`), `tests/external/` (marker `external`), `tests/eplus/` (marker `eplus`, skips without `ENERGYPLUS_DIR`). `pyproject.toml` sets `addopts = "-m 'not live and not external'"`.
- **Fixtures:** `tests/fixtures/<source>/…`, each file ≤ 200 KB and the folder ≤ 3 MB. Recorded from real responses and trimmed (a few days). Committed GHCNh fixtures come only from US stations (public domain); POWER/ERA5 fixtures carry attribution in `tests/fixtures/README.md`. Recording is done with one script per source, `scripts/record/<source>.py` (live network, run by the developer, output reviewed before commit), so parallel adapter tasks never edit the same file.
- **Synthetic data:** `tests/support/synth.py` builds deterministic multi-year histories (sinusoidal DB/DP, clear-sky solar from pvlib) for TMY, design-day and pipeline tests with known answers.
- **Live tests** (`uv run pytest -m live`): one per adapter, small requests; ERA5 skips with a message if `CDSAPI_KEY` is unset. Run by the developer/tester when an adapter changes and by T33; never in CI.
- **EnergyPlus (AC4):** `tests/eplus/test_energyplus.py` writes an EPW and a DDY from synthetic data, runs `energyplus` on `tests/eplus/minimal.idf` (+ DDY objects) with sizing, then annual; asserts exit 0 and 0 severe errors in `eplusout.err`. (rev. 1; T8/PR #22) CI downloads the x86_64 tarball only on a cache miss and caches the **extracted EnergyPlus install** (`~/energyplus`), keyed by the EnergyPlus version; the tarball itself is deleted after extraction. Locally use the arm64 tarball under `$HOME`.
- **Front end:** vitest + Testing Library unit tests in CI; Playwright e2e (AC9) runs locally against `METEOMAN_FAKE_SOURCES=1`, not in CI (browser install cost and sandbox issues).

---

## 7. Risks and open questions

### Risks
| # | Risk | Mitigation |
|---|---|---|
| R1 | The ERA5 time-series CDS entry is labelled experimental and "may be deprecated". | Adapter interface; follow-up task for an `Era5ClassicAdapter` if it disappears; cache keeps already-fetched years. |
| R2 | CDS account suspension for parallel or invalid requests. | Sequential ERA5 requests (one lock per process); request bodies built from one tested function; live test before merge. |
| R3 | WMO Res. 40 conditions on non-US GHCNh data; POWER terms unverified. | §9 release gate: T31 research + owner decision + T32 enforcement. Development may use any station. |
| R4 | NASA POWER solar (1° CERES SYN1deg) differs from ground data; AC2 GHI tolerance may fail at some sites. | Tolerances in T33; failures documented as findings for the owner, not silently widened. |
| R5 | OSM tile usage policy forbids heavy use from a public service. | Tile URL configurable; hosting decision (spec §9 Q2) picks a provider. |
| R6 | GHCNh format changes (v1.0.1 → v1.1.0 added 91 columns) and NCEI portal migrations/outages. | Parse by header name; retries; cache. |
| R7 | NCEI by-year PSV is 12+ MB per station-year: a 15-year TMY downloads ~200 MB on first request. | Gzipped cache (~1 MB/yr); progress shows download stage. |
| R8 | Fractional time zones and UTC/LST year boundaries are easy to get wrong. | §3.1 rules; T4 tests for +5:30, +5:45, −3:30 and ±12; AC7 tests. |
| R9 | ExFAT external drive is slow and may be unplugged. | Only raw cache and job outputs live there; clear startup error; tests use tmp dirs. |
| R10 | Licence metadata in wheels/npm packages is inconsistent. | Overrides file with a one-line justification per entry, reviewed in PRs. |

### Open questions for the owner (none blocks the start of work)
- **Q1 (D24, heating days).** I read spec D3 as: the heating percentile DB is the day's **minimum** and the typical range is added above it (Max DB = T_p + range). The alternative (T_p as the maximum, the day dips a full range below the design level) double-counts the cold. Confirm, or tell me to switch; it is a one-line change in T24.
- **Q2 (ERA5 account).** Live runs need a CDS account, the "ERA5 hourly time-series data on single levels" licence accepted on the dataset page, and `CDSAPI_KEY` set in the environment of whoever runs live tests (T13, T33) and the app.
- **Q3 (AC2 comparison files).** Which independent TMY to compare against: TMYx (climate.onebuilding.org) or NREL/NCEI TMY3 for the US station? The files stay on the external drive (never in git); only the comparison numbers are published in `docs/VALIDATION.md`. Please confirm that use is acceptable for each source.
- **Q4 (reference stations).** Proposed: Chicago O'Hare (USW00094846), Frankfurt Main or London Heathrow, and Singapore Changi or Sydney Airport. Pick or substitute.
- **Q5 (§9 question 1).** Decided at the release gate after T31 (options listed there).

---

## 8. Task list

Notation: **Deps** = tasks that must be merged first. **Owner approval before merge** is marked ⚠. "Lint" = `uv run ruff check . && uv run ruff format --check .`; "tests" = `uv run pytest`. Every code task keeps lint, tests and the licence check green and adds unit tests for what it builds. Docs-only tasks (T31) skip CI by design.

### T1 — CI and project skeleton
**Build:** `pyproject.toml` (package `meteoman`, `src/` layout, Python ≥ 3.12, all runtime and dev dependencies from §5 — D2), `uv.lock`, `.python-version` (3.12), `.gitignore` (§4), `src/meteoman/__init__.py` (`__version__ = "0.1.0"`), `tests/unit/test_smoke.py` (imports every runtime dependency), pytest markers `live`, `external`, `eplus` registered with `addopts` from §6, ruff config (line length 100, `E,F,I,B,UP` rules), `scripts/check_licenses.py` + `licenses-overrides.toml`, `.github/workflows/ci.yml`, README "Development" section (uv sync, test, lint, env vars).
**Acceptance:**
- `.github/workflows/ci.yml` triggers on `pull_request` and `workflow_dispatch` only (no `push`, no `schedule`).
- `paths-ignore: ['**/*.md', 'docs/**']` on the `pull_request` trigger.
- `concurrency: {group: "ci-${{ github.event.pull_request.number || github.ref }}", cancel-in-progress: true}`.
- Exactly one job, named `ci`, `runs-on: ubuntu-latest`, `timeout-minutes: 15`, no matrix; steps: checkout, setup-python 3.12, setup-uv with `enable-cache: true` (cache keyed on `uv.lock`), `uv sync --locked`, lint, `uv run python scripts/check_licenses.py`, `uv run pytest`.
- The PR's own CI run is green; a probe adding a fake GPL-3.0 package metadata in a test fixture makes `check_licenses.py` exit non-zero (unit test of the checker against a fake metadata list).
- `uv run pytest` passes offline; `uv run pytest -m live` collects 0 tests without error.
- No dependency outside §5 is added; `check_licenses.py` prints a table of every installed package and licence.
**Files:** `pyproject.toml`, `uv.lock`, `.python-version`, `.gitignore`, `.github/workflows/ci.yml`, `scripts/check_licenses.py`, `licenses-overrides.toml`, `src/meteoman/__init__.py`, `tests/unit/test_smoke.py`, `tests/conftest.py`, `README.md`.
**Deps:** none.

### T2 — Core types, settings and raw cache
**Build:** `core/variables.py`, `core/model.py` (`Flag`, `Site`, `HourlyData` with `empty(grid)`, `fill_counts()` per column×year-month×flag), `core/errors.py`, `core/config.py` (`Settings.from_env()` per §4, data-dir rule), `core/cache.py` (`RawCache` per §1), `sources/base.py` (`SourceKind`, `SourceData`, `SourceAdapter` protocol only).
**Acceptance:**
- `Settings.from_env` with a missing data dir raises `DataDirMissing` whose message contains the path and "drive may be unplugged"; it never creates the root (test asserts the path still does not exist).
- `RawCache`: round-trip bytes; gzip on disk; `.json` sidecar with sha256, url, retrieved_utc; atomic write (temp file + rename); `max_age` expiry; ignores `._*` files when listing; rejects path-traversal keys (`..`, `/`).
- `HourlyData.fill_counts()` returns counts per variable × (year, month) × flag on a hand-built example.
**Files:** `src/meteoman/core/*.py`, `src/meteoman/sources/__init__.py`, `src/meteoman/sources/base.py`, `tests/unit/core/*`.
**Deps:** T1. **Parallel:** with T3.

### T3 — Psychrometrics
**Build:** `psychro.py`: saturation vapour pressure (Hyland–Wexler over ice/water), humidity ratio from DP/WB/RH, RH, enthalpy, wet-bulb (vectorised Newton/bisection), dew point from W, standard pressure from elevation, W from (T, h), WB from (T, W). SI units, numpy arrays and scalars.
**Acceptance:** vectorised results match `psychrolib` (MIT, dev dependency, an implementation of the same ASHRAE chapter) within 0.1 % on a grid from −40 to +50 °C, 0–100 % RH and three pressures; round trips (T,DP)→W→DP and (T,WB)→W→WB within 0.01 K over a grid; standard pressure at 0/1 000/2 000 m within 1 Pa of eq. 3; NaN in → NaN out.
**Files:** `src/meteoman/psychro.py`, `tests/unit/test_psychro.py`.
**Deps:** T1. **Parallel:** with T2.

### T4 — Time grid and conventions
**Build:** `timegrid.py`: `lst_grid(start_lst_date, end_lst_date, tz_offset_h) -> DatetimeIndex (UTC, interval ends)`, `utc_years_needed(lst_years, tz_offset_h)`, `align_instantaneous(series_utc_hourly, grid)`, `align_interval(series_interval_end_utc, grid, how="mean"|"sum")` (§3.1), `epw_fields(grid, tz_offset_h) -> (year, month, day, hour 1–24)`, `power_stamp_to_interval_end()`.
**Acceptance:** tests for offsets −10, −6, 0, +1, +5.5, +5.75, −3.5, +12, +14: grid length 8760/8784 for a full LST year; first EPW row is `1/1 hour 1`, last `12/31 hour 24`; `utc_years_needed` includes the previous year for positive and the next year for negative offsets; interval alignment conserves daily sums within 1e-9 for whole-hour offsets and within 1 % for fractional ones on a smooth synthetic profile.
**Files:** `src/meteoman/timegrid.py`, `tests/unit/test_timegrid.py`.
**Deps:** T2. **Parallel:** with T5.

### T5 — EPW model and writer
**Build:** `epw/model.py` (`EpwHeader`: location, design conditions raw, typical/extreme raw, ground temps, holidays/DST, comments 1–2, data periods; `EpwFile(header, data: DataFrame with the 35 EPW fields)`), `epw/writer.py` (`write_epw(EpwFile) -> str` and to path; field formats as the EnergyPlus weather converter: DB/DP 1 dp, RH int, pressure int, radiation int, wind 1 dp; the data-source-and-uncertainty flags field built from the `Flag` of each value, with the character mapping documented in `epw/fields.py`), `epw/fields.py` (the 35 field names, units, missing codes from D15), `epw/build.py` (`from_hourly(site, HourlyData, comments, data_periods, leap) -> EpwFile`).
**Acceptance:** written header lines exactly match the EnergyPlus Auxiliary Programs spec syntax (golden-file test); a leap AMY writes 8784 rows with `HOLIDAYS/DAYLIGHT SAVINGS,Yes,...`; partial year writes a DATA PERIODS line with the real start/end and the start weekday; a canned 3-row example matches a hand-written golden file byte for byte; comments are stripped of commas and newlines.
**Files:** `src/meteoman/epw/*.py` (except reader), `tests/unit/epw/test_writer.py`, `tests/fixtures/epw/golden_*.epw`.
**Deps:** T2. **Parallel:** with T4.

### T6 — EPW reader, validation, typical-year detection
**Build:** `epw/reader.py` (`read_epw(text|bytes) -> EpwFile`, tolerant of CRLF, BOM, trailing commas, extra header comments), `epw/validate.py` (`EpwValidationError` with line/field and a human message: wrong field count, non-numeric, out-of-range, row count not 8760/8784 or not matching data periods, duplicate/missing hours), `epw/typical.py` (`detect_typical(epw) -> TypicalVerdict(is_typical, reasons)`: comments/data-period name match `TMY|TMYx|TMY3|IWEC|CWEC|typical|TRY`, or month years differ), `epw.to_hourly(epw) -> (Site, HourlyData)`.
**Acceptance:** round trip `read(write(x)) == x` on the T5 goldens; reads a small third-party-style EPW fixture (constructed in the TMYx layout: different years per month, `COMMENTS 1` mentioning TMYx) and flags it typical with both reasons; 8 malformed fixtures each produce a specific message naming the line; the reader never executes or evaluates input.
**Files:** `src/meteoman/epw/reader.py`, `validate.py`, `typical.py`, `tests/unit/epw/*`, `tests/fixtures/epw/*`.
**Deps:** T5.

### T7 — DDY model and writer
**Build:** `ddy/model.py` (`DesignDay` dataclass with the `SizingPeriod:DesignDay` fields used in §3.7; `DdyFile(site, design_days)`), `ddy/writer.py` (IDF text: `Site:Location` + one `SizingPeriod:DesignDay` per design day, field comments `!- Field Name {units}` as in EnergyPlus DDYs, field order per the EnergyPlus 26.2 IDD).
**Acceptance:** golden-file test for one cooling DB, one cooling enthalpy, one heating DB, one heating enthalpy day; names follow §3.7; humidity type `WetBulb`/`Enthalpy` written in the right fields with other humidity fields blank; `ASHRAEClearSky` with clearness 1.0 (cooling) and 0 (heating); a test asserts the field count and order against a vendored extract of the 26.2 IDD object (`tests/fixtures/ddy/designday_idd_26_2.txt`). (rev. 1, as amended in PR #11 per SPEC D5/PR #25) An enthalpy day whose value lies outside 0–130000 J/kg is written as `HumidityRatio` = W(Max DB, h) with the comment line of §3.7, keeping its name; a W outside [0, 0.03] raises `ValueError`; a golden test covers one such day.
**Files:** `src/meteoman/ddy/*.py`, `tests/unit/ddy/*`, `tests/fixtures/ddy/*`.
**Deps:** T2. **Parallel:** with T6.

### T8 — EnergyPlus check (AC4)
**Build:** `tests/eplus/minimal.idf` (one zone, ideal loads, zone and system sizing on, `RunPeriod` Jan 1–Dec 31, Version 26.2), `tests/eplus/test_energyplus.py` (synthetic history → EPW via T5 and DDY via T7 → sizing run and annual run), `scripts/eplus_check.py <epw> <ddy>` (same check on any files; prints errors summary), CI step: cache + download `EnergyPlus-26.2.0-4bd7a1f26f-Linux-Ubuntu24.04-x86_64.tar.gz`, set `ENERGYPLUS_DIR`, run `uv run pytest -m eplus`.
**Acceptance:** CI log shows the eplus tests ran (not skipped) and passed; a second CI run hits the cache (no download); the job stays under 15 min; locally, without `ENERGYPLUS_DIR` the tests skip with a message naming the variable; `scripts/eplus_check.py` exits non-zero when `eplusout.err` contains a severe error (test with a deliberately broken DDY); README documents the local check (arm64 tarball for the sandbox).
**Files:** `tests/eplus/*`, `scripts/eplus_check.py`, `.github/workflows/ci.yml`, `README.md`.
**Deps:** T5, T7. Touches `ci.yml`: do not run in parallel with T27.

### T9 — Solar and sky utilities
**Build:** `solar/position.py` (interval-midpoint solar position, extraterrestrial horizontal and DNI per interval, sun-up fraction), `solar/split.py` (closure check, DIRINT/Erbs decomposition via pvlib, night zeroing, returns flags `MODELLED`), `solar/illuminance.py` (Perez 1990 luminous efficacy: GH/DN/DH illuminance, zenith luminance), `solar/clearsky.py` (Ineichen clear sky for QC limits), `solar/sky.py` (oktas→tenths, horizontal IR per D13).
**Acceptance:** for a clear synthetic day at three longitudes inside their zones (−87.9/UTC−6, −3.7/UTC+1, 151.2/UTC+10) the max-GHI EPW hour contains solar noon LST (AC7 at unit level); decomposition of pvlib clear-sky GHI returns DNI within 10 % of pvlib clear-sky DNI at zenith < 60°; closure holds after split within §3.5 tolerance; IR matches 5 hand-computed cases of the Engineering Reference (Clark & Allen) formula within 1 W/m², with the arithmetic shown in the test; Perez illuminance matches 3 hand-computed cases from the Perez 1990 coefficient tables within 2 %.
**Files:** `src/meteoman/solar/*.py`, `tests/unit/solar/*`.
**Deps:** T2, T4. **Parallel:** with T10.

### T10 — Station catalog and time-zone lookup ⚠ (live network: NOAA)
**Build:** `stations/catalog.py`: download (through `RawCache`, TTL 30 days) and parse the station list and inventory; reduce the inventory to a per-station summary (POR start/end, per-year completeness = Σ min(count, hours)/hours); `search(q, limit)` by name/ID/WMO/ICAO/country; `nearby(lat, lon, radius_km, limit)` (haversine); `get(id) -> StationInfo`; `stations/timezone.py` (D21). `tests/live/test_ghcnh_catalog_live.py`.
**Acceptance:** fixture-based tests (trimmed list + inventory, ~50 stations) for search ranking (exact ID first, then name prefix), nearby ordering and radius, completeness for a hand-checked station-year; time zone for Chicago −6, Madrid +1, Mumbai +5.5, Kathmandu +5.75, Adelaide +9.5, ocean point falls back to `round(lon/15)` with a warning; a second call uses the cache (no HTTP request, asserted with MockTransport); live test passes locally.
**Files:** `src/meteoman/stations/*.py`, `tests/unit/stations/*`, `tests/fixtures/ghcnh/station-list.csv`, `inventory.txt`, `tests/live/test_ghcnh_catalog_live.py`, `scripts/record/ghcnh_catalog.py`.
**Licensing (rev. 1; T31/PR #7):** no change under any option of DATA_LICENSING.md §8 row 1. `StationInfo` carries the country taken from the station ID prefix, which T32 uses; the catalog does not mark stations restricted (source codes are per observation, not per station).
**Deps:** T2. **Parallel:** with T13 (rev. 1 schedule).

### T11 — GHCNh observation adapter ⚠ (live network: NOAA)
**Build:** `sources/ghcnh.py` (`GhcnhAdapter.fetch_year`): download by-year PSV via cache (D8, D10), parse by header, drop source-flagged values (counted), convert units and sky cover, emit raw reports per the raw-report contract of §2.1 (rev. 1): `raw_obs=True`, `obs_time_utc`, `report_type`, variable columns, `precip_period_h`, and `<var>_source_code` for each variable column (per value). 404 for a year → empty frame + warning (not an error). Callers compute UTC years with `keyed_by="valid_time"`, `margin_h=0.5` (D10a); the adapter docstring says so.
**Acceptance:** fixture of 3 days of a US station (USW…) with duplicate, SPECI and SYNOP rows parses to expected values; units asserted against GHCNh doc v1.1.0 Table 1; header with columns in a different order parses identically; a column missing from the file yields NaN for that variable, not an exception; (rev. 1) every variable column has a `<var>_source_code` column carrying that row's `<var>_Source_Code` unchanged; `precip_mm` comes only from `precipitation` with `precip_period_h == 1`, and no `precipitation_N_hour` column is emitted; a 404 year gives an empty frame with the same typed schema; after the caller drops the `*_source_code` columns, the frame passes `preprocess.regularise` (T14) unchanged and a test runs it through; live test fetches one recent year for USW00094846 and checks > 8 000 reports.
**Files:** `src/meteoman/sources/ghcnh.py`, `tests/unit/sources/test_ghcnh.py`, `tests/fixtures/ghcnh/*.psv`, `tests/live/test_ghcnh_live.py`, `scripts/record/ghcnh.py`.
**Deps:** T2, T10 (shares the `tests/fixtures/ghcnh/` folder), T14 (merged; regularise contract). **Parallel:** with T12 or T13.

### T12 — NASA POWER adapter ⚠ (live network: NASA)
**Build:** `sources/power.py`: per-UTC-year request (§2.3), fill value → NaN, stamp → interval end (T4), retries with backoff on 429/5xx (max 3), `available_years` from 2001. Callers compute UTC years with `keyed_by="interval_start"` (D10a). `meta` records the request URL and retrieval time for the citation (DATA_LICENSING.md §8 row 4; text in `report/attribution.py`).
**Acceptance:** fixture (the recorded 2023-06-21 Chicago day, plus a day with fill values) converts to interval-end UTC with the max value in the interval containing 17:53 UTC; request URL built exactly as §2.3 (asserted); 429 then 200 succeeds; three failures raise `SourceUnavailable` (triggers ERA5 fallback in T18); live test fetches 2 days.
**Files:** `src/meteoman/sources/power.py`, `tests/unit/sources/test_power.py`, `tests/fixtures/power/*.json`, `tests/live/test_power_live.py`, `scripts/record/power.py`.
**Deps:** T2, T4. **Parallel:** with T13.

### T13 — ERA5 adapter (CDS time series) ⚠ (credentials, live network)
**Build:** `sources/era5.py`: `CdsClient` protocol + `CdsApiClient` (cdsapi, reads `CDSAPI_URL`/`CDSAPI_KEY` from the environment only; a process-wide lock makes requests sequential), request builder (§2.2), CSV parser (K→°C, Pa, u/v→speed/direction, J/m²→Wh/m², m→mm, cloud 0–1→tenths), grid point actually used recorded in `meta`, elevation estimate (D22). Missing key → `CredentialsMissing` with the variable names in the message. Callers compute UTC years with `keyed_by="valid_time"` for instantaneous and accumulated variables alike (D10a). `meta` records dataset id, DOI and retrieval time for the attribution "Contains modified Copernicus Climate Change Service information [Year]" (DATA_LICENSING.md §8 row 5; text in `report/attribution.py`).
**Acceptance:** fake-client tests with a recorded 3-day CSV fixture; request dict asserted field by field; accumulations labelled as interval end; elevation estimate within 30 m on a synthetic case; no test or log prints the key (a test sets a dummy key and asserts it is absent from captured logs and `meta`); live test (skips without key) fetches 3 days and passes. (rev. 1) `CDSAPI_KEY` is set in the developer and tester sandboxes, so the live test must run there and its pass is part of acceptance; the tester report shows it ran (not skipped) without showing the key.
**Files:** `src/meteoman/sources/era5.py`, `tests/unit/sources/test_era5.py`, `tests/fixtures/era5/*.csv`, `tests/live/test_era5_live.py`, `scripts/record/era5.py`.
**Deps:** T2, T4. **Parallel:** with T12.

### T14 — Regularisation (P2)
**Build:** `preprocess/regularise.py` per §3.2: raw reports → values on the LST grid, with flags `OBSERVED`/`MISSING` and counts of dropped duplicates and multi-report hours.
**Acceptance:** hand-built cases: METAR at :51 lands on the next hour; SPECI closer to the hour wins over METAR only when closer; tie → FM15; synoptic 3-hourly station yields gaps; precipitation is one hourly total, never summed (rev. 1 erratum, §3.2 rule 4), 6-hour totals ignored; works on a +5.5 offset grid.
**Files:** `src/meteoman/preprocess/regularise.py`, `tests/unit/preprocess/test_regularise.py`.
**Deps:** T2, T4. **Parallel:** with T15.

### T15 — Quality control (P4)
**Build:** `preprocess/qc.py` per §3.3 with `QcConfig`; returns cleaned `HourlyData` (+ `qc_failed`) and `QcStats` (counts per variable × month × check).
**Acceptance:** each check has a positive and a negative test; a spike flags only the spike hour; a 0 m/s calm spell of 20 h is not "stuck"; DP 0.3 K above DB is corrected and counted, 2 K above fails; GHI above the limit fails.
**Files:** `src/meteoman/preprocess/qc.py`, `tests/unit/preprocess/test_qc.py`.
**Deps:** T2, T9. **Parallel:** with T14.

### T16 — Gap filling (P5)
**Build:** `preprocess/fill.py` per §3.4: interpolation, ERA5 bias-corrected fill (`BiasModel` per variable × month), month exclusion (`ExcludedMonth(year, month, filled_share)`), `FillStats`.
**Acceptance:** 6-hour gap interpolated, 7-hour gap ERA5-filled; additive bias of +1.5 K recovered within 0.05 K from synthetic overlap; wind ratio bias recovered within 2 %; < 240 overlap hours → uncorrected + warning; wind direction across 350°→10° interpolates through 0°; a month with 25 % filled is excluded and one with 15 % is not; counts per variable/month match flags.
**Files:** `src/meteoman/preprocess/fill.py`, `tests/unit/preprocess/test_fill.py`.
**Deps:** T2, T4.

### T17 — Derived quantities (P6, P7)
**Build:** `preprocess/derive.py`: RH, WB, W, h (T3); station pressure from sea-level/altimeter or elevation; solar split/closure/night zeroing/illuminance/extraterrestrial (T9); IR; sky cover defaults; `preprocess/ground.py` (D16).
**Acceptance:** every EPW core field is non-NaN after derive on a synthetic history with gaps already filled; GHI ≈ DNI·cos z + DHI holds for all daytime hours; night solar is exactly 0; ground temperatures for a synthetic sinusoidal year match the Kusuda formula within 0.05 K; derived columns flagged `DERIVED`.
**Files:** `src/meteoman/preprocess/derive.py`, `ground.py`, `tests/unit/preprocess/test_derive.py`, `test_ground.py`.
**Deps:** T3, T9.

### T18 — History pipeline, source registry and fakes
**Build:** `sources/registry.py` (`SourceRegistry.from_settings`: real adapters, or fakes when `METEOMAN_FAKE_SOURCES=1`), `sources/fake.py` (fixture/synthetic-backed adapters + fake catalog with 3 stations), `pipeline/history.py` (`build_history` §1, station and reanalysis modes, POWER → ERA5 solar fallback, `HistoryStats`, progress callbacks with stages `fetch`, `regularise`, `qc`, `fill`, `derive`), `tests/support/synth.py`. (rev. 1) UTC years per source via D10a (`keyed_by`, GHCNh margin 0.5 h); GHCNh frames have their `*_source_code` columns removed before `regularise` (§2.1; any licence filter is T32's).
**Acceptance:** end-to-end offline test (fake adapters fed by the committed fixtures) for a 3-day station-mode history: values at observed hours equal the regularised GHCNh values; fill counts reported; reanalysis mode produces no `OBSERVED` flags (all `SOURCE_GRIDDED`) and a `REANALYSIS_SMOOTHS_EXTREMES` warning; POWER failure → ERA5 solar with `SOLAR_FALLBACK_ERA5` warning; pre-2001 year uses ERA5 solar; station mode with long gaps and no CDS key fails with `CredentialsMissing` right after the station fetch (no other source is called), and a gap-free request succeeds without a key; progress fractions are monotonic and end at 1.0.
**Files:** `src/meteoman/sources/registry.py`, `fake.py`, `src/meteoman/pipeline/*.py`, `tests/support/synth.py`, `tests/unit/pipeline/*`.
**Deps:** T10–T17.

### T19 — Report model and renderers (G6, W4, AC8)
**Build:** `report/model.py` (pydantic `Report`, `schema_version: 1`: job, site, mode, sources with licence/attribution/citation/retrieval, software versions (meteoman, python, numpy, pandas, pvlib, EnergyPlus version targeted), QC stats, fill stats per variable × month, excluded months, solar sources per year + decomposition model, TMY section, design-day section, outputs with sha256, warnings `[{code, message}]`), `report/attribution.py` (texts for GHCNh, ERA5, POWER, timezonefinder/ODbL, OSM), `report/markdown.py`.
**Acceptance:** JSON schema snapshot test (`Report.model_json_schema()` committed as `schemas/report.schema.json` and compared); Markdown golden test for a populated example; every warning code in `report/codes.py` has a human message; attribution text for each used source appears in both renderings.
**Files:** `src/meteoman/report/*.py`, `schemas/report.schema.json`, `tests/unit/report/*`.
**Report contract for producers (rev. 1; T19/PR #18; binding on T20, T22, T24, T26, T27):**
1. `job.request` holds `JobRequest.model_dump(mode="json")` verbatim. Do not flatten it or add derived keys.
2. `Report.mode` is the effective mode after defaulting, `"station"` or `"reanalysis"`, for amy/tmy/ddy (JobRequest.mode is optional). It is `None` only for `ddy_upload`.
3. Floats must be finite. Producers omit missing values; they never write NaN or inf, because the build raises.
4. Licence and attribution text come only from `report/attribution.py`. Internal document references stay in comments and `todo`.
5. In `report.schema.json`, `request` appears as an unconstrained `{}`. T26 may tighten it to a `$ref` to the JobRequest schema (optional). T27 must not rely on its shape for type generation.
6. (T7/PR #11, SPEC D5) The design-day section reports h_p for enthalpy days whichever humidity type the DDY wrote (§3.7 enthalpy-day encoding).
**Deps:** T2. **Parallel:** with any of T9–T17.

### T20 — AMY product (A1, A2)
**Build:** `products/common.py` (EPW header assembly: LOCATION from `Site`, COMMENTS 1 = sources + attribution summary, COMMENTS 2 = processing summary, ground temps; output naming `MeteoMan_AMY_<siteid>_<year>.epw`; zip bundling with `report.json`/`report.md`), `products/amy.py` (`run_amy(request, registry, settings, progress) -> ProductResult`): one EPW per calendar year, partial first/last years with DATA PERIODS, zip when > 1 file. (rev. 1; T5/PR #9) `run_amy` passes `leap=calendar.isleap(year)` to `epw.build.from_hourly` explicitly (its default, "the data contains Feb 29", is the EPW dictionary's definition); replace the private `epw.build.local_fields` with `timegrid.epw_fields` (one conversion path, §3.1) and keep the existing writer tests green.
**Acceptance:** with fake sources: a 2023-03-15→2024-02-10 request gives two EPWs (2023 partial from 3/15, 2024 partial to 2/10, leap flag Yes for 2024) + report + zip; full-year output has 8760 rows, no NaN in core fields, values at `OBSERVED` hours equal the regularised source values at EPW precision (AC1 offline); COMMENTS contain all attributions; files pass `read_epw` validation; report lists fill counts and warnings; the report follows the T19 report contract (rev. 1), with `job.request` verbatim and `mode` the effective mode.
**Files:** `src/meteoman/products/__init__.py`, `common.py`, `amy.py`, `tests/unit/products/test_amy.py`, `src/meteoman/epw/build.py` (rev. 1).
**Deps:** T5, T6, T18, T19.

### T21 — TMY3 selection (T2 of the spec, AC3)
**Build:** `tmy/method.py` (`TypicalYearMethod` protocol, `TmyConfig` with weights), `tmy/fs.py` (daily indices, CDFs, FS, WS), `tmy/tmy3.py` (pre-selection, mean/median ranking, persistence, selection; `TmySelection` with per-month candidates, WS, ranks, persistence results, chosen year).
**Acceptance:** FS of identical distributions is 0 and of disjoint ones is 1 (rev. 1; T21/PR #13: FS is the candidate-point statistic of W&M eq. 1, p. 11; the `disjoint = 1` override in `fs.py` stays, and pooled selection never reaches it because the pool contains the candidate); hand-checked fixture (`tests/fixtures/tmy/handcheck.json`, 6 years × 1 month of daily indices with expected FS/WS computed in a spreadsheet and committed as a CSV) reproduces every FS and WS to 1e-9; the 5 candidates and ranking match; persistence excludes the candidate with the longest run, the one with strictly the most runs (a tie excludes none), and one with zero runs in three crafted cases; (rev. 1) a DNI-only persistence case changes the chosen year; days are grouped by the hour-24 rule of §3.6; fallback to first-ranked when all excluded; excluded months never appear as candidates or in the long-term CDF; weights configurable and validated (sum 1).
**Files:** `src/meteoman/tmy/method.py`, `fs.py`, `tmy3.py`, `tests/unit/tmy/*`, `tests/fixtures/tmy/*`.
**Deps:** T2. **Parallel:** with T23 (and with any T9–T19).

### T22 — TMY product (T1, T3–T5 of the spec)
**Build:** `tmy/assemble.py` (splice, smoothing §3.6, Feb 29 removal, re-derive), `products/tmy.py` (`run_tmy`): year-range validation (< 3 usable years → `RequestRejected`; < 10 → `FEW_YEARS` warning), EPW with source years per month, COMMENTS list of selected years, report TMY section.
**Acceptance:** 8760 rows always (including ranges with leap years); selected year per month in COMMENTS 2 and report; smoothing: DB across a boundary with a 6 K step becomes monotone over the 12 hours, solar unchanged byte for byte; 2-year range rejected with a clear message; 5-year range warns; output passes `read_epw` validation; the report follows the T19 report contract (rev. 1).
**Files:** `src/meteoman/tmy/assemble.py`, `src/meteoman/products/tmy.py`, `tests/unit/tmy/test_assemble.py`, `tests/unit/products/test_tmy.py`.
**Deps:** T20, T21.

### T23 — Design-day statistics (D2, D3, D7; AC5 unit part)
**Build:** `design/stats.py` per §3.7: eligible hours, percentiles, coincident means with band widening, PCWD, daily ranges, `DesignStats` rows, `to_csv()`.
**Acceptance:** known-answer fixtures: uniform integer DB 1..1000 in one month gives the expected `numpy.quantile` values for 0.4/1/2 % and 99.6/99 %; constructed coincident sets give exact MCWB/MCDB; band widening triggers and is reported; daily range from crafted days equals the hand value; excluded months and non-observed hours are not used; CSV columns exactly as §3.7; percentile sets configurable.
**Files:** `src/meteoman/design/stats.py`, `tests/unit/design/test_stats.py`, `tests/fixtures/design/*`.
**Deps:** T3 (and T2). **Parallel:** with T21.

### T24 — DDY products (history and upload) (D1, D4–D7, AC6)
**Build:** `design/days.py` (stats → `DesignDay` per §3.7 including D24), `products/ddy.py` (`run_ddy` from history; `run_ddy_upload` from an uploaded EPW via T6 with the typical-year warning `TYPICAL_YEAR_INPUT`), outputs `.ddy` + `_design_stats.csv` + report.
**Acceptance:** 12 months × (3 cooling DB + 3 cooling enthalpy + 2 heating DB + 2 heating enthalpy) = 120 design days by default; heating DB day: minimum of the EnergyPlus default-multiplier profile equals T_p within 0.05 K and the humidity ratio equals W(T_p, MCWB) within 1e-5; cooling enthalpy day's peak-hour enthalpy equals h_p within 100 J/kg; (rev. 1, SPEC D5 as amended by PR #25) enthalpy days whose value lies outside 0–130000 J/kg are written as `HumidityRatio` = W(Max DB, h) with the DDY comment line, keep their name, and the CSV still holds h_p; a test covers a cold-site heating enthalpy day (h < 0) and the eplus check accepts it; uploads use the T24 eligibility policy of §3.7 (explicit rule, stated in the report, `?9` values never relabelled `OBSERVED`), proven with a real-style `?9` fixture; the report follows the T19 report contract (rev. 1, `mode` is `None` for `ddy_upload`); typical-year upload fixture produces a DDY and the warning; a non-typical AMY-style upload has no warning; `scripts/eplus_check.py` accepts the generated DDY (eplus marker test added to `tests/eplus/`).
**Files:** `src/meteoman/design/days.py`, `src/meteoman/products/ddy.py`, `tests/unit/design/test_days.py`, `tests/unit/products/test_ddy.py`, `tests/eplus/test_ddy_eplus.py`.
**Deps:** T6, T7, T8, T18, T19, T23.

### T25 — Job store and runner (W2)
**Build:** `jobs/store.py` (SQLite at `$METEOMAN_JOBS_DIR/jobs.sqlite`: id (uuid4), product, request JSON, state `queued|running|succeeded|failed|expired`, stage, progress, error, warnings, created/started/finished/expires UTC), `jobs/runner.py` (`ProcessPoolExecutor`, progress written back through a `multiprocessing` queue, crash → `failed` with message; on startup, `running` jobs from a previous process → `failed: interrupted`), `jobs/retention.py` (delete job dirs and mark `expired` after `METEOMAN_RETENTION_DAYS`; runs at startup and hourly).
**Acceptance:** with a dummy product function: queued → running → succeeded with monotonic progress; exception → failed with the message and no traceback leak in `error` (traceback logged server-side); restart recovery; retention deletes only directories under the jobs dir whose job is expired (test guards against deleting anything else, including `._*` files' parents outside the jobs dir).
**Files:** `src/meteoman/jobs/*.py`, `tests/unit/jobs/*`.
**Merged (PR #20).** Queued jobs found at `start()` are replayed (accepted behaviour). Follow-ups (a)–(c) are listed under T26.
**Deps:** T2. **Parallel:** with T20–T24.

### T26 — HTTP API (W1–W3 server side)
**Build:** `api/app.py` (`create_app(settings)`), `api/schemas.py` (`JobRequest` per below, `JobStatus`, `StationOut`, `UploadOut`), routes:
- `GET /api/health`, `GET /api/config` (tile URL/attribution, defaults, which sources are configured, `cds_configured: bool` — never the key)
- `GET /api/stations?q=&limit=`, `GET /api/stations/nearby?lat=&lon=&radius_km=&limit=`, `GET /api/stations/{id}`
- `POST /api/uploads` (multipart EPW ≤ 10 MB → validation; `{upload_id, site, years, typical: {is_typical, reasons}}` or 422 with the T6 message)
- `POST /api/jobs` (`JobRequest`) → `202 {job_id}`; `GET /api/jobs/{id}`; `GET /api/jobs/{id}/files/{name}`; `GET /api/jobs/{id}/bundle.zip`
- static `frontend/dist` at `/` when present.

`JobRequest`: `{product: "amy"|"tmy"|"ddy"|"ddy_upload", location: {station_id} | {lat, lon, elevation_m?, tz_offset_h?, name?}, mode?: "station"|"reanalysis", period: {start, end} (dates, AMY) | {start_year, end_year} (TMY/DDY), upload_id? (ddy_upload), options?: {short_gap_hours, max_fill_share, tmy_weights, cooling_percentiles, heating_percentiles, clearness, decomposition}}`. Limits: AMY ≤ 30 years, TMY/DDY ≤ 40 years.
**Acceptance:** TestClient tests with fake sources for every route, including: AMY/TMY/DDY/DDY-upload jobs reach `succeeded` and their files download; path traversal in `{name}` → 404; malformed EPW upload → 422 with the line-specific message; invalid request (e.g. TMY with 2 years, lat 95) → 422; `GET /api/config` never contains `CDSAPI_KEY`; the job-runner rules and follow-ups (a)–(c) above have their tests; reports follow the T19 report contract (rev. 1); OpenAPI schema committed as `schemas/openapi.json` and compared in a test (the front end generates types from it).
**Files:** `src/meteoman/api/*.py`, `src/meteoman/__main__.py` (`python -m meteoman serve`), `schemas/openapi.json`, `tests/unit/api/*`; (rev. 1, T25 follow-ups) `src/meteoman/jobs/runner.py`, `tests/unit/jobs/*`, `docs/tasks/t_231bac5c/OWNER_GUIDE.md` (T25 owner guide).
**Job runner rules (rev. 1; T25/PR #20):**
- Call `JobRunner.start()` exactly once per process, in the app lifespan. Do not retry after a failed start; a failed lifespan ends the process.
- Call `JobRunner.shutdown()` only after the server has drained its requests (uvicorn finishes in-flight requests before lifespan shutdown).
- One server process owns a jobs database.
- Queued replay on start is accepted T25 behaviour.
- Public `error` message policy (from T25 item 4): T26 decides and documents what the API returns in `JobStatus.error`. Raw diagnostics stay in the server log; a message that carries a stack dump falls back to a short summary. Add a regression with a wrapped diagnostic.

**T25 follow-ups, done in this card (small, not gating T25):**
- (a) `_unwind`/`start()`: once the lock is released, wait for a detached generation that already had work dispatched to it (`close(True)`), or have the next `start()` wait until that generation has stopped. Add a gated regression that aborts replay after a product has begun.
- (b) `_dispatch_inner`: when no generation exists at handoff, choose one documented outcome: either fail the job, matching what `shutdown` does to cancelled pending jobs, or leave it `queued` on purpose for replay. Add the barrier test (pause `submit()` after the insert, run `shutdown()`, resume).
- (c) Narrow the T25 owner-guide line "A `start()` that fails halfway undoes itself" (`docs/tasks/t_231bac5c/OWNER_GUIDE.md`) to match (a).
**Deps:** T10, T20, T22, T24, T25.

### T27 — Front-end scaffold and CI update
**Build:** `frontend/` (Vite + React + TS, strict mode), `package.json` with every front-end dependency from §5 (D2), `package-lock.json`, `.nvmrc` (24), ESLint config, vitest + jsdom setup, `src/api/types.ts` generated from `schemas/openapi.json` with `openapi-typescript` (`npm run gen:types`) and a CI check that it is up to date, `src/api/client.ts`, app shell with the step layout (W1), Vite dev proxy. CI: add setup-node (cache npm, `cache-dependency-path: frontend/package-lock.json`), `npm ci`, lint, typecheck, vitest, build, `license-checker-rseidelsohn --production --onlyAllow …` (§5) to the existing `ci` job.
**Acceptance:** still exactly one job `ci` with ≤ 15 min; `npm run build` output served by `python -m meteoman serve` at `/`; a vitest test renders the shell; type generation is deterministic and CI fails if `types.ts` is stale; licence check passes and fails on a fake `GPL-3.0` entry (unit test of the wrapper script or documented probe in the PR); (rev. 1, T19 report contract item 5) types come from `schemas/openapi.json` only, and nothing relies on the shape of `request` in `schemas/report.schema.json`.
**Files:** `frontend/**`, `.github/workflows/ci.yml`, `README.md`.
**Deps:** T26. Touches `ci.yml`: not in parallel with T8.

### T28 — Front end: location and stations (F1, W1 steps 1–2)
**Build:** search box (debounced `GET /api/stations?q=`), Leaflet map (click → lat/lon, markers for nearby stations, tile URL/attribution from `/api/config`), lat/lon entry, station list with POR and completeness bars, "use reanalysis at this point" choice, attribution footer.
**Acceptance:** vitest tests with a mocked API client: search results render and selecting one sets the location; map click (Leaflet map instance mocked) sets lat/lon and loads nearby stations; invalid lat/lon entry shows an error; reanalysis choice shows the extremes warning text (F3).
**Files:** `frontend/src/features/location/**`, `frontend/src/components/**`.
**Deps:** T27.

### T29 — Front end: product, options, run, progress, downloads, upload (W1 steps 3–7, W2, W3)
**Build:** product picker (AMY/TMY/DDY/DDY-from-upload), date/year range with defaults (TMY/DDY: last 15 complete years), options panel (percentiles, clearness, gap settings, TMY weights), upload with validation result and typical-year warning, run → poll job every 1.5 s with stage + progress bar, download list (files + zip), report summary (warnings, attribution, TMY months, excluded months) from `report.json`.
**Acceptance:** vitest tests: each product builds the expected `JobRequest`; < 3 years blocks submit, < 10 years shows a warning; polling stops on succeeded/failed and shows the error; typical-year upload shows the prominent warning (D1); downloads link to `/api/jobs/{id}/files/...`.
**Files:** `frontend/src/features/job/**`, `frontend/src/features/upload/**`.
**Deps:** T28.

### T30 — End-to-end UI test and demo mode (AC9)
**Build:** `frontend/e2e/flow.spec.ts` (Playwright): start `METEOMAN_FAKE_SOURCES=1 python -m meteoman serve` with a temp data dir, search a fake station, run AMY, TMY and DDY, download files, upload a fixture EPW → DDY; `npm run e2e`; README "Demo mode" section.
**Acceptance:** `npm run e2e` passes locally (tester records the browser used; Firefox under `xvfb-run` is acceptable in the sandbox); downloaded EPW passes `read_epw`; not added to CI.
**Files:** `frontend/e2e/**`, `frontend/playwright.config.ts`, `README.md`.
**Deps:** T29.

### T31 — Data-licensing review (§9 question 1) — docs only
**Build:** `docs/DATA_LICENSING.md`: NASA POWER terms (quote and link the POWER referencing page, AWS registry licence, Earthdata forum statement), ERA5 CC-BY 4.0 terms and the exact attribution, GHCNh/NOAA policy for non-US data (current NCEI wording on WMO Res. 40 for GHCNh, the GHCNh `Source_Code` table, which sources are national met services), timezonefinder/ODbL and OSM. For each, a verdict (allowed / allowed with conditions / unclear) and options for unclear cases: (a) allow all, with a notice; (b) station mode only for US stations and sources marked unrestricted, others reanalysis mode; (c) exclude restricted source codes per variable. Recommendation for the owner. Also include a letter template to NCEI if their written answer is needed.
**Acceptance:** every claim has a link and access date; the document ends with a decision table for the owner. No code. (Docs-only: CI skipped by design.)
**Files:** `docs/DATA_LICENSING.md`.
**Deps:** none (can run any time; suggested early, alongside T2–T5).

### T32 — Enforce the licensing decision ⚠ (restricts or excludes data)
**Build:** after the owner records a decision on T31: `stations/restrictions.py` driven by `src/meteoman/data/restrictions.toml` (e.g. allowed country codes or GHCNh source codes per variable); catalog marks restricted stations; station mode on a restricted station is refused or falls back to reanalysis per the decision; UI shows why; report notes it.
**Acceptance:** per the owner's decision, with tests on fixtures for an allowed and a restricted station; API and UI behaviour covered by tests; no change when the decision is "allow all" except the notice text.
(rev. 1; T31/PR #7) `_Source_Code` is a property of each observation, not of the station, and the station list carries none. Under 1(b) or 1(c), enforcement filters on the `<var>_source_code` columns T11 keeps, not on a catalog mark; the architect fixes the mechanism in this card once the owner has decided. The notice names each CC BY provider (codes 88, 158, 253, 272, 297, 331, 332).
**Files:** `src/meteoman/stations/restrictions.py`, `src/meteoman/data/restrictions.toml`, catalog/pipeline/API/UI touch points.
**Deps:** T31 + owner decision, T26, T29.

### T33 — Reference-station validation (AC1, AC2, AC5 owner pack, AC7 on real data) ⚠ (live services with credentials)
**Build:** `scripts/validate_reference.py --stations … --out "$METEOMAN_EXTERNAL_DIR/validation/<date>"`: runs real AMY (one year), TMY (2008–2022) and DDY for the three reference stations (Q4); checks AC1 (parse, row count, no missing core fields, equality with regularised observations at observed hours); AC2 comparison against the owner-approved independent TMY files placed in `$METEOMAN_EXTERNAL_DIR/comparison/` with tolerances below; AC7 on clear days; writes `docs/VALIDATION.md` (numbers only, no third-party data) and, for the US station, a CSV of MeteoMan monthly cooling DB 0.4 % values for the owner's manual check against published monthly design conditions (AC5; no ASHRAE data in the repo). `tests/external/test_validation_outputs.py` re-checks a stored run (skips without the drive).
(rev. 1, owner decisions of 2026-12-11/12) Non-US reference stations (Frankfurt, Singapore) run in reanalysis mode under the Cleanup 8 owner decision A (`non_us_station_mode=false`). The ERA5 adapter needs `CDSAPI_KEY` set even on cache hits, so `check` needs a real or placeholder key; a placeholder works only when the ERA5 cache is complete (on a cache miss `check` contacts CDS and authentication fails).
**AC2 tolerances** (per month, MeteoMan TMY vs independent TMY): monthly mean DB |Δ| ≤ 1.5 K and mean over 12 months of |Δ| ≤ 0.8 K; monthly mean dew point |Δ| ≤ 2.0 K and 12-month mean |Δ| ≤ 1.0 K; monthly GHI total |Δ| ≤ 15 % for months with ≥ 20 kWh/m² (else ≤ 3 kWh/m²) and annual GHI total |Δ| ≤ 8 %.
(rev. 1, owner decisions A2, Q-D and C1 of 2026-12-11/12) **A2:** the release-gate AC2 is the same-year criterion: each independent-TMY month is compared with MeteoMan's history for the same month in the TMYx source year, with the tolerances unchanged (DB 1.5/0.8 K, dew point 2.0/1.0 K, GHI 15 % or 3 kWh/m², annual 8 % over the comparable months). The typical-year TMY vs TMYx table stays in `docs/VALIDATION.md` as a diagnostic only. **Q-D:** at least 6 of the 12 months must be comparable, else the station is *not evaluable* (not a pass). **C1:** station-months the owner waived are kept as failed months in a named waiver list (today only Chicago GHI February 2011: TMYx clear-sky-like irradiance on overcast snow days) and the station reads "PASS with N waived month(s)"; the raw `pass_months` is stored apart from `pass_months_after_waivers`.
**AC7 (real data, owner decision B2, 2026-12-11):** on clear days (daily GHI ≥ 0.65 × daily extraterrestrial horizontal radiation) over the whole history, the mean over those days of the centroid of hourly GHI minus the centroid of hourly extraterrestrial horizontal radiation must be within ±10 min, limits included, judged on the unrounded mean (the 2-decimal value is for display only). At least 20 clear days are needed, else *not evaluable*. The former peak-hour rule (peak-GHI hour = hour containing solar noon LST on ≥ 90 % of days, excluding days whose solar noon is within 10 min of an hour boundary) is kept as a diagnostic only.
**Acceptance:** the script runs end to end for all three stations; `docs/VALIDATION.md` reports pass/fail per criterion with the numbers; any failure is explained (source bias, station gaps) and raised to the owner rather than tolerances being changed; all outputs and comparison files stay on the drive; `scripts/eplus_check.py` passes on all generated EPW/DDY files.
**Files:** `scripts/validate_reference.py`, `docs/VALIDATION.md`, `tests/external/*`.
**Deps:** T24, T26 (and T13 live access). Needs Q2–Q4 answered.

### T34 — Container and run documentation
**Build:** multi-stage `Dockerfile` (node build of `frontend/` → python:3.12-slim with uv, non-root user, `METEOMAN_DATA_DIR=/data` as a volume, no credentials baked in), `.dockerignore` (excludes `external`, `.venv`, `node_modules`), README "Run" section (local and container; env vars from §4; attribution notice).
**Acceptance:** `docker build` succeeds and `docker run -e METEOMAN_FAKE_SOURCES=1 -v <tmp>:/data -p 8000:8000` serves the UI and `/api/health`; image contains no `.env`, no `external/`; documented `CDSAPI_KEY` passing via `-e`.
**Files:** `Dockerfile`, `.dockerignore`, `README.md`.
**Deps:** T27 (better after T30).

### Licensing alternatives (rev. 1; DATA_LICENSING.md §8 row 1 not yet decided)
T10–T13 are written for the recommended answers: row 1 **(b)** (US stations, plus non-US stations only where every value used is open-access or CC BY; the rest from reanalysis), row 2 exclude source 357, rows 4–6 attribution as listed. Those answers change no T10–T13 text; enforcement is T32. If the owner picks differently:
- **1(a) allow all, with a notice:** T10–T13 unchanged. T11 still keeps `<var>_source_code` (cheap, and the report can list sources). T32 shrinks to the notice text in the report, EPW COMMENTS and UI; no filtering.
- **1(c) exclude restricted source codes per variable:** T10–T13 unchanged. T32 filters values by `<var>_source_code` per variable (removed values become `MISSING` and are filled per §3.4) instead of switching non-US stations to reanalysis.
- Row 2 or rows 4–6 answered differently: no T10–T13 change; only T32 and the texts in `report/attribution.py`.

### Schedule (at most two cards at once)
(rev. 1) **Merged:** T1–T9, T14–T17, T19, T21, T23, T25, T31.

| Wave | Remaining cards (parallel pairs share no files) |
|---|---|
| 1 | T10 ⚠ ∥ T13 ⚠ (ERA5 live risk R1/R2 checked first now that `CDSAPI_KEY` is set) |
| 2 | T11 ⚠ ∥ T12 ⚠ |
| 3 | T18 |
| 4 | T20 |
| 5 | T22 ∥ T24 |
| 6 | T26 (includes the T25 follow-ups) |
| 7 | T27 |
| 8 | T28 ∥ T33 ⚠ |
| 9 | T29 ∥ T34 |
| 10 | T30, then T32 ⚠ after the owner's T31 decision |

T20 runs alone because T24 also writes under `src/meteoman/products/`, which T20 creates.

Hotspots to keep sequential: `.github/workflows/ci.yml` (T27; T1 and T8 merged), `pyproject.toml`/`uv.lock` (T1 only), `frontend/package.json` (T27 only), `README.md` (small appended sections; rebase conflicts are trivial), `sources/registry.py` (T18 only).

---

## 9. Release gate (before any public release; not before development)

Public release requires all of:
1. **Data licensing (spec §9 Q1):** T31 merged, the owner's decision recorded in `docs/DATA_LICENSING.md`, and T32 merged implementing it. NASA POWER commercial terms confirmed; GHCNh non-US handling decided.
2. **Attributions** for GHCNh, ERA5, NASA POWER, OSM and timezonefinder data appear in EPW COMMENTS, the report and the UI (checked in T33 outputs).
3. **Validation:** `docs/VALIDATION.md` (T33) passes AC1, AC2, AC4, AC7, and the owner has done the AC5 manual comparison. Here AC2 means the same-year criterion under A2/Q-D, with owner-waived months recorded as waived failures (C1), and AC7 means the centroid criterion under B2. T33 met this at PR #48 head e98728f; the AC5 manual comparison by the owner is still open.
4. **Licence checks** green in CI for Python and npm with no unreviewed overrides.
5. **Hosting** (spec §9 Q2) decided, including a map-tile provider whose terms allow the expected traffic (R5).

---

## 10. Revision 1 change log

Revision 1 changes only the plan text. Each entry gives the source of the note.

| # | Where | Change | Source |
|---|---|---|---|
| 1 | §5 | Python dependency tables match `uv.lock` on main (timezonefinder 9.2 pulls flatbuffers, timezonefinder-data and cffi MIT-0, not h3; fastapi pulls opentelemetry-api, annotated-doc and typing-inspection; numpy's compound licence; dev transitive packages). | T1/PR #4 |
| 2 | §3.1, D10a, §1 acquire step, §2.1–§2.3, T11–T13, T18 | g = (−tz) mod 1; `_offset` has whole-second precision; `to_lst`/`from_lst` are the single conversion path; per-source UTC-year keying (POWER `interval_start`; ERA5 and GHCNh `valid_time`; GHCNh margin 0.5 h). | T4/PR #8, T15/PR #21 |
| 3 | §2.1, §2.2 | Cache location keys: GHCN station ID; point rounded to 0.01° as `{lat:+.2f},{lon:+.2f}`. | T2/PR #5 |
| 4 | §3.5 | Near-0 °C wet bulb: water root preferred; round-trip criterion relaxed for \|WB\| < 1 °C. | T3/PR #6 |
| 5 | §3.1, T20 | T20 replaces `epw.build.local_fields` with `timegrid.epw_fields` and passes `leap=calendar.isleap(year)`. | T5/PR #9 |
| 6 | §1 DDY-from-upload, §3.7, T24 | Upload eligibility: `?9` → `MODELLED`, never relabelled `OBSERVED`; T24 defines, reports and tests the policy; T23's default stays. | T6/PR #10, T23/PR #14 |
| 7 | header, §3.7, T7, T19, T24 | Enthalpy days: `Enthalpy` within 0–130000 J/kg, else `HumidityRatio` = W(Max DB, h) with a DDY comment; name and CSV h_p unchanged; W outside [0, 0.03] raises `ValueError`. Consistent with SPEC D5 as amended. | T7/PR #11, PR #25 |
| 8 | §6, §7 | CI caches the extracted EnergyPlus install, keyed by version, not the tarball. | T8/PR #22 |
| 9 | §3.5 | Closure unchecked at midpoint zenith ≥ 85°; night tolerance with its scoped guarantee. | T9/PR #12 |
| 10 | §1 `SourceData`, §2.1, §3.2, T11, T14 | Raw-report contract for T11 (typed columns, `FM15`/`FM16`/`FM12` spelling, `precip_mm` only from `precipitation` with `precip_period_h = 1`, typed empty frame). §3.2 erratum: precipitation is one hourly total, never summed; the duplicate key ignores report type. | T14/PR #17 |
| 11 | §2.1, T10, T11, T32, §8 licensing subsection | T11 keeps `<var>_source_code` per value; T10 unchanged; T10–T13 written for recommended options 1(b), 2 and 4–6; what changes under 1(a)/1(c) listed. | T31/PR #7 |
| 12 | §3.3 | QC: first check wins; step = spike (plateau and missing neighbour pass); consistency sees only surviving values; inclusive DP band with float tolerance; LST-month counts via `to_lst`. | T15/PRs #19, #21 |
| 13 | §3.4 | An absent core column counts as non-`OBSERVED`; only finite values enter bias models and fills. | T16/PR #16 |
| 14 | §3.5, D16 | Solar flag rule; soil diffusivity time unit (0.0557418 m²/day). | T17/PR #15 |
| 15 | T19, T20, T22, T24, T26, T27 | Report contract for producers (`job.request` verbatim, effective `mode`, finite floats, licence text only from `report/attribution.py`, `request` unconstrained in the schema). | T19/PR #18 |
| 16 | §3.6, T21 | Hour-24 day rule; candidate-point FS; `dni_low` persistence; unique-maximum most-runs rule; rank-sum, tiebreaks and linear quantile recorded as project conventions. | T21/PR #13 |
| 17 | §3.7 | PCWD convention (centred sectors, 360 for north, northernmost tie, direction's own flag); 20-hour daily-range count from the eligible pool; enthalpy rows give the range in DB. | T23/PR #14 |
| 18 | T25, T26 | Runner rules (`start()` once in the lifespan, no retry; shut the runner down only after the server drains; one process per jobs DB; queued replay accepted); follow-ups (a)–(c); public `error` message policy belongs to T26. | T25/PR #20 |
| 19 | §2.2, T13, §8 schedule | `CDSAPI_KEY` is set in the developer and tester sandboxes, so the T13 live test runs there. | owner note 2026-12-09 |
| 20 | §8 schedule | Merged tasks marked; remaining cards rescheduled with at most 2 at a time. | plan-revision card |
| 21 | T1 (CI), T20, T33 | CI timeout raised to 15 min (owner, 2026-12-12). The last T33 run took 9m44s of 10. | owner decision, card t_31f21eb0 |
| 22 | T33, §9.3 | Owner decisions A2/B2 (2026-12-11), Q-D and C1 (2026-12-12), and the T33 follow-ups of Cleanup 9 (owner, 2026-12-12: "plan updates are approved"): AC2 is the same-year criterion with at least 6 comparable months and a named waiver list; AC7 is the clear-day centroid within ±10 min (peak-hour kept as a diagnostic); non-US stations run in reanalysis mode; a placeholder CDS key works only with a complete ERA5 cache; §9.3 wording. | T33 architect accept, card t_5b7233e7 (PR #48) |
| 23 | header, Part II (§11–§20) | Part II added: the v1.1 DDY viewer plan (SPEC §10, V1–V7, AC10–AC13), tasks T35–T42. Part I text unchanged. | plan card t_51d10ec9 (PR "Plan: DDY viewer (v1.1)") |

---
---

# Part II — v1.1: DDY viewer (SPEC §10)

Status: draft for owner approval (2026-12-14). Spec base: SPEC.md §10 on main 1cc0c3a (PR #51 owner choices 1a, 2a, 3b; PR #53 V7 CSV download). Part I rules carry over unchanged: if this part and SPEC.md disagree, SPEC.md wins; §8 notation (Deps, ⚠, Lint, tests); at most two cards at once; dependencies only from §5 (V6: **no new Python or npm package**; the npm set is frozen since T27); CI is the single `ci` job of T1 with a 15-minute limit.

## 11. Scope and owner choices

| Spec item | What it means for the build |
|---|---|
| V1 (1a) | The viewer lives in the existing web tool. It has two entry points: a "View design days" button on the result of every finished `ddy` or `ddy_upload` job, and an "Open a .ddy file" button in the header. |
| V2 (2a) | Each design day gets a parameter table with every IDD field (§14.2). If the day's options are supported (§13.5), it also gets a 24-hour chart and an hourly table. |
| V3 (3b) | Annual days come first. Monthly days follow inside an expander, grouped by month and then by type and percentile. The annual rule is in §14.3. |
| V4 | An in-house reader, `ddy/reader.py`, sits beside the writer. It is strict about values, lenient about formatting, and every error names a line (§12.3). |
| V5 | Opened files are stored and purged exactly like EPW uploads, on the local server only (§15). |
| V6 | The chart is in-house React SVG. No new packages. |
| V7 | CSV of the profiles, for one day or for all days (§15.3). |
| Out of scope (§10.5) | Editing days, writing DDYs from the viewer, comparing two DDYs, annual design conditions in MeteoMan's own output, building loads. |

The ERA5 batching change (§10.6, card t_0aa5ed75) is independent of this part and shares no files with it.

## 12. Architecture

```
React ──► "Open a .ddy file" ── POST /api/ddy-files ──────┐
      └─► job result "View design days" ─ GET /api/jobs/{id}/ddy ─┤
                                                            ▼
                              api/ddyview.py (APIRouter, T39)
                                 │ bytes (≤10 MB, as W3)
                                 ▼
             ddy/reader.py  read_ddy() ──► ParsedDdy        (T35)
                                 │
          ┌──────────────────────┼───────────────────────┐
          ▼                      ▼                       ▼
 ddy/order.py classify()  ddy/table.py rows()   ddy/profile.py compute_profile()  (T38, T38, T37)
          └──────────────────────┼───────────────────────┘
                                 ▼
                ddy/view.py build_view() ─► DdyView JSON;  profiles_csv() ─► CSV   (T39)
                                 ▼
 frontend/src/features/ddyview: DdyViewer (T41) ─ ProfileChart (SVG, T40) ─ CSV links
```

Nothing is cached: a view is rebuilt from the stored file on each request. Parsing plus 100 profiles takes milliseconds, and recomputing means a code fix shows up on reload.

### 12.1 Components (new modules; no existing module changes meaning)

| Module | Task | Role |
|---|---|---|
| `ddy/fields.py` | T35 | The IDD field tables for `Site:Location` (5 fields) and `SizingPeriod:DesignDay` (28 fields, A1–A13 and N1–N15 in IDD order): key, IDD name, units, type, default, min/max (with the exclusive flag), choice keys, required flag. Checked against the vendored `tests/fixtures/ddy/designday_idd_26_2.txt`. |
| `ddy/reader.py` | T35 | `read_ddy(bytes | str) -> ParsedDdy`. IDF tokenizer, field validation, line numbers, notes for ignored objects. |
| `ddy/profile.py`, `ddy/eplus_solar.py` | T37 | The 24-hour profile engine (§13). |
| `ddy/order.py` | T38 | Day classification and the V3 order (§14.3–§14.4). |
| `ddy/table.py` | T38 | Parameter-table rows (§14.2). |
| `ddy/view.py` | T39 | Assembles `DdyView`; CSV export (§15.3). |
| `api/ddyview.py` | T39 | An `APIRouter` built by `ddy_router(settings, store, maybe_purge)` and included by `create_app`. This keeps the 492-line `app.py` from growing. |
| `scripts/ddy_profile_check.py` | T36 (capture), T37 (compare) | The AC11 harness (§17). Its CLI works like `eplus_check.py`. |
| `frontend/src/features/ddyview/` | T40–T42 | `ProfileChart.tsx`, `DdyViewer.tsx`, `DdyOpenPanel.tsx`, `api.ts`. |

The existing writer (`ddy/model.py`, `ddy/writer.py`) is not touched. Its `DesignDay` is MeteoMan's constrained output model; the reader needs a general model of any IDD-valid day, so it gets its own types.

### 12.2 Key interfaces (fixed by the task that introduces them; later tasks consume them and change them only with an architect note on the card)

```python
# ddy/fields.py (T35)
@dataclass(frozen=True)
class FieldSpec:
    key: str                 # snake_case, e.g. "max_dry_bulb", "humidity_condition_type", "taub"
    idd_name: str            # "Maximum Dry-Bulb Temperature"
    units: str | None        # IDD SI units: "C", "deltaC", "Pa", "m/s", "deg", "J/kg", "kgWater/kgDryAir", ...
    kind: Literal["alpha", "choice", "integer", "real", "object-list"]
    default: str | float | None
    minimum: float | None; maximum: float | None; maximum_exclusive: bool
    choices: tuple[str, ...]  # IDD spelling
    required: bool
SITE_LOCATION_FIELDS: tuple[FieldSpec, ...]   # 5
DESIGN_DAY_FIELDS: tuple[FieldSpec, ...]      # 28

# ddy/reader.py (T35); exported from meteoman.ddy (only T35 edits ddy/__init__.py)
class DdyParseError(MeteoManError):           # str(e) == f"line {e.line}: {e.message}"
    line: int; message: str
@dataclass(frozen=True)
class FieldValue:
    text: str | None          # exactly as written, whitespace-trimmed; None = blank or omitted
    value: float | int | str | None   # parsed; choices canonicalised to IDD spelling; the default when blank
    is_default: bool          # True when blank/omitted and the IDD default was applied
    line: int | None          # line of the field text; None when omitted
@dataclass(frozen=True)
class ParsedLocation:  line: int; fields: Mapping[str, FieldValue]   # + properties name, latitude, longitude, time_zone, elevation
@dataclass(frozen=True)
class ParsedDesignDay: index: int; line: int; fields: Mapping[str, FieldValue]   # index = 0-based file order; + property name
@dataclass(frozen=True)
class ParsedDdy:
    location: ParsedLocation | None
    days: tuple[ParsedDesignDay, ...]         # file order
    ignored: tuple[tuple[str, int], ...]      # (object type as written, line) of other objects
    notes: tuple[str, ...]                    # human messages: ignored objects, duplicate names, encoding fallback
def read_ddy(data: bytes | str) -> ParsedDdy

# ddy/profile.py (T37)
DEFAULT_RANGE_MULTIPLIERS: tuple[float, ...]  # 24 values, hour 1..24 (§13.1)
@dataclass(frozen=True)
class DayProfile:                             # every series has 24 values, hour-ending 1..24
    dry_bulb_c, wet_bulb_c, dew_point_c, humidity_ratio, ghi_w_m2, dni_w_m2, dhi_w_m2: tuple[float, ...]
    pressure_pa: float                        # the pressure EnergyPlus uses (§13.2)
    pressure_replaced: bool
    humidity_measure: Literal["wet_bulb", "dew_point"]   # dew_point for DewPoint days, else wet_bulb
    notes: tuple[str, ...]
@dataclass(frozen=True)
class NotCharted: reason: str                 # one sentence, shown in place of the chart
def compute_profile(day: ParsedDesignDay, location: ParsedLocation | None) -> DayProfile | NotCharted

# ddy/order.py (T38)
@dataclass(frozen=True)
class DayClass:
    group: Literal["annual", "monthly"]; month: int    # month = the object's Month field
    kind: Literal["cooling", "heating", "other"]
    metric: Literal["db", "enthalpy", "wb", "dp", "wind", "other"]
    percentile: float | None; note: str | None
def classify(day: ParsedDesignDay, location_name: str | None) -> DayClass
def ordered(ddy: ParsedDdy) -> list[tuple[ParsedDesignDay, DayClass]]

# ddy/table.py (T38)
@dataclass(frozen=True)
class TableRow: key: str; label: str; units: str | None; text: str | None; display: str; is_default: bool; line: int | None; note: str | None
def design_day_rows(day: ParsedDesignDay) -> list[TableRow]     # 28 rows, IDD order
def location_rows(loc: ParsedLocation) -> list[TableRow]        # 5 rows

# ddy/view.py (T39)
def build_view(ddy: ParsedDdy, *, filename: str | None) -> dict   # validates as api.schemas.DdyView
def profiles_csv(ddy: ParsedDdy, day_index: int | None) -> str     # None = all days
```

### 12.3 Reader rules (V4, AC12)
- **Syntax that EnergyPlus accepts.** `!` starts a comment that runs to the end of the line; this covers `!-` field comments and full-line comments. Fields are separated by `,` and an object ends at `;`. Spaces, tabs and line breaks (LF, CRLF, CR) may appear around any field. Several fields or objects may share a line, and one field may sit alone on its own line. Object types and choice keys are case-insensitive. Numbers may be written `.4`, `-1.5` or `1.5E+02`. Trailing fields may be left out, and blank fields take the IDD default.
- **Encoding.** `utf-8-sig` is tried first, then `cp1252`, then `latin-1`. A fallback adds a note.
- **Errors (`DdyParseError`, the whole file is rejected, as W3 does for EPW).** Each message names a line:
  - an object without a closing `;` (the message names the object's first line);
  - a non-numeric value in a numeric field;
  - a choice key that the IDD does not list;
  - a value outside the IDD minimum or maximum;
  - an integer field holding a fraction;
  - a day of month that is not valid for its month (non-leap year, the writer's rule);
  - a missing required field (name, month, day, day type, wind speed or wind direction), reported at the object's line;
  - more fields than the IDD defines;
  - more than one `Site:Location`;
  - a file with no `SizingPeriod:DesignDay`, reported at line 1.

  Messages use the IDD field name and units, for example `line 41: Maximum Dry-Bulb Temperature 95 is above the EnergyPlus maximum of 70 C`.
- **Accepted with a note.** Other object types are ignored and listed with their counts. Duplicate day names are allowed. A missing `Site:Location` is allowed, and the days then show "not charted: the file has no Site:Location, which the solar and pressure calculations need".

### 12.4 Decisions (one-line reasons)

| # | Decision | Reason |
|---|---|---|
| V-D1 | The profiles are computed in Python on the server, by porting EnergyPlus 26.2 `WeatherManager.cc` (`SetUpDesignDay` and the daily solar coefficients it uses). | AC11 needs EnergyPlus's own rules, and the server already holds `psychro`. Doing it in one place means the chart, the table and the CSV cannot disagree. |
| V-D2 | The design-day sun position is a port of EnergyPlus's own algorithm. It does **not** use `meteoman.solar.position` or pvlib. | Those use a different solar-position algorithm and a different time convention. AC11 compares hour by hour. |
| V-D3 | Psychrometrics reuse `meteoman.psychro`. There is no second implementation. | The equations are the same ASHRAE ones that EnergyPlus uses. The small differences are covered by the §17 tolerances. |
| V-D4 | The viewer shows the profile at **one timestep per hour**. Hour h (1–24) is the hour ending at h:00 local standard time, as EnergyPlus counts it. | Only this profile depends on the DDY alone. A model with N timesteps per hour reports hourly means of sub-hourly values, which makes that profile a property of the building model. The viewer says so in one line (§16). |
| V-D5 | Only `DefaultMultipliers` is charted for the DB range modifier. Schedule-based range or humidity types, `ZhangHuang` and `Schedule` solar are "not charted", and the note gives the reason. | SPEC V2 lists the supported options. Schedule types need `Schedule:Day` objects, which V4 ignores. |
| V-D6 | DDY uploads use the existing upload directory under `<id>.ddy`, with the same 10 MB cap, the same purge and the same retention setting. | V5 asks for "like an EPW upload". One purge path means one set of rules. |
| V-D7 | The CSV is written on the server (`profiles_csv`). | Formatting and numbers come from the same engine as the JSON, and pytest can test it. The front end only links to it. |
| V-D8 | The V3 order is computed on the server. `DdyView.days` arrives already ordered and grouped. | There is one implementation of the annual rule, and the front end stays a renderer. |
| V-D9 | AC11 runs in the existing CI EnergyPlus step (`pytest -m eplus`). Reference captures are committed so developers can work offline. | It costs about 30–60 s of CI. Developer sandboxes are aarch64 and cannot run the x86-64 EnergyPlus build (R-V2). |
| V-D10 | The fixtures are synthetic files in ASHRAE and MeteoMan style. Real ASHRAE or TMYx DDYs are never committed. | The design values in those files are ASHRAE-derived and are not ours to redistribute (§18). |

## 13. Profile rules (the EnergyPlus design-day model)

Sources:
- EnergyPlus Engineering Reference, chapter "Climate, Sky and Solar/Shading Calculations", section "Climate Calculations". Its subsections "EnergyPlus Design Day Temperature Calculations", "EnergyPlus Design Day Solar Radiation Calculations → ASHRAE Clear Sky Solar Model" and "→ ASHRAE Revised Clear Sky Model ('Tau Model')" were checked in the 24.2 edition.
- The 26.2 IDD notes for `SizingPeriod:DesignDay`, vendored in `tests/fixtures/ddy/designday_idd_26_2.txt`.
- Where the documents are silent, EnergyPlus v26.2.0 `src/EnergyPlus/WeatherManager.cc`. That file is the authority, and T37 cites the function for each rule in its docstrings. The port keeps EnergyPlus's BSD-style licence notice in the module header (§18).

### 13.1 Dry bulb
- The rule is `T(h) = Tmax − range · m(h)`, where `m` is `DEFAULT_RANGE_MULTIPLIERS`, the ASHRAE 2009 HOF ch. 14 Table 6 values that EnergyPlus uses. EnergyPlus does not shift the profile to solar noon (Engineering Reference), so neither does the engine. The minimum is at hour 5 (m = 1.0); m = 0 at hours 14 and 15. A blank range takes the IDD default of 0.
- **Range modifier types.** `DefaultMultipliers` (also the blank default) is charted. `MultiplierSchedule`, `DifferenceSchedule` and `TemperatureProfileSchedule` are not charted, with the reason "the dry-bulb profile comes from day schedule '<name>', which a DDY file does not contain".

### 13.2 Pressure
The file's barometric pressure is used unless it is blank or more than 10 % away from the standard pressure for the site elevation. In those cases EnergyPlus uses the standard value (the IDD note on N9), which is `psychro.standard_pressure` (ASHRAE eq. 3). `DayProfile.pressure_replaced` records the replacement, and the parameter table shows a note.

### 13.3 Humidity
EnergyPlus computes one humidity ratio from the condition at maximum dry bulb and holds it for the whole day (SPEC V2: "constant humidity condition across the day as EnergyPlus applies it"):

| Humidity Condition Type | W for the day |
|---|---|
| `WetBulb` | W(Tmax, WB, p) |
| `DewPoint` | W(Tdp, p) |
| `HumidityRatio` | the field value |
| `Enthalpy` | W(Tmax, h) |
| `RelativeHumiditySchedule`, `WetBulbProfileMultiplierSchedule`, `WetBulbProfileDifferenceSchedule`, `WetBulbProfileDefaultMultipliers` | not charted ("the humidity profile varies over the day (type …); v1.1 charts only constant-humidity days") |

Each hour's wet bulb and dew point come from W, T(h) and p. Hours where T(h) falls below the dew point (a high wet bulb with a large range) are treated exactly as `SetUpDesignDay` treats them. T37 ports that branch, and AC11 case N5 (§17.3) pins it. A missing required humidity value is an error that EnergyPlus would also reject; the reader already enforces the IDD types, and the engine returns NotCharted with EnergyPlus's reason.

### 13.4 Solar
- **Sun position.** The sun position for the design day's date (non-leap day of year from Month and Day of Month) uses EnergyPlus's daily solar coefficients (declination, equation of time) and its hour-angle convention for the site's longitude and time zone, evaluated at the instants that `SetUpDesignDay` uses for one timestep per hour. Daylight saving does not shift the weather profile; it only affects schedules (to be confirmed by AC11 case N6).
- **`ASHRAEClearSky`.** Beam normal irradiance is `clearness · A · exp(−B / cos Z)`, and diffuse horizontal irradiance comes from C. A, B and C are the ASHRAE coefficients as EnergyPlus evaluates them for the day. Clearness 0 (the IDD default, and MeteoMan's heating days) gives zero solar.
- **`ASHRAETau` and `ASHRAETau2017`.** These are `Eb = Eo · exp(−τb · m^ab)` and `Ed = Eo · exp(−τd · m^ad)`, with the air mass m from the Kasten–Young form in the Engineering Reference. The exponents ab and ad use the 2009 HOF coefficients for `ASHRAETau` and the 2017 coefficients for `ASHRAETau2017`, as listed in the Engineering Reference.
- **GHI.** Global horizontal irradiance is `DNI · cos Z + DHI`. Every value is 0 when the sun is down.
- **Not charted.** `ZhangHuang` is not charted ("needs cloud cover and other inputs a design day does not define for this model"). Neither is `Schedule` ("solar comes from day schedules '<beam>'/'<diffuse>'").

### 13.5 Charted means
A day is charted when all of these hold: a `Site:Location` exists, the range modifier is `DefaultMultipliers`, the humidity type has a constant W, and the solar model is `ASHRAEClearSky`, `ASHRAETau` or `ASHRAETau2017`. In addition, the values must not hit an EnergyPlus severe error (for example a wet bulb above maximum dry bulb, or tau values missing for a Tau model). Each failed condition has its own reason sentence, and the first one that fails is reported.

## 14. Parameter table, V3 order and the "annual" rule

### 14.1 Location block
The view starts with the `Site:Location` rows (name, latitude, longitude, time zone, elevation; units; default flags) and the file notes.

### 14.2 Parameter table (V2, AC10)
- The table has one row per IDD field, all 28, in IDD order. Showing every row is what lets a reader compare the table with the file field by field.
- **label** is the IDD field name. **units** are the IDD SI units. **text** is the file's text, unchanged.
- **display** has three forms:
  - a value set in the file shows exactly as written, with no reformatting;
  - a blank field with an IDD default shows the default plus a "default" marker;
  - a blank field with no IDD default shows "not set".
- Choice values show as written. Their canonical spelling is used only for logic.
- **Notes on rows.** The pressure row shows the replacement note from §13.2. The humidity fields that do not apply to the day's humidity type are marked "not used for <type>".

### 14.3 The "annual" rule (V3)
For each day, with N the day's name and L the `Site:Location` name:
1. **Strip the site name.** If N starts with L (case-insensitive, whitespace collapsed), remove it. Call the rest R, or R = N if there was nothing to remove. This keeps a site called "Ann Arbor …" or "May …" from deciding the group.
2. **Tokenise.** Split R into tokens on whitespace and the characters `_ , ( ) / = > < : -`.
3. If a token is `Ann` or `Annual` (case-insensitive), the day is **annual**.
4. Otherwise, if the tokens name exactly one month (English abbreviation `Jan`…`Dec`, `Sept`, or the full name, case-insensitive), the day is **monthly**. It is grouped under its **Month field**. If the name's month differs from that field, the day gets the note "name says <Mon>, Month field is <Mon>".
5. Otherwise the day is **annual**: no month token, or tokens for several months, means the name does not tie the day to one month.

Results:
- ASHRAE's "… Ann Htg 99.6% Condns DB" is annual.
- "… Jul .4% Condns DB=>MCWB" is monthly (July).
- MeteoMan's "MeteoMan Jul Cooling DB 0.4% MCWB" is monthly, so a MeteoMan v1 DDY has no annual group and the viewer shows none (SPEC V3).

### 14.4 Order within a group
- **kind.** `SummerDesignDay` means cooling and `WinterDesignDay` means heating. For any other Day Type, the first token `Clg`/`Cooling` or `Htg`/`Heating`/`Hum_n` decides, and failing that the kind is other.
- **metric.** The first token in R that is `DB`, `Enth`/`Enthalpy`, `WB`, `DP` or `WS`/`Wind` decides. `Hum_n` counts as `dp`. With no such token, an `Enthalpy` humidity type gives enthalpy; anything else gives other. This sends MeteoMan's re-encoded `HumidityRatio` enthalpy days, which keep "Enthalpy" in the name, to enthalpy.
- **percentile.** The first number followed directly by `%` in R (`.4%` → 0.4, `99.6%` → 99.6). None if there is no such number.
- **Sort keys:**
  1. Group: annual, then monthly.
  2. Month: monthly days only.
  3. Class, in this order: cooling db, cooling enthalpy, heating db, heating enthalpy (SPEC V3), then cooling wb, cooling dp, heating dp, heating wind, all others.
  4. Percentile, most extreme first: ascending for cooling (0.4, 1, 2), descending for heating (99.6, 99). Days without a percentile come last.
  5. File order.
- No day is ever dropped. The view lists `len(ddy.days)` days.

## 15. API (T39)

All routes are under `/api` and follow the T26 error policy, Host and Origin rules.

| Route | Answer |
|---|---|
| `POST /api/ddy-files` (multipart `file`) | `200 DdyFileOut {ddy_id, view: DdyView}`. Errors: `413` above 10 MB; `422` for an empty file; `422 "line N: …"` for a `DdyParseError`. The bytes are stored as `<uploads>/<ddy_id>.ddy` (atomic `.part` → rename), and `maybe_purge()` runs, as `POST /api/uploads` does. |
| `GET /api/ddy-files/{ddy_id}` | `200 DdyView`. `404 "unknown or expired ddy_id; open the file again"`. The id must be 32 hex characters; anything else gets `404`, so no path is ever built from free text. |
| `GET /api/ddy-files/{ddy_id}/profiles.csv?day=<index>` | `text/csv` attachment for one day (`day` = file index) or for all days (no `day`). `404` for an unknown id or index. |
| `GET /api/jobs/{job_id}/ddy` | `200 DdyView` of the job's single `.ddy` file. `404` for an unknown job, a job without exactly one `.ddy`, or a job that has not succeeded; `410` for an expired job. These are the same rules as `_download`. |
| `GET /api/jobs/{job_id}/ddy/profiles.csv?day=<index>` | As above, for the job's DDY. |

- **Shared validation.** The chunked 10 MB read in `upload()` moves into a helper that both upload routes use.
- **Retention.** `purge_stale_uploads` purges `*.epw` and `*.ddy` with the same `upload_retention_hours`. Live-job protection applies only to `.epw`, because no job names a `.ddy`.
- **No outside calls.** Nothing is sent to third parties (V5).

### 15.1 `DdyView` schema (`api/schemas.py`, also in `schemas/openapi.json` and the generated `frontend/src/api/types.ts`)

```
DdyView        { filename: str|null, source: "job"|"file", job_id: str|null, ddy_id: str|null,
                 location: { rows: [FieldRow] } | null, notes: [str], timesteps_per_hour: 1,
                 days: [DayOut] }                       # V3 order (§14.4)
DayOut         { index: int, name: str, group: "annual"|"monthly", month: int,
                 kind: str, metric: str, percentile: float|null, class_note: str|null,
                 rows: [FieldRow],                       # 28, IDD order
                 profile: Profile|null, not_charted: str|null }   # exactly one is null
FieldRow       { key, label, units: str|null, text: str|null, display: str, is_default: bool,
                 line: int|null, note: str|null }
Profile        { hour: [1..24], dry_bulb_c, wet_bulb_c, dew_point_c, humidity_ratio,
                 ghi_w_m2, dni_w_m2, dhi_w_m2: [24 floats], pressure_pa: float,
                 pressure_replaced: bool, humidity_measure: "wet_bulb"|"dew_point", notes: [str] }
DdyFileOut     { ddy_id: str, view: DdyView }
```
All floats are finite. Day names are rendered as text (React escapes them).

### 15.2 Front-end fixture
T39 commits `frontend/src/features/ddyview/fixtures/synthetic_view.json`, which is the `build_view` output for the AC10 fixture (§18). A pytest test fails when the committed copy differs from current output, the same pattern as `schemas/openapi.json`. T40 and T41 test against real data with no running server.

### 15.3 CSV (V7)
- **Columns:** `design_day,group,month,hour,dry_bulb_c,wet_bulb_c,dew_point_c,humidity_ratio_kg_kg,ghi_w_m2,dni_w_m2,dhi_w_m2,note`.
- **Rows.** A charted day has 24 rows, with `hour` 1–24 (hour ending). A day that is not charted has one row: empty values, with the reason in `note`. For all days, the rows follow the view order.
- **Numbers.** Temperatures have 2 decimals, the humidity ratio 6, irradiance 1.
- **Format.** UTF-8 without BOM, `csv` module defaults, so lines end in CRLF.
- **Text cells.** Text cells that start with `= + - @` or a tab get a leading `'`, which neutralises spreadsheet formula injection from third-party names.
- **Filenames.** `<stem>_design_day_profiles.csv` for all days and `<stem>_<index>_profile.csv` for one day. The stem is the uploaded filename or the job's DDY name, sanitised.

## 16. Front end (T40–T42)

- **No router.** The npm set is frozen. `App` keeps one more piece of state, `view: {kind: "steps"} | {kind: "ddy-job", jobId} | {kind: "ddy-open"}`.
  - The header gets an **"Open a .ddy file"** button.
  - In `JobFlow`, the Download section shows a **"View design days"** button when the job's `files` include a `.ddy`. It calls a new `onViewDdy(jobId)` prop (AC13: one click).
  - A **"Back to MeteoMan"** button returns to the step the user left.
- **`DdyOpenPanel`.** A file input (`accept=".ddy"`) sends the file with `POST /api/ddy-files`. A `422` message is shown as an alert, keeping the line number from the server. Success renders `DdyViewer` with the returned view.
- **`DdyViewer`.** It shows, in order:
  1. the location block and the file notes;
  2. "Download all days (CSV)";
  3. "Annual design days" (absent when there are none), with each day card open;
  4. a `<details>` expander "Monthly design days (n)", holding `<h4>` month groups in order, with each day card collapsed.

  A day card is a `<details>` with the day name as `<summary>`. It holds the parameter table (default values marked "default" in text, not only by style), then either the chart or the not-charted note, then an "Hourly values" table and a "Download this day (CSV)" link. The chart and the hourly table render only when the card is open, because ASHRAE files can carry 80 or more days. One line under each chart reads: "Hourly values as EnergyPlus builds them at one timestep per hour; models with more timesteps per hour report hourly means that can differ slightly near sunrise and sunset."
- **`ProfileChart`** (SVG, no dependency):
  - **Panels.** Three stacked panels share the hour axis (1–24, ticks every 3 h):
    - temperature (°C): dry bulb, plus wet bulb or dew point following `humidity_measure`;
    - humidity ratio (g/kg; the JSON is kg/kg);
    - irradiance (W/m²): GHI, DNI, DHI.
  - **Axes.** "Nice" y ticks come from an in-house helper.
  - **Lines.** Each series has its own dash pattern as well as its own colour, so it can be told apart without colour.
  - **Accessibility.** `role="img"` with a `<title>` and `<desc>`; the hourly table is the accessible data.
  - **Layout.** A fixed `viewBox` that scales with the width; no tooltips.
  - **Props:** `{ title: string; panels: { id: "temperature"|"humidity"|"solar"; title: string; unit: string; series: { id: string; label: string; values: number[] }[] }[] }`.

## 17. AC11 verification against EnergyPlus

### 17.1 Method
- **Model.** `scripts/ddy_profile_check.py` reuses `tests/eplus/minimal.idf` unchanged on disk. Its working copy:
  - replaces `Timestep, 4;` with `Timestep, 1;` (V-D4);
  - appends `Output:SQLite, Simple;` and the Output:Variable lines below at `Hourly` frequency for key `Environment`;
  - appends the DDY text, as `eplus_check.run_check` does.
- **Run.** `energyplus -D` (design days only). `SimulationControl` already has "Run Simulation for Sizing Periods = Yes", so each design day is reported as its own environment.
- **Results.** The script reads `eplusout.sql` with the standard library `sqlite3`: `ReportDataDictionary`, `ReportData`, `Time` and `EnvironmentPeriods`. That gives full double precision, with no ESO text parsing and no ReadVarsESO. Environments are matched to days by name, case-insensitively.
- **Variable names.** T36 confirms each name against `eplusout.rdd` on the first CI run, and records any difference on the card.

### 17.2 Variables and tolerances (each hour, engine vs EnergyPlus; relative terms use the EnergyPlus value)

| Quantity | EnergyPlus output variable | Tolerance |
|---|---|---|
| Dry bulb | Site Outdoor Air Drybulb Temperature | ±0.05 K |
| Humidity ratio | Site Outdoor Air Humidity Ratio | ±max(2×10⁻⁵ kg/kg, 1 %) |
| Wet bulb | Site Outdoor Air Wetbulb Temperature | ±0.1 K |
| Dew point | Site Outdoor Air Dewpoint Temperature | ±0.1 K |
| Pressure | Site Outdoor Air Barometric Pressure | ±1 Pa (checks the §13.2 rule) |
| DNI | Site Direct Solar Radiation Rate per Area | ±max(2 W/m², 1 %) |
| DHI | Site Diffuse Solar Radiation Rate per Area | ±max(2 W/m², 1 %) |
| GHI | DNI · sin(Site Solar Altitude Angle) + DHI, from EnergyPlus outputs | ±max(3 W/m², 1.5 %) |
| Daily GHI total | sum of the above | ±0.5 % |
| Sun up/down | — | an hour that is 0 in one source is < 2 W/m² in the other |

- **Why these values.** An hour shift or a wrong humidity rule shows up as errors of 1–3 K or more than 10 % in W. These bounds catch both, while leaving room for the small psychrometric differences of V-D3.
- **Changing them.** A tolerance changes only with an architect note on the card that cites the measured deviation. Loosening any bound by more than 2× goes to the owner.
- **GHI fallback.** If EnergyPlus's altitude output is not evaluated at the same instant as its solar values, the GHI row becomes informational. T37 then records the measured deviation, and DNI and DHI stay binding. The engine's own `GHI = DNI · cos Z + DHI` is unit-tested.
- **Informational run.** The minimal model's own `Timestep, 4` is also run once. The engine-vs-EnergyPlus maximum deviations at 4 timesteps per hour are printed in the test output and in the README; they are not asserted.

### 17.3 Case matrix (committed synthetic files, `tests/fixtures/ddy/ac11/`)
`north.ddy` uses a high-elevation inland site: latitude about 39.8, longitude about −104.7, time zone −7, elevation about 1650 m. `south.ddy` uses a southern-hemisphere site with a half-hour zone: latitude about −34.9, longitude about 138.5, time zone +9.5. The values are invented but plausible, and the names are clearly synthetic.

| Case | Site | Month | Humidity type | Solar model | Also covers |
|---|---|---|---|---|---|
| N1 | north | Jul | WetBulb | ASHRAETau | the typical ASHRAE cooling day |
| N2 | north | Jul | DewPoint | ASHRAETau2017 | |
| N3 | north | Aug | Enthalpy | ASHRAEClearSky 1.0 | |
| N4 | north | Jan | HumidityRatio | ASHRAEClearSky 0 | heating day, zero solar |
| N5 | north | Jun | WetBulb (WB close to Tmax, large range) | ASHRAEClearSky 0.9 | hours below the dew point (§13.3) |
| N6 | north | Apr | WetBulb | ASHRAETau | range 0, pressure blank (standard pressure), DST Yes |
| N7 | north | Oct | DewPoint | ASHRAETau2017 | pressure 20 % off standard (replaced) |
| S1 | south | Jan | WetBulb | ASHRAETau | southern summer |
| S2 | south | Jul | WetBulb (WB = DB) | ASHRAEClearSky 0 | heating as ASHRAE writes it |
| S3 | south | Dec | Enthalpy | ASHRAETau2017 | |
| S4 | south | Mar | DewPoint | ASHRAEClearSky 1.0 | half-hour time zone |

Live in CI only, with no committed reference:
- the MeteoMan history DDY that `tests/eplus/test_ddy_eplus.py` already generates (WetBulb, Enthalpy and re-encoded HumidityRatio days, ASHRAEClearSky);
- every `*.ddy` in `$ENERGYPLUS_DIR/WeatherData/`, if the install ships any (unverified: T36 records what the 26.2 Linux tarball contains). These are real third-party ASHRAE-derived days, read in place and never copied into the repo.

### 17.4 Where it runs (CI budget)
- **CI.** Everything runs in the existing EnergyPlus check step through `pytest -m eplus`. There is no new job, matrix or runner. The cost is about 4–8 sizing runs of a one-zone model at 2–5 s each. The CI run of T36 measures it, and the target is under 60 s added to a job that takes about 6 min of its 15. Because the step is Linux-only, none of this affects the macOS/Windows rules.
- **References** (`tests/fixtures/ddy/eplus_reference/`):
  - **Contents.** One CSV per case file and timestep setting, plus `manifest.json` with the EnergyPlus version string and the sha256 of each input DDY.
  - **Who writes them.** Developers cannot run EnergyPlus (R-V2), so the eplus test writes fresh captures to `$METEOMAN_EPLUS_REF_OUT`. In T36, `ci.yml` sets that variable for the EnergyPlus step and adds one `actions/upload-artifact@v4` step with `if: failure()`, `retention-days: 3` and `if-no-files-found: ignore`.
  - **When they change.** A missing or outdated reference fails the run, and the artifact holds the fresh files to commit. Each new reference set therefore costs one failed CI run.
  - **Integrity checks.** Offline unit tests compare the engine with the committed references, using the §17.2 tolerances. A CI eplus test checks that the committed references equal fresh EnergyPlus output to within 1e-9, so they cannot drift or be edited by hand. The manifest hashes catch a changed DDY offline.
- **Local check (AC4-style, optional).** `ENERGYPLUS_DIR=… uv run python scripts/ddy_profile_check.py <file.ddy>` prints the deviation of each charted day against the tolerances, so the owner can check any third-party DDY on his own machine. Exit codes: 0 = within tolerance, 1 = outside, 2 = usage or install error.

## 18. Fixtures and licences

| Fixture | Content | Licence / provenance |
|---|---|---|
| `tests/fixtures/ddy/ashrae_style_synthetic.ddy` (T35) | Site "Port Ann Synthetic Ap", to test the site-name strip of §14.3. **Annual days:** Htg 99.6% and 99% Condns DB; Hum_n 99.6% Condns DP=>MCDB; Htg Wind 99.6% Condns WS=>MCDB; Clg .4% and 1% Condns DB=>MWB; Clg .4% Condns WB=>MDB; Clg .4% Condns DP=>MDB; Clg .4% Condns Enth=>MDB. **Monthly days:** Jan .4% and Jul .4%/2% Condns DB=>MCWB; Jul .4% Condns WB=>MCDB. **Humidity types:** WetBulb, DewPoint, Enthalpy and HumidityRatio. **Solar:** ASHRAETau for cooling, ASHRAEClearSky 0 for heating. **Two unsupported days:** a MultiplierSchedule range and a ZhangHuang solar model. **Ignored objects:** `RunPeriodControl:DaylightSavingTime` and a `Schedule:Day:Hourly`. **Formatting variations:** `!-` comments, lowercase keys, several fields on one line, tabs, omitted trailing fields, blank fields that take defaults. | Written by the project, with invented values. It covers AC10 ("third-party ASHRAE-style": annual and monthly days, ASHRAETau, at least two humidity types). |
| `tests/fixtures/ddy/golden_four_days.ddy` (exists) | MeteoMan v1 output | The project's own. Used for the MeteoMan side of AC10. |
| `tests/fixtures/ddy/ac11/{north,south}.ddy` (T36) | The §17.3 matrix | Written by the project. |
| `tests/fixtures/ddy/eplus_reference/*` (T36) | EnergyPlus outputs for the files above | Generated by us with EnergyPlus (BSD-style licence). Outputs carry no restriction. |

**Licence check (decision V-D10):**
- **TMYx DDYs (climate.onebuilding.org) and ASHRAE design-condition DDYs.** The design values are ASHRAE Handbook data under ASHRAE copyright, and redistribution is not granted to us. They are **never committed** (card rule).
- **DDYs that EnergyPlus ships** (repository `weather/`, install `WeatherData/`). They come with EnergyPlus under its BSD-style licence, but their design values also derive from ASHRAE data, and we cannot confirm that the grant covers redistributing those values in another project. They are used only in place, from the CI install, if present (§17.3). They are not committed.
- **Result.** No redistributable real ASHRAE-style file was found, so the AC10 and AC11 fixtures are synthetic.
- **Real files on the owner's drive.** If the owner places real DDYs under `/Volumes/Samsung USB/hermes/data/MeteoMan/ddy/`, T39's external test reads them from there and is skipped when the folder is missing (Part I §4 rules: `METEOMAN_EXTERNAL_DDY_DIR` overrides; `._*` is ignored).
- **Ported EnergyPlus code (T37).** `ddy/profile.py` and `ddy/eplus_solar.py` carry the EnergyPlus copyright notice and licence conditions in their module header (BSD clause 1) and name the version and functions they port. No EnergyPlus code is vendored as-is. `scripts/check_licenses.py` is unaffected, since no package is added.

## 19. Risks and open questions

### Risks

| # | Risk | Mitigation |
|---|---|---|
| R-V1 | Some EnergyPlus conventions are not in the Engineering Reference: the instant within the hour at which design-day solar is evaluated, the branch for hours below the dew point, EnergyPlus's own psychrometric approximations. | Port them from `WeatherManager.cc` v26.2 (V-D1). The AC11 case matrix pins each one, and tolerance changes need an architect note (§17.2). |
| R-V2 | Developer and tester sandboxes are aarch64, and EnergyPlus ships x86-64 Linux builds, so nobody on the team can run EnergyPlus locally. Each CI iteration costs about 6 min of Actions budget. | Committed references plus the failure artifact (§17.4). The engine is developed offline against the references, and CI confirms. |
| R-V3 | Third-party files vary: encodings, odd names, days in non-ASHRAE naming. | Formatting is lenient and values are strict. Unknown names fall back to "annual / other" and are never dropped. Optional external test on the owner's real files. |
| R-V4 | An EnergyPlus version change shifts the references. | `manifest.json` pins the version. A version bump in `ci.yml` means re-capturing, and the integrity test fails loudly until that is done. |
| R-V5 | 80 or more charted days on one page. | Collapsed cards; the chart and hourly table render only when a card is opened. |
| R-V6 | Formula injection through CSV cells holding third-party names. | Cells are neutralised (§15.3). |
| R-V7 | Licence of the ported code. | The EnergyPlus Open Source License v1.0 is BSD-style: it allows derivative works when the notice is kept, and it forbids using the "EnergyPlus" name for the derivative or to endorse it. The ported modules keep the notice (§18), and MeteoMan names EnergyPlus only as the source of the port. |

### Open questions for the owner
None blocks the work. These decisions sit inside the spec, and the owner may want to override them:
1. **V-D4.** The chart shows the profile at one timestep per hour, the profile that depends on the DDY alone. The alternative is the hourly means at 6 timesteps per hour (EnergyPlus's default model timestep), which differ slightly near sunrise and sunset.
2. **V-D5 / §13.3.** `WetBulbProfileDefaultMultipliers` days are "not charted", following the spec's constant-humidity wording. Supporting them would be a small later addition, since they need no schedule.
3. **§14.2.** The table shows all 28 IDD fields, marking blanks as "default" or "not set". The alternative is to hide fields that do not apply to the day.
4. **Optional owner action.** Copy a few real TMYx or ASHRAE DDYs to `/Volumes/Samsung USB/hermes/data/MeteoMan/ddy/` so that T39's external test and the owner's AC10 check run against real files. They are never committed.

## 20. Task list (T35–T42) and schedule

The §8 notation applies: every code task keeps Lint, tests, the licence checks and the front-end checks green, adds unit tests for what it builds, and adds no dependency. None of these tasks needs owner approval before merge: no data migration, no credentials, no live network, no removed feature. T36 edits `ci.yml`, but only by adding one artifact step inside the existing job.

### T35 — DDY field tables and reader (V4, AC12 reader side)
**Build:**
- `ddy/fields.py` (§12.2);
- `ddy/reader.py`, following the §12.3 rules, with `DdyParseError` as a `MeteoManError` subclass;
- exports in `ddy/__init__.py`;
- the AC10 fixture `ashrae_style_synthetic.ddy` (§18).

**Acceptance:**
- A test parses the vendored IDD extract and checks that the field tables equal it: names, order, units, defaults, min/max (with the exclusive elevation maximum), choice keys, required flags.
- `read_ddy` on `golden_four_days.ddy`, on the writer's output for a generated `DdyFile`, and on the synthetic fixture returns every day in file order. A hand-written expected table checks the `text`, `value`, `is_default` and `line` of every field, for at least one day per humidity type and every unsupported day.
- These inputs parse to the same values as the plain file:
  - CRLF, CR and LF line endings;
  - a BOM;
  - cp1252 bytes in a name (which also adds a note);
  - lowercase keys, tabs, several objects on one line, comments between fields.
- Each error class in §12.3 has a test that checks the exact line number and that the message names the IDD field.
- Ignored objects appear in `ignored` and in one note with counts.
- No change to `ddy/model.py` or `ddy/writer.py`.

**Files:** `src/meteoman/ddy/fields.py`, `src/meteoman/ddy/reader.py`, `src/meteoman/ddy/__init__.py`, `tests/unit/ddy/test_fields.py`, `tests/unit/ddy/test_reader.py`, `tests/fixtures/ddy/ashrae_style_synthetic.ddy`.
**Deps:** none (Part I merged). **Parallel:** with T36.

### T36 — AC11 harness and EnergyPlus reference capture
**Build:**
- `scripts/ddy_profile_check.py`, capture part: build the model copy (§17.1), run `energyplus -D`, read `eplusout.sql`, and write one reference CSV per input and timestep setting plus `manifest.json`. It reuses `eplus_check.energyplus_exe`, `run_energyplus` and `parse_err`; it does not copy them.
- The case files `tests/fixtures/ddy/ac11/north.ddy` and `south.ddy` (§17.3 matrix).
- `tests/eplus/test_ddy_profiles_eplus.py` (marker `eplus`):
  - every case file runs with 0 severe and 0 fatal errors;
  - every case day appears as an environment with 24 hourly values for every §17.2 variable;
  - the committed references equal the fresh capture to within 1e-9, and the fresh files are written to `$METEOMAN_EPLUS_REF_OUT` when it is set;
  - the test lists the `WeatherData/*.ddy` files found in the install.
- An offline unit test checks that the manifest sha256 values match the case files.
- The §17.4 `ci.yml` change: the env var on the EnergyPlus step and the upload-artifact step with `if: failure()`.

**Acceptance:**
- CI is green with the committed references.
- The PR description records:
  - the CI run, and the time it adds to the EnergyPlus step (target under 60 s);
  - the variable names confirmed from `eplusout.rdd`;
  - whether the 26.2 Linux install ships `WeatherData/*.ddy`.
- `test_eplus_tester.py::test_ci_yaml_wiring` still passes. Update it only to accept the new step.
- The workflow still meets the T1 rules: one job `ci`, `pull_request` and `workflow_dispatch` only, the same `paths-ignore`, concurrency and timeout.

**Files:** `scripts/ddy_profile_check.py`, `tests/eplus/test_ddy_profiles_eplus.py`, `tests/unit/ddy/test_ac11_manifest.py`, `tests/fixtures/ddy/ac11/*`, `tests/fixtures/ddy/eplus_reference/*`, `.github/workflows/ci.yml`, `tests/eplus/test_eplus_tester.py` (only if the wiring test needs it).
**Deps:** none. **Parallel:** with T35.

### T37 — Profile engine (V2 chart values, AC11)
**Build:**
- `ddy/profile.py` and `ddy/eplus_solar.py`, following §13 with the §12.2 interfaces. Docstrings cite the Engineering Reference section and the `WeatherManager.cc` function for each rule. The module header carries the EnergyPlus licence notice.
- The `compare` mode of `scripts/ddy_profile_check.py` (§17.4 local check).
- The comparison assertions in `tests/eplus/test_ddy_profiles_eplus.py`.
- A README paragraph "Checking DDY profiles against EnergyPlus".

**Acceptance:**
- **Unit tests:**
  - the 24 multipliers and the dry-bulb formula (minimum at hour 5, maximum at hours 14 and 15);
  - constant W for each charted humidity type, and the MeteoMan re-encoded enthalpy day;
  - the pressure rule: blank, within 10 %, beyond 10 %;
  - zero solar at night and with clearness 0;
  - `GHI = DNI·cosZ + DHI`;
  - each NotCharted reason of §13 (a test per reason).
- **Offline:** the engine matches the committed references for every N and S case within the §17.2 tolerances. A failure message prints a per-hour table of the deviations.
- **CI eplus:** the engine matches fresh EnergyPlus output within tolerance for the case files, the generated MeteoMan history DDY and any `WeatherData/*.ddy` (charted days only). The informational 4-timestep deviations are printed.
- `scripts/ddy_profile_check.py <file>` exits 0, 1 or 2 as §17.4 says.
- The CI EnergyPlus step stays within the time measured in T36 plus 15 s.
- Any tolerance change follows §17.2.

**Files:** `src/meteoman/ddy/profile.py`, `src/meteoman/ddy/eplus_solar.py`, `tests/unit/ddy/test_profile.py`, `tests/unit/ddy/test_profile_reference.py`, `tests/eplus/test_ddy_profiles_eplus.py`, `scripts/ddy_profile_check.py`, `README.md`.
**Deps:** T35, T36. **Parallel:** with T38.

### T38 — Day classification, V3 order and parameter table (V2 table, V3)
**Build:** `ddy/order.py` (§14.3–§14.4) and `ddy/table.py` (§14.1–§14.2). The pressure-replacement note on the table row is filled in only in T39, from `DayProfile.pressure_replaced`, so T38 does not import the engine.

**Acceptance:**
- The synthetic fixture gives a hand-written expected order: all 9 annual days in the §14.4 class order, then Jan, then the Jul days with .4% before 2%, and the unsupported days in their place.
- `golden_four_days.ddy` and a generated MeteoMan DDY give no annual days and monthly order by type and percentile.
- Table-driven tests cover the name rules:
  - "Port Ann …" site strip;
  - "Ann Arbor … Jul …" is monthly;
  - a name with no month token is annual;
  - a name with two months is annual;
  - a month mismatch gives the note;
  - `Hum_n` gives dp;
  - `.4%` parses to 0.4;
  - a name without a percentile sorts last.
- Every day of every fixture appears exactly once.
- Rows: 28 per day in IDD order. Set values show their file text unchanged. Blanks with an IDD default show the default and `is_default`; blanks without one show "not set". The "not used for <type>" notes are present.

**Files:** `src/meteoman/ddy/order.py`, `src/meteoman/ddy/table.py`, `tests/unit/ddy/test_order.py`, `tests/unit/ddy/test_table.py`.
**Deps:** T35. **Parallel:** with T37.

### T39 — View, CSV and API endpoints (V1 server side, V5, V7, AC12 server side)
**Build:**
- `ddy/view.py` (`build_view`, `profiles_csv`, §15.3);
- `api/ddyview.py`, the router for the §15 routes;
- the `DdyView`/`DdyFileOut` schemas;
- the shared capped-read helper and the purge extension to `.ddy` in `api/app.py`;
- a `.ddy` path helper in `api/work.py`;
- regenerated `schemas/openapi.json` and `frontend/src/api/types.ts`;
- `frontend/src/features/ddyview/fixtures/synthetic_view.json`, kept current by a pytest test;
- the external test `tests/external/test_ddy_external.py`, which runs every `*.ddy` in `$METEOMAN_EXTERNAL_DDY_DIR` (default: the drive's `ddy/` folder) through `read_ddy` and `build_view`. It expects no exception, every day listed once, and each day either charted or with a reason. It skips with a clear message when the folder is missing.

**Acceptance:**
- API tests with `TestClient`:
  - opening the synthetic fixture returns the view in V3 order, with 28 rows per day, and `profile`/`not_charted` set exactly as §13.5 says;
  - a malformed file gives `422` with `line N:`;
  - more than 10 MB gives `413`; an empty file gives `422`;
  - an unknown or ill-formed `ddy_id` gives `404`;
  - an upload aged past retention is purged, after which the route gives `404`;
  - a succeeded `ddy` job (fake sources) gives its view;
  - an AMY job gives `404`; an expired job gives `410`;
  - the Origin and Host rules apply to `POST /api/ddy-files`.
- CSV tests:
  - the header is exact;
  - a charted day has 24 rows;
  - a day that is not charted has one row with its reason;
  - the all-days file follows the view order;
  - a name starting with `=` is neutralised;
  - the values round-trip to the JSON within the rounding.
- The OpenAPI and types checks pass.
- `purge_stale_uploads` still keeps `.epw` uploads that a live job names.

**Files:** `src/meteoman/ddy/view.py`, `src/meteoman/api/ddyview.py`, `src/meteoman/api/schemas.py`, `src/meteoman/api/app.py`, `src/meteoman/api/work.py`, `schemas/openapi.json`, `frontend/src/api/types.ts`, `frontend/src/features/ddyview/fixtures/synthetic_view.json`, `tests/unit/ddy/test_view.py`, `tests/unit/api/test_ddyview.py`, `tests/external/test_ddy_external.py`.
**Deps:** T37, T38. **Parallel:** with T40.

### T40 — ProfileChart (V6)
**Build:** `frontend/src/features/ddyview/ProfileChart.tsx` with the §16 props, plus an in-house `niceTicks` helper. Plain SVG, no package.

**Acceptance:**
- Vitest and Testing Library tests check:
  - three panels;
  - each series is one `<polyline>`/`<path>` with 24 points, whose x positions match hours 1–24;
  - y ticks cover the data range, from `niceTicks`, with unit tests for flat, negative and zero-only series;
  - the legend shows labels and different dash patterns;
  - `role="img"` with a title;
  - all-zero solar (a heating day) renders a flat line without NaN in any attribute.
- `npm run check:licenses` passes, and `package.json` and `package-lock.json` are unchanged.

**Files:** `frontend/src/features/ddyview/ProfileChart.tsx`, `frontend/src/features/ddyview/ticks.ts`, `frontend/src/features/ddyview/ProfileChart.test.tsx`.
**Deps:** none (T27 merged). **Parallel:** with T39 (no shared files: T39 writes only `fixtures/` and `types.ts` on the front end).

### T41 — DdyViewer page (V2, V3, V7 front end; AC10 front end)
**Build:**
- `DdyViewer.tsx`, following §16: location block, notes, annual section, monthly expander with month groups, day cards with the parameter table, chart or note, hourly table and CSV links;
- `api.ts` (fetch view by job or `ddy_id`; CSV URLs).

**Acceptance:**
- Tests render `fixtures/synthetic_view.json` and check:
  - the headings appear in the view's order: annual first, monthly inside a closed `<details>`, month groups in order;
  - every day name appears once;
  - for two days, every table row's label, units and display text equal the fixture, and defaults are marked in text;
  - unsupported days show their reason and no chart;
  - a charted card renders `ProfileChart` and a 24-row hourly table only when opened;
  - the CSV links point to the §15 URLs, for one day and for all days.
- A MeteoMan-only view (a fixture subset) shows no "Annual design days" heading.
- No change to `package.json`.

**Files:** `frontend/src/features/ddyview/DdyViewer.tsx`, `frontend/src/features/ddyview/api.ts`, `frontend/src/features/ddyview/DdyViewer.test.tsx`, `frontend/src/features/ddyview/fixtures/meteoman_view.json` (a test subset).
**Deps:** T39, T40.

### T42 — Entry points, end-to-end test and docs (V1, AC13)
**Build:**
- **`App.tsx`:** the `view` state, the header "Open a .ddy file" button, and "Back to MeteoMan".
- **`DdyOpenPanel.tsx`:** upload, the `422` alert with the line, then the viewer.
- **`JobFlow.tsx`:** the "View design days" button for jobs whose files include a `.ddy`, plus the `onViewDdy` prop. Keep this change small; `JobFlow.tsx` is 657 lines and a hotspot.
- **e2e:** a scenario in `frontend/e2e/flow.spec.ts` with demo or fake sources:
  1. finish a DDY job, click "View design days", see the viewer;
  2. go back, open `tests/fixtures/ddy/ashrae_style_synthetic.ddy` through the file chooser, see the annual section;
  3. open a malformed file, see the error with "line".
- **README:** a "DDY viewer" section covering both entry points, the one-timestep note and retention.

**Acceptance:**
- Vitest:
  - the button appears only for jobs with a `.ddy` file, and clicking it once shows the viewer for that job (AC13);
  - the header button opens the panel;
  - a `422` shows the server message verbatim;
  - Back restores the previous step.
- The e2e scenario passes locally. Per Part I, e2e is not in CI; the tester runs it and attaches the result to the test report.
- The existing JobFlow tests are unchanged and green.

**Files:** `frontend/src/App.tsx`, `frontend/src/features/ddyview/DdyOpenPanel.tsx`, `frontend/src/features/ddyview/DdyOpenPanel.test.tsx`, `frontend/src/features/job/JobFlow.tsx`, `frontend/src/App.test.tsx`, `frontend/e2e/flow.spec.ts`, `README.md`.
**Deps:** T41.

### Acceptance-criteria map

| AC | Shown by |
|---|---|
| AC10 | T35 (fields equal the file), T38 (V3 order), T39 (view and external test), T41 (rendered order and tables). Owner check on a real file (optional, §19 item 4). |
| AC11 | T36 (references, CI wiring), T37 (comparison within the §17.2 tolerances in CI's EnergyPlus step, plus the local script). |
| AC12 | T35 (errors with line), T39 (`422` with line; not-charted days in the view), T41 and T42 (note and alert in the UI). |
| AC13 | T42 (one-click button, open-file panel, e2e). |

### Schedule (at most two cards at once)

| Wave | Cards (parallel pairs share no files) |
|---|---|
| 1 | T35 ∥ T36 |
| 2 | T37 ∥ T38 |
| 3 | T39 ∥ T40 |
| 4 | T41 |
| 5 | T42 |

- **ERA5 card.** The open ERA5 batching card (t_0aa5ed75, PR #52) counts toward the two-card limit while it is open. Wave 1 starts with T35 alone, or after PR #52 merges.
- **Shared files.**
  - `tests/eplus/test_ddy_profiles_eplus.py` and `scripts/ddy_profile_check.py`: T36 creates them and T37 extends them, so the two run in sequence.
  - `README.md`: T37 and T42 each append a section, in different waves.
  - `frontend/src/features/ddyview/`: T39 writes only `fixtures/`, and T40 writes only `ProfileChart.tsx` and `ticks.ts`.
- **Hotspots, one task each.**
  - `.github/workflows/ci.yml`: T36.
  - `api/app.py` and `api/schemas.py`: T39.
  - `JobFlow.tsx` and `App.tsx`: T42.
  - `ddy/__init__.py`: T35.
