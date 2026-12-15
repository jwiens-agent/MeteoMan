# MeteoMan — Specification

Status: approved by the owner (2026-12-08). §10 (v1.1 addendum: DDY viewer) proposed 2026-12-12.

Decided: cooling-day solar is plain clear sky (§4.5 D4); heating days use the month's typical daily range (§4.5 D3).

## 1. Problem

Building energy modellers need weather files for a specific location and period:
- actual-year weather (AMY) to calibrate models against real operation,
- typical-year weather (TMY) built over a period they choose (for example the last 15 years rather than an old 1991–2005 TMY3),
- **monthly** heating and cooling design days.

Published design data covers monthly *cooling* conditions but only *annual* heating conditions. It is also licensed and not available for an arbitrary site or period. Existing free TMY files (TMYx, NCEI TMY) are fixed products: the user can't pick the period or the design-day definitions.

MeteoMan is a web tool that downloads public weather data, cleans it, and produces:
1. AMY EPW files for a chosen location and date range.
2. TMY EPW files built from a chosen range of years.
3. DDY files with monthly cooling and heating design days. These are built from the multi-year history, or from an EPW the user uploads.

## 2. Users

- HVAC and energy-modelling engineers who use EnergyPlus or EPW/DDY-compatible tools.
- The sister project `solid` (room loads), which consumes EPW and DDY files. It must also accept third-party EPW files, so MeteoMan's output must be standard EPW/DDY with no private extensions.
- The tool is public and used commercially. Every data source and library must allow commercial use (see §6).

## 3. Goals

- G1. Global coverage: any land location with a usable nearby station, plus a reanalysis-only mode for any point.
- G2. AMY: hourly EPW for a user-selected date range.
- G3. TMY: hourly EPW built from a user-selected range of years using the Sandia/TMY3 method.
- G4. Monthly design days for all 12 months, for both cooling and heating:
  - a dry-bulb (DB) day,
  - an enthalpy day,
  - each at configurable percentiles.
- G5. Input from either MeteoMan's own multi-year history or a user-uploaded EPW (including third-party files).
- G6. Show where every value came from: source, quality-control flags, filled values and warnings, in a report that ships with each output.

## 4. Functional requirements

### 4.1 Location and data acquisition
- F1. The user picks a location by searching stations (name, ID, country) or by clicking a map or entering lat/lon. The tool lists nearby stations with their period of record and data completeness.
- F2. **Station mode** (default when a station is selected):
  - Dry-bulb, dew point, pressure, wind speed and direction, sky cover and precipitation come from NOAA GHCNh.
  - Solar comes from a gridded source at the station coordinates.
- F3. **Reanalysis mode** (any lat/lon, or when station data is inadequate): all variables come from ERA5. The UI and report warn that reanalysis smooths local extremes, which matters for design days.
- F4. Solar sources:
  - Default: NASA POWER hourly (2001 to near real time).
  - Fallback for earlier years or POWER outages: ERA5 surface solar radiation.
  - If only global horizontal irradiance (GHI) is available, split it into direct normal (DNI) and diffuse horizontal (DHI) with a published decomposition model (e.g. Erbs or DIRINT via pvlib). The report records which model was used.
- F5. Downloaded raw data is cached so repeated requests for the same site and period don't refetch it. The cache location is configurable. In development and testing it lives on the external data drive (`<repo>/external`, i.e. `/Volumes/Samsung USB/hermes/data/MeteoMan/`) and never in git.

### 4.2 Preprocessing
- P1. Station metadata: latitude, longitude, elevation, time zone (standard offset, no daylight saving time), WMO/station ID.
- P2. Hourly regularisation: remove duplicate reports, resolve multiple reports per hour, and align irregular or synoptic reports to an hourly grid.
- P3. Time conventions: output follows EPW conventions (local standard time, hour-ending, hour 1–24). Source conventions (UTC, preceding-hour means for solar) are converted explicitly. Tests prove that solar noon lands in the correct hour.
- P4. Quality control: physical range checks, step-change checks, stuck-value checks, and dew point ≤ dry-bulb. Failed values are flagged and treated as missing.
- P5. Gap filling:
  - Short gaps (default ≤ 6 h) are interpolated.
  - Longer gaps are filled from ERA5, bias-corrected against the station where overlap allows.
  - A month with more than a configurable share of filled values (default 20 %) is excluded from TMY candidate selection and from design-day statistics, and the report says so.
  - Every filled value is counted per variable and per month in the report.
- P6. Derived quantities (psychrometrics per ASHRAE Fundamentals; station pressure from elevation when missing):
  - relative humidity, wet-bulb, humidity ratio, enthalpy,
  - horizontal infrared sky radiation, total/opaque sky cover,
  - EPW ground-temperature header block.
- P7. Night-time solar is zero. Solar values are consistent: GHI ≈ DNI·cos(zenith) + DHI within tolerance.

### 4.3 AMY output
- A1. For a date range, produce EPW files. If the range spans several calendar years, produce one EPW per calendar year, with partial first and last years using the EPW data-period header. Multiple files are delivered as a zip.
- A2. Full EPW header:
  - LOCATION, DATA PERIODS, COMMENTS (source and processing summary),
  - DESIGN CONDITIONS, TYPICAL/EXTREME PERIODS, GROUND TEMPERATURES, HOLIDAYS/DAYLIGHT SAVINGS.
  - A header block MeteoMan can't fill is written in its valid empty form.

### 4.4 TMY output
- T1. The user picks a range of years. The tool warns when fewer than 10 usable years are available and refuses fewer than 3.
- T2. Selection follows the TMY3 method (Wilcox & Marion 2008, NREL/TP-581-43156):
  - For each calendar month, compute the Finkelstein–Schafer statistic of each candidate year against the long-term distribution. Variables: daily max/min/mean dry-bulb and dew point, daily max/mean wind speed, daily GHI and DNI, with the TMY3 weights.
  - Pre-select the 5 best candidates, then apply the persistence (run-length) criteria to choose the month.
  - Weights are configurable. The defaults are the TMY3 weights.
- T3. Smooth ±6 h across each month boundary for temperature, dew point, wind and pressure, per TMY3. Solar is not smoothed.
- T4. The selected year for each month is written to the EPW COMMENTS and to the report.
- T5. Feb 29 is excluded so the TMY is always 8760 h.

### 4.5 Design days (DDY output)
- D1. Inputs: either the multi-year hourly history behind an AMY/TMY request, or an uploaded EPW. If the uploaded file looks like a typical year (it has typical-year markers, or the months come from different years), show a prominent warning that design days from a TMY understate extremes. Generation is still allowed.
- D2. For each month (1–12), produce:
  - **Cooling DB day:** the monthly DB exceeded by p % of that month's hours (default p ∈ {0.4, 1, 2}), with the mean coincident wet-bulb (MCWB).
  - **Cooling enthalpy day:** the monthly enthalpy exceeded by p % of hours (default {0.4, 1, 2}), with the mean coincident DB.
  - **Heating DB day:** the monthly DB at the 99.6 % and 99 % levels (that is, colder in 0.4 % / 1 % of hours), with mean coincident humidity.
  - **Heating enthalpy day (minimum enthalpy):** the monthly enthalpy at the 99.6 % and 99 % levels, with the mean coincident DB.
  - Percentile sets are configurable per request.
- D3. Daily profile:
  - Cooling days use the monthly mean daily DB range, taken from the days that contain the exceedance hours, together with the EnergyPlus default ASHRAE daily range multipliers.
  - Heating days likewise use the month's typical daily DB range, taken from the days that contain the exceedance hours (owner decision; not the ASHRAE zero-range convention), with the same multipliers.
  - Wind speed and direction: mean coincident values.
- D4. Solar:
  - Cooling days use a clear-sky model (default ASHRAEClearSky, clearness configurable, default 1.0).
  - Heating days use zero solar (clearness 0).
  - Plain clear sky is the owner's v1 decision. Fitting ASHRAE tau coefficients is out of scope (§8).
- D5. Output is a DDY file of `Site:Location` plus one `SizingPeriod:DesignDay` per month × type × percentile:
  - Day type is SummerDesignDay or WinterDesignDay, with the month's representative day of month (21st).
  - Humidity condition type is WetBulb for DB days. Enthalpy days use type Enthalpy where EnergyPlus accepts the value (0 to 130000 J/kg). Outside that range, the day is written with the equivalent HumidityRatio = W(max DB, h), plus a DDY comment line that gives the original enthalpy. EnergyPlus simulates the same air state either way. The object name and the CSV value keep the enthalpy. Values are never clamped and days are never skipped (owner decision, option A, 2026-12-09).
  - Object names state month, type and percentile, for example `MeteoMan Jul Cooling DB 0.4% MCWB`.
- D6. The DDY must pass EnergyPlus input processing (see AC4).
- D7. The design-day statistics (percentile values, coincident values, number of years and hours used) are also exported as CSV for traceability.

### 4.6 Web tool
- W1. A web UI with the following steps:
  - location search or map,
  - station list,
  - product (AMY / TMY / DDY / DDY from upload),
  - date range and options,
  - run,
  - progress,
  - download (EPW / DDY / zip + report).
- W2. Long jobs (data download and processing) run asynchronously with visible progress. Downloads stay available for a configurable retention period.
- W3. Upload of a third-party EPW (validated, with clear errors for malformed files) as input to DDY generation.
- W4. A report per job (HTML or Markdown, plus machine-readable JSON) covering:
  - sources and attribution text,
  - versions,
  - QC and fill statistics,
  - TMY selected months,
  - design-day statistics,
  - warnings.

## 5. Technical direction (approved by owner)

- Back end in Python (FastAPI), using numpy/pandas and pvlib (BSD-3) for solar position, clear-sky and decomposition. Front end is a thin TypeScript/React app.
- EPW and DDY reading and writing are implemented in-house. **ladybug-tools must not be used:** it is AGPL-3.0, which conflicts with a commercial web service and with this repo's licence.
- Every dependency's licence must permit commercial hosted use. The plan lists each dependency and its licence.
- Data-source access goes behind a source-adapter interface (station, reanalysis, solar), so sources can be added or swapped without touching the TMY and design-day logic.
- Credentials (e.g. a Copernicus API key) come from environment variables, never from the repo.
- Python dependencies live in the project's own environment. No system-wide installs.
- CI: GitHub Actions on Linux, following the architect's CI rules. Unit tests must run offline against small recorded fixtures. Tests that hit live services are separate and not run on every push.

## 6. Data sources and licensing constraints

Commercial public use is required.
- **NOAA GHCNh** (station observations; replaces ISD, which has had no updates since 2025-08-24). US-government data. Some non-US station data in NOAA holdings has historically carried WMO Resolution 40 restrictions on commercial redistribution. This must be verified before release (§9).
- **ERA5** (Copernicus). The Copernicus licence grants use "for any purpose in so far as it is lawful", with attribution. Access is through the Copernicus Climate Data Store API (free account, queued) or a public cloud copy. The architect chooses based on speed.
- **NASA POWER** (hourly solar and meteorology, global, no key). It is believed free for commercial use with attribution. Not yet verified (§9).
- **Not allowed:** Open-Meteo's free API (non-commercial only), and any source requiring a non-commercial licence. NSRDB may be added later as an optional regional solar upgrade if its terms allow.
- Required attributions appear in the EPW COMMENTS, the report and the UI.

## 7. Acceptance criteria

- AC1. For at least three reference stations in different climates (one US, one Europe, one Southern Hemisphere or tropical), AMY output for one year:
  - parses cleanly,
  - has 8760/8784 rows,
  - has no missing values,
  - matches the source observations at non-filled hours.
- AC2. TMY for those stations over a recent period (e.g. 2008–2022) is compared with an independent TMY for the same station (NCEI TMY or TMYx), where licensing allows the comparison file to be used in tests. Monthly mean DB, monthly mean dew point and monthly GHI totals agree within tolerances set in the plan. The comparison is documented.
- AC3. TMY selection reproduces the TMY3 algorithm on a synthetic or hand-checked fixture. FS statistics, the 5-candidate pre-selection and the persistence filtering are all unit-tested.
- AC4. Generated EPW and DDY files are accepted by EnergyPlus (current release) without severe errors: a minimal model runs a sizing simulation with the DDY and an annual simulation with the EPW. This runs in CI or as a documented scripted check.
- AC5. Design days:
  - Percentile values are unit-tested against fixtures with known answers.
  - For one US station, the monthly cooling DB 0.4 % values from MeteoMan's history are compared with published monthly design conditions by the owner (a manual check; no ASHRAE data goes in the repo).
- AC6. A third-party EPW (e.g. a TMYx file) uploads and produces a DDY. A TMY upload shows the typical-year warning.
- AC7. Time alignment test: on clear days, peak GHI falls in the hour containing solar noon (local standard time) for stations at different longitudes within their time zones.
- AC8. Every output ships with its report, including source attribution, QC and fill counts, and warnings.
- AC9. A user can go from location search to downloaded files in the web UI without using the API directly.

## 8. Out of scope (v1)

- User accounts, billing, quotas and payment.
- Production hosting and deployment. v1 runs locally or in a container. Hosting is a later decision.
- Future-climate morphing.
- ISO 15927-4 or other TMY variants (the method interface should allow adding them later).
- Fitting ASHRAE tau solar coefficients.
- Sub-hourly data, and file formats other than EPW, DDY, CSV and the report.
- Annual (non-monthly) design conditions. They are cheap to add later on the same statistics.

## 9. Open questions

1. **Data licensing for commercial use:** confirm NASA POWER's terms, and confirm whether any GHCNh station data (non-US sources) is restricted for commercial redistribution. If it is, those stations fall back to reanalysis mode or are excluded. This must be resolved before public release, not before development.
2. **Hosting target** (later): where the public service will run, and any limits on job size or retention.

---

## 10. v1.1 addendum: DDY viewer

Owner request and choices (2026-12-12, Discord: "1. a 2. a 3. b").

### 10.1 Problem
A DDY file is a list of EnergyPlus `SizingPeriod:DesignDay` objects. Its numbers (peak dry bulb, daily range, coincident wet bulb or enthalpy, wind, pressure, sky model) are hard to judge by reading the text, and the 24-hour weather that EnergyPlus builds from them is not visible at all. Users want to check design days before they use them for sizing.

### 10.2 Users
The same users as §2: HVAC and energy-modelling engineers, who look at MeteoMan's own DDY output and at third-party DDY files (for example the ASHRAE-derived DDYs published with TMYx files).

### 10.3 Requirements
- V1. **Where (owner choice 1a):**
  - on the result page of every DDY job (from history or from an uploaded EPW), for that job's DDY;
  - and an "Open a .ddy file" option in the web UI that shows any DDY file the user picks.
  The viewer is part of the existing web tool (§4.6), not a separate application.
- V2. **What, per design day (owner choice 2a):**
  - a **parameter table** with every field of the `SizingPeriod:DesignDay` that the file sets: name, month and day, day type, maximum dry bulb, daily dry-bulb range and range modifier type, humidity condition type and value (wet bulb, dew point, enthalpy or humidity ratio), barometric pressure, wind speed and direction, solar model and its parameters (clearness, or tau-b/tau-d), rain/snow flags and daylight saving flag. Units are shown. Fields the file leaves blank show the EnergyPlus default, marked as a default;
  - a **24-hour chart** of the hourly profile EnergyPlus builds from the object: dry bulb, a humidity measure (wet bulb or dew point, plus humidity ratio) and solar (global horizontal, beam normal, diffuse horizontal). The profile follows EnergyPlus's own rules for the supported options (default ASHRAE daily range multipliers; constant humidity condition across the day as EnergyPlus applies it; ASHRAEClearSky and ASHRAETau/ASHRAETau2017 solar). The hourly values are also shown as a table under the chart.
- V3. **Which days, and in what order (owner choice 3b):** annual design days first, then monthly design days behind an expander, grouped by month, and within a month by type (cooling DB, cooling enthalpy, heating DB, heating enthalpy) and percentile. MeteoMan's own v1 DDYs contain only monthly days (annual conditions are out of scope, §8), so for them the annual group is empty and is not shown. A day is "annual" when its name or its pairing does not tie it to one month (the plan defines the rule; for example ASHRAE's "Ann Htg 99.6% Condns DB").
- V4. **Reading third-party files:** the DDY reader is written in-house (§5: no ladybug-tools). It reads `Site:Location` and every `SizingPeriod:DesignDay`, and ignores other objects with a note. Comments and IDF formatting variations that EnergyPlus accepts are accepted. A malformed file gives a clear error naming the line, as for EPW uploads (W3). Days whose options are not supported for the chart (for example a schedule-based profile, or a solar model other than those in V2) still show their parameter table, with the chart replaced by a short note that says why.
- V5. **No data leaves the machine** beyond today's behaviour: an opened DDY file is processed by the local MeteoMan server like an EPW upload, is not sent to any third party, and follows the same retention rules (W2).
- V7. **CSV download (owner yes, 2026-12-12):** the viewer offers a CSV download of the 24-hour profiles (hour, dry bulb, wet bulb or dew point, humidity ratio, GHI, DNI, DHI) for one design day and for all charted days in the file. Days that are not charted are listed with the reason and no values.
- V6. **No new runtime dependency** (Python or npm) without the owner's approval; the chart is drawn in-house (for example plain SVG in React).

### 10.4 Acceptance criteria
- AC10. For a MeteoMan DDY (from history) and a third-party ASHRAE-style DDY (with annual and monthly days, ASHRAETau solar and at least two humidity condition types), the viewer lists every design day in the V3 order, and each parameter table matches the file field by field.
- AC11. The 24-hour profiles agree with EnergyPlus: for a set of design days covering each supported humidity type and solar model, the viewer's hourly dry bulb, humidity ratio and solar values match the hourly values EnergyPlus reports for those days in a sizing run, within tolerances set in the plan. This runs in CI's EnergyPlus job or as a documented scripted check (as AC4).
- AC12. A malformed DDY gives a clear error with the line; a DDY with an unsupported option shows the table and the "not charted" note instead of failing.
- AC13. From a finished DDY job, a user reaches the viewer in one click, and can open a local .ddy file from the UI, without using the API directly.

### 10.5 Out of scope (v1.1)
- Editing design days or writing a changed DDY.
- Comparing two DDY files side by side (owner did not choose 2c; a later option).
- Annual design-day generation (still §8).
- Showing building loads; that is the sister project `solid`.

### 10.6 Related change (no spec change)
- ERA5 downloads are batched into one CDS request per job, still cached per year (owner request, 2026-12-12; card t_0aa5ed75). This changes speed only, not outputs.

### 10.7 Open questions
None. (CSV download of the profiles: owner yes, 2026-12-12, now V7.)
