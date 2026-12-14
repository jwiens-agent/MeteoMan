# Reference-station validation (T33)

Real-data validation of MeteoMan against SPEC AC1, AC2, AC5 and AC7 at three reference stations.
This file holds numbers only. No third-party data is in the repository: the independent TMY files
and every generated output stay on the owner's drive (`$METEOMAN_EXTERNAL_DIR`, folders
`validation/<date>/` and `comparison/`). Tolerances are the PLAN values and were not changed.

## Method

| Item | Value |
|---|---|
| Stations | Chicago O'Hare `USW00094846` (station mode), Frankfurt Main `GMI0000EDDF` and Singapore Changi `SNI0000WSSS` (reanalysis mode: non-US stations always run ERA5 + POWER in v1) |
| AMY | one year, 2022-01-01 to 2022-12-31 |
| TMY and DDY | 2008-2022 (15 years) |
| Independent TMY (Q3) | TMYx 2011-2025 from climate.onebuilding.org, one file per station (below) |
| Script | `scripts/validate_reference.py` (`run`, `check`, `doc`); resumable; one station and product at a time |
| Stored run | `validation/2026-12-11/` on the drive |

Independent TMYx files (downloaded to `comparison/`, not committed):

| Station | File | URL |
|---|---|---|
| Chicago O'Hare | `USA_IL_Chicago.OHare.Intl.AP.725300_TMYx.2011-2025.epw` | https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/IL_Illinois/USA_IL_Chicago.OHare.Intl.AP.725300_TMYx.2011-2025.zip |
| Frankfurt Main | `DEU_HE_Frankfurt.AP.106370_TMYx.2011-2025.epw` | https://climate.onebuilding.org/WMO_Region_6_Europe/DEU_Germany/HE_Hessen/DEU_HE_Frankfurt.AP.106370_TMYx.2011-2025.zip |
| Singapore Changi | `SGP_SG_Singapore-Changi.Intl.AP.486980_TMYx.2011-2025.epw` | https://climate.onebuilding.org/WMO_Region_5_Southwest_Pacific/SGP_Singapore/SGP_SG_Singapore-Changi.Intl.AP.486980_TMYx.2011-2025.zip |

Pass criteria. The owner decided on 2026-12-11 ("A2 B2") how AC2 and AC7 are judged; the
tolerances themselves are the PLAN values, unchanged.

- **AC1**: AMY parses, 8760 rows, no missing core field, and the attribution to GHCNh (station
  mode), ERA5 and NASA POWER is present in the EPW COMMENTS (PLAN section 9, item 2). Station mode
  only: at every hour where the regularised GHCNh observation exists and the history kept it, the
  EPW value equals it to EPW rounding, for **every GHCNh variable the EPW writes straight from the
  observations**: dry bulb, dew point, station pressure, wind speed, wind direction (compared on
  the circle), total and opaque sky cover, visibility, ceiling height (the canonical value of
  22000 m or more is the EPW code 77777), liquid precipitation depth and snow depth. The
  "regularised" values come from a second run of the pipeline's own `regularise()` on the raw GHCNh
  reports, so this checks that QC, gap filling and the EPW writer keep the regularised values; it
  does not check the regulariser itself. In reanalysis mode there are no observations, so only
  parse, row count, core fields and attribution are checked.
  Not compared, with the reason:
  - sea-level pressure and altimeter setting: GHCNh provides them but the EPW has no field for
    them (they only help derive station pressure where it is missing);
  - relative humidity, humidity ratio, wet bulb, enthalpy: derived from dry bulb, dew point and
    pressure, not observed;
  - GHI, DNI, DHI, illuminance, horizontal IR, extraterrestrial radiation: not station
    observations (NASA POWER satellite model, derived or computed);
  - present weather, albedo, precipitable water, aerosol optical depth, days since snow: no GHCNh
    variable is read for them and the EPW writes the missing code;
  - liquid precipitation quantity (hours): set to 1 h wherever a depth exists, no observation of
    its own.
- **AC2, pass criterion = same-year comparison (A2)**. Each TMYx month is compared with
  MeteoMan's own 2008-2022 history (the same hourly series the TMY is selected from) for the same
  station and month, **in the year TMYx took that month from**. The source year of a TMYx month
  is the year in its EPW data rows (the most frequent one; a few hours at the month edges can carry
  the neighbouring year). Delta = MeteoMan - TMYx. Per month: mean DB |d| <= 1.5 K, mean dew point
  |d| <= 2.0 K, monthly GHI total within 15 % (TMYx months >= 20 kWh/m2) or 3 kWh/m2 (smaller
  months); over the comparable months: mean |d| of DB <= 0.8 K, of dew point <= 1.0 K, and the
  annual GHI (the sum of the comparable months) within 8 %. A month whose TMYx source year is
  outside 2008-2022 (for example Chicago March 2024) is **not comparable**: it is neither a pass nor
  a fail, it is counted and reported, and the criterion is judged on the remaining months. Owner
  decision Q-D (2026-12-12): at least 6 of the 12 months must be comparable at a station; with
  fewer the station is **not evaluable** (not a pass). Owner decision C1 (2026-12-12): a named
  waiver list in the script excludes single station-months from the station verdict; a waived
  month stays a failed month in the tables ("FAIL (waived by owner)") and the station reads
  "PASS with N waived month(s)". Today's only waiver is Chicago GHI February 2011. February 29
  is dropped from the history before it is aggregated (TMYx months have 28 days).
- **AC2 diagnostic, typical-year table**: the MeteoMan TMY (selected from 2008-2022) against the
  TMYx typical year with the same tolerances. The two use different selection methods and windows,
  so this is reported and explained but is not a pass criterion.
- **AC7, pass criterion = centroid (B2)**: over the whole 15-year history, on clear days (daily
  GHI >= 0.65 x daily extraterrestrial horizontal radiation; at least 20 such days, else not
  evaluable), the daily centroid of the hourly GHI minus the centroid of the hourly extraterrestrial
  radiation (hour h is centred at h - 0.5, LST), averaged over the clear days, is within
  +-10 min.
- **AC7 diagnostic, peak-hour rule**: peak-GHI hour equals the hour containing solar noon (LST) on
  >= 90 % of clear days, days with solar noon within 10 min of an hour boundary excluded. Reported
  for the AMY year, the TMY year and the whole history; it is not a pass criterion.
- **AC5** (Chicago, owner step): `chicago/chicago_monthly_cooling_db_0.4pct.csv` in the run folder
  holds the MeteoMan monthly cooling DB 0.4 % values for the owner to compare by hand with the
  published monthly design conditions. No ASHRAE data is in the repository.
- **AC4**: `scripts/eplus_check.py` on every generated EPW and DDY. `check` keeps the stored
  EnergyPlus results when `ENERGYPLUS_DIR` is not set.

## Results

<!-- BEGIN GENERATED (scripts/validate_reference.py doc) -->
Run folder `validation/2026-12-11/` on the external drive. AMY year 2022; TMY and DDY from 2008-2022; independent TMY: TMYx 2011-2025. The commit that made the products was not recorded: this run predates the field in `DONE.json`. Their `DONE.json` files give the finish times 2026-12-11T23:49:18+00:00 to 2026-12-12T00:26:22+00:00 UTC. The checks below ran at commit `f1bd494` (working tree not clean).

### Summary

| Station | Mode run | AC1 | AC2 same-year (DB) | AC2 same-year (dew point) | AC2 same-year (GHI) | Months compared | AC7 (centroid) | EnergyPlus |
|---|---|---|---|---|---|---|---|---|
| Chicago O'Hare | station | PASS | PASS | PASS | PASS with 1 waived month | 10 of 12 | PASS (-2.0 min) | pass |
| Frankfurt Main | reanalysis | PASS | PASS | PASS | PASS | 9 of 12 | PASS (+1.6 min) | pass |
| Singapore Changi | reanalysis | PASS | PASS | PASS | PASS | 9 of 12 | PASS (+3.5 min) | pass |

**Not comparable:** 8 of the 36 station-months have a TMYx source year outside the 2008-2022 history. They are counted here and are neither a pass nor a fail; they appear only in the typical-year diagnostic below.

### Chicago O'Hare (USW00094846, US, humid continental), mode station

**AC1** PASS. AMY file parses; 8760 rows (expected 8760); missing core values: 0.

Attribution in the EPW COMMENTS (PLAN section 9, item 2): ERA5 present, GHCNh present, POWER present.

Equality with the regularised observations at observed hours (EPW value vs a second regularisation of the raw reports with the same `regularise()`; it checks that QC, fill and the EPW writer keep the regularised values, not the regulariser itself):

| Variable | Observed hours | Compared (kept) | Dropped by QC/other | Mismatches | Max abs diff | Tolerance (EPW rounding) |
|---|---|---|---|---|---|---|
| ceiling_height_m | 8758 | 8758 | 0 | 0 | 0.000 | 0.5 |
| dew_point_c | 8760 | 8715 | 45 | 0 | 0.000 | 0.05 |
| dry_bulb_c | 8760 | 8734 | 26 | 0 | 0.000 | 0.05 |
| opaque_sky_cover_tenths | 8760 | 8760 | 0 | 0 | 0.500 | 0.5 |
| precip_mm | 8557 | 8557 | 0 | 0 | 0.000 | 0.05 |
| snow_depth_cm | 182 | 182 | 0 | 0 | 0.000 | 0.5 |
| station_pressure_pa | 8665 | 8665 | 0 | 0 | 0.000 | 0.5 |
| total_sky_cover_tenths | 8760 | 8760 | 0 | 0 | 0.500 | 0.5 |
| visibility_km | 8760 | 8760 | 0 | 0 | 0.047 | 0.05 |
| wind_dir_deg | 8672 | 8672 | 0 | 0 | 0.000 | 0.5 |
| wind_speed_ms | 8760 | 8760 | 0 | 0 | 0.000 | 0.05 |

**AC2 (same-year criterion)** PASS with 1 waived month against `USA_IL_Chicago.OHare.Intl.AP.725300_TMYx.2011-2025.epw`: each TMYx month against MeteoMan's 2008-2022 history for the same month in the year TMYx took it from; 10 of 12 months comparable, not comparable (TMYx source year outside the history): Mar, Aug. Delta = MeteoMan - TMYx.

| Month | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Max/mean \|d\| |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TMYx source year | 2016 | 2011 | 2024 (n/c) | 2019 | 2020 | 2016 | 2018 | 2023 (n/c) | 2015 | 2015 | 2022 | 2020 | |
| DB mean delta (K) | -0.01 | -0.00 | n/c | +0.09 | +0.38 | -0.01 | +0.00 | n/c | +0.00 | +0.09 | +0.12 | -0.01 | 0.38 / 0.07 |
| DP mean delta (K) | +0.02 | +0.02 | n/c | -0.36 | -0.33 | -0.60 | -1.26 | n/c | -0.18 | +0.05 | -0.13 | -0.09 | 1.26 / 0.30 |
| GHI delta (%) | -11.7 | **-26.3** (waived) | n/c | -5.2 | -0.9 | -3.3 | -5.3 | n/c | -2.8 | +2.5 | -4.9 | -3.3 | annual -5.1 |
| GHI MeteoMan (kWh/m2) | 52 | 62 | n/c | 136 | 172 | 196 | 197 | n/c | 132 | 93 | 64 | 48 | 1153 |
| GHI TMYx (kWh/m2) | 59 | 84 | 129 | 143 | 174 | 203 | 208 | 177 | 136 | 90 | 67 | 50 | 1215 |

DB: months PASS (limit 1.5 K), mean over the comparable months PASS (limit 0.8 K). Dew point: months PASS (limit 2.0 K), mean PASS (limit 1.0 K). GHI: months **FAIL** (1 month outside tolerance: Feb, waived by owner, see below) (15 % or 3 kWh/m2), annual over the comparable months PASS (limit 8 %). Bold = outside tolerance; n/c = not comparable.

Months outside tolerance: GHI: Feb.

**Waived month:** February 2011 GHI -26.3 % (limit 15 %): **FAIL (waived by owner)**, owner 2026-12-12. It is a failed month, not a pass; the tolerance is unchanged. TMYx reports clear-sky-like irradiance on overcast days over snow (kt 0.57-0.68 under 10/10 sky cover on 23-25 Feb 2011); on clear days both files agree to about 5 % (−5.2 % to +4.3 % on Feb 4, 10, 18 and 19). See Findings.

AC2 diagnostic, typical-year table (MeteoMan TMY, 2008-2022 selection, against the TMYx typical year; different selection method and window, so it is reported, not a pass criterion; it would be **FAIL** against the tolerances):

| Month | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Max/mean \|d\| |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DB mean delta (K) | +1.29 | +1.17 | **-3.66** | +0.13 | +1.23 | +0.00 | -0.81 | -0.07 | -0.75 | +0.09 | -0.78 | -0.08 | 3.66 / 0.84 |
| DP mean delta (K) | +0.31 | +0.41 | -1.45 | -0.34 | +1.00 | -0.59 | -0.43 | -0.26 | -1.69 | +0.05 | +0.36 | +1.62 | 1.69 / 0.71 |
| GHI delta (%) | -7.0 | -7.1 | -10.1 | -5.2 | -6.1 | -3.3 | -7.4 | -7.3 | +4.1 | +2.5 | -6.5 | -5.1 | annual -5.0 |

Typical-year month 3: the TMY took it from 2011 (DB 2.31 C; all years 3.89 C, range -0.18 to 11.93, sd 3.07); TMYx month mean DB 5.96 C, dew point -1.14 C; MeteoMan TMY dew point -2.59 C (all years -2.53 C).

**AC7 (centroid criterion)** PASS. 1332 clear days (daily GHI >= 0.65 x daily extraterrestrial) of 5479 in the 2008-2022 history; the GHI centroid minus the extraterrestrial centroid is -2.0 min on average (median -2.1, sd 5.7); limit +-10 min.

AC7 diagnostic, peak-hour rule (peak-GHI hour equals the hour containing solar noon; days with solar noon within 10 min of an hour boundary excluded; reported only, threshold 90 %):

| Sample | Clear days | Tested | Peak in noon hour | Share | Offsets (first peak - noon hour) |
|---|---|---|---|---|---|
| AMY 2022 | 99 | 45 | 39 | 86.7 % | -1 h: 1, +0 h: 39, +1 h: 5 |
| TMY year | 94 | 40 | 37 | 92.5 % | -1 h: 2, +0 h: 37, +1 h: 1 |
| history 2008-2022 | 1332 | 575 | 487 | 84.7 % | -2 h: 1, -1 h: 21, +0 h: 487, +1 h: 62, +2 h: 4 |

EnergyPlus check (amy+ddy): pass.
EnergyPlus check (tmy+ddy): pass.

### Frankfurt Main (GMI0000EDDF, Europe, temperate oceanic), mode reanalysis

**AC1** PASS. AMY file parses; 8760 rows (expected 8760); missing core values: 0.

Attribution in the EPW COMMENTS (PLAN section 9, item 2): ERA5 present, POWER present.

Equality with observations: not applicable (reanalysis mode: no station observations (non-US station, v1 licensing decision); AC1 equality does not apply). Checked: parse, row count, no missing core fields.

**AC2 (same-year criterion)** PASS against `DEU_HE_Frankfurt.AP.106370_TMYx.2011-2025.epw`: each TMYx month against MeteoMan's 2008-2022 history for the same month in the year TMYx took it from; 9 of 12 months comparable, not comparable (TMYx source year outside the history): Feb, Oct, Nov. Delta = MeteoMan - TMYx.

| Month | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Max/mean \|d\| |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TMYx source year | 2016 | 2023 (n/c) | 2020 | 2019 | 2016 | 2021 | 2014 | 2019 | 2019 | 2024 (n/c) | 2024 (n/c) | 2019 | |
| DB mean delta (K) | -0.14 | n/c | -0.62 | -0.62 | -0.55 | -0.91 | -1.00 | -0.20 | -0.25 | n/c | n/c | -0.24 | 1.00 / 0.50 |
| DP mean delta (K) | +0.02 | n/c | -0.54 | +0.03 | +0.58 | -0.06 | -0.39 | -0.51 | -0.58 | n/c | n/c | -0.27 | 0.58 / 0.33 |
| GHI delta (%) | -1.0 | n/c | +6.0 | -7.1 | -7.3 | -0.2 | -2.2 | -6.6 | -2.8 | n/c | n/c | +2.7 | annual -3.2 |
| GHI MeteoMan (kWh/m2) | 25 | n/c | 99 | 130 | 154 | 171 | 163 | 143 | 100 | n/c | n/c | 21 | 1005 |
| GHI TMYx (kWh/m2) | 25 | 49 | 93 | 140 | 166 | 171 | 166 | 153 | 103 | 57 | 28 | 20 | 1038 |

DB: months PASS (limit 1.5 K), mean over the comparable months PASS (limit 0.8 K). Dew point: months PASS (limit 2.0 K), mean PASS (limit 1.0 K). GHI: months PASS (15 % or 3 kWh/m2), annual over the comparable months PASS (limit 8 %). Bold = outside tolerance; n/c = not comparable.

AC2 diagnostic, typical-year table (MeteoMan TMY, 2008-2022 selection, against the TMYx typical year; different selection method and window, so it is reported, not a pass criterion; it would be **FAIL** against the tolerances):

| Month | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Max/mean \|d\| |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DB mean delta (K) | **-1.62** | -0.20 | -1.36 | -1.11 | -0.54 | **-2.66** | +0.62 | -0.74 | +0.31 | **-2.33** | -1.43 | -0.48 | 2.66 / 1.12 |
| DP mean delta (K) | **-2.01** | +0.46 | -0.43 | -0.79 | +0.60 | **-2.50** | **-2.43** | -0.58 | +1.93 | **-2.82** | -0.75 | +0.17 | 2.82 / 1.29 |
| GHI delta (%) | -11.0 | -11.2 | -3.3 | -1.8 | -7.3 | +1.5 | +3.0 | -1.5 | -8.6 | +3.3 | -6.2 | **-15.4** | annual -2.8 |

Typical-year month 1: the TMY took it from 2019 (DB 1.47 C; all years 1.98 C, range -2.42 to 5.35, sd 2.31); TMYx month mean DB 3.08 C, dew point 0.98 C; MeteoMan TMY dew point -1.03 C (all years -0.19 C).

Typical-year month 10: the TMY took it from 2021 (DB 9.79 C; all years 10.53 C, range 8.74 to 12.94, sd 1.33); TMYx month mean DB 12.11 C, dew point 9.68 C; MeteoMan TMY dew point 6.86 C (all years 7.6 C).

Typical-year month 6: the TMY took it from 2008 (DB 18.4 C; all years 18.21 C, range 16.3 to 21.21, sd 1.44); TMYx month mean DB 21.06 C, dew point 13.72 C; MeteoMan TMY dew point 11.22 C (all years 11.45 C).

Typical-year month 7: the TMY took it from 2015 (DB 21.72 C; all years 20.04 C, range 16.86 to 22.39, sd 1.47); TMYx month mean DB 21.09 C, dew point 14.47 C; MeteoMan TMY dew point 12.05 C (all years 12.22 C).

**AC7 (centroid criterion)** PASS. 438 clear days (daily GHI >= 0.65 x daily extraterrestrial) of 5479 in the 2008-2022 history; the GHI centroid minus the extraterrestrial centroid is +1.6 min on average (median +1.9, sd 5.7); limit +-10 min.

AC7 diagnostic, peak-hour rule (peak-GHI hour equals the hour containing solar noon; days with solar noon within 10 min of an hour boundary excluded; reported only, threshold 90 %):

| Sample | Clear days | Tested | Peak in noon hour | Share | Offsets (first peak - noon hour) |
|---|---|---|---|---|---|
| AMY 2022 | 39 | 39 | 37 | 94.9 % | +0 h: 37, +1 h: 2 |
| TMY year | 38 | 37 | 34 | 91.9 % | -1 h: 2, +0 h: 34, +1 h: 1 |
| history 2008-2022 | 438 | 437 | 398 | 91.1 % | -1 h: 21, +0 h: 398, +1 h: 18 |

EnergyPlus check (amy+ddy): pass.
EnergyPlus check (tmy+ddy): pass.

### Singapore Changi (SNI0000WSSS, tropical, equatorial), mode reanalysis

**AC1** PASS. AMY file parses; 8760 rows (expected 8760); missing core values: 0.

Attribution in the EPW COMMENTS (PLAN section 9, item 2): ERA5 present, POWER present.

Equality with observations: not applicable (reanalysis mode: no station observations (non-US station, v1 licensing decision); AC1 equality does not apply). Checked: parse, row count, no missing core fields.

**AC2 (same-year criterion)** PASS against `SGP_SG_Singapore-Changi.Intl.AP.486980_TMYx.2011-2025.epw`: each TMYx month against MeteoMan's 2008-2022 history for the same month in the year TMYx took it from; 9 of 12 months comparable, not comparable (TMYx source year outside the history): Feb, Apr, Jun. Delta = MeteoMan - TMYx.

| Month | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Max/mean \|d\| |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TMYx source year | 2015 | 2025 (n/c) | 2022 | 2023 (n/c) | 2014 | 2024 (n/c) | 2022 | 2020 | 2021 | 2021 | 2021 | 2019 | |
| DB mean delta (K) | -0.73 | n/c | -0.72 | n/c | -0.73 | n/c | -0.54 | -0.52 | -0.65 | -0.54 | -0.04 | -0.29 | 0.73 / 0.53 |
| DP mean delta (K) | -0.04 | n/c | +0.07 | n/c | -0.54 | n/c | +0.11 | -0.03 | -0.52 | -0.38 | -0.27 | -0.27 | 0.54 / 0.25 |
| GHI delta (%) | +1.1 | n/c | -5.1 | n/c | -1.5 | n/c | -5.4 | -7.5 | -0.8 | -2.3 | -1.2 | +0.3 | annual -2.6 |
| GHI MeteoMan (kWh/m2) | 156 | n/c | 165 | n/c | 144 | n/c | 143 | 140 | 145 | 150 | 129 | 126 | 1297 |
| GHI TMYx (kWh/m2) | 154 | 150 | 173 | 154 | 146 | 134 | 151 | 151 | 146 | 153 | 130 | 126 | 1331 |

DB: months PASS (limit 1.5 K), mean over the comparable months PASS (limit 0.8 K). Dew point: months PASS (limit 2.0 K), mean PASS (limit 1.0 K). GHI: months PASS (15 % or 3 kWh/m2), annual over the comparable months PASS (limit 8 %). Bold = outside tolerance; n/c = not comparable.

AC2 diagnostic, typical-year table (MeteoMan TMY, 2008-2022 selection, against the TMYx typical year; different selection method and window, so it is reported, not a pass criterion; it would be PASS against the tolerances):

| Month | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Max/mean \|d\| |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DB mean delta (K) | -0.25 | -0.81 | -1.17 | -1.16 | -0.61 | -0.97 | -1.11 | -0.84 | -0.65 | -0.91 | -0.40 | -0.29 | 1.17 / 0.76 |
| DP mean delta (K) | +0.70 | +0.15 | -0.64 | -0.03 | -0.29 | -0.31 | -0.32 | -0.36 | -0.45 | -0.65 | -0.32 | -0.27 | 0.70 / 0.37 |
| GHI delta (%) | -2.4 | -3.1 | -2.5 | -2.6 | -2.0 | +2.1 | -10.4 | -8.2 | -6.1 | -8.5 | -4.2 | +0.3 | annual -4.1 |

**AC7 (centroid criterion)** PASS. 27 clear days (daily GHI >= 0.65 x daily extraterrestrial) of 5479 in the 2008-2022 history; the GHI centroid minus the extraterrestrial centroid is +3.5 min on average (median +3.1, sd 3.3); limit +-10 min.

AC7 diagnostic, peak-hour rule (peak-GHI hour equals the hour containing solar noon; days with solar noon within 10 min of an hour boundary excluded; reported only, threshold 90 %):

| Sample | Clear days | Tested | Peak in noon hour | Share | Offsets (first peak - noon hour) |
|---|---|---|---|---|---|
| AMY 2022 | 0 | 0 | 0 | n/a | none |
| TMY year | 2 | 1 | 1 | 100.0 % | +0 h: 1 |
| history 2008-2022 | 27 | 10 | 7 | 70.0 % | -1 h: 3, +0 h: 7 |

EnergyPlus check (amy+ddy): pass.
EnergyPlus check (tmy+ddy): pass.
<!-- END GENERATED -->

## Findings raised to the owner

Nothing was tuned; no tolerance was changed. Figures are from the tables above.

Passed: AC1 at all three stations, now on all 11 observed variables at Chicago and with the
attribution present everywhere; AC2 (same-year) at Frankfurt and Singapore on all three variables
and at Chicago for DB and dew point; AC7 (centroid) at all three stations (Chicago -2.0 min,
Frankfurt +1.6 min, Singapore +3.5 min against a +-10 min limit); `eplus_check.py` on all 6 EPW and
3 DDY files (0 severe, 0 fatal; EnergyPlus 26.2.0, aarch64 Linux). Chicago AC2 GHI passes only with
the one waived month in item 1. Failed or open:

1. **Chicago AC2 (same-year) GHI, February 2011: -26.3 % (62 against 84 kWh/m2; limit 15 %).
   Waived by the owner on 2026-12-12 (decision C1) as one explained station-month: shown as
   "FAIL (waived by owner)", never as a pass; Chicago's AC2 verdict reads "PASS with 1 waived
   month". The tolerance is unchanged and the waiver is the named entry `AC2_WAIVERS` in the
   script.** This is the only month outside a tolerance in the same-year comparison. In that
   month DB and dew point equal TMYx to 0.0 K and 0.02 K, so both files see the same weather but
   not the same irradiance. Daily diagnosis (architect, daily sums from the 2008-2022 history
   against the TMYx file's own sky and snow columns): on clear days the two files agree to about
   5 % (−5.2 % to +4.3 % on Feb 4, 10, 18 and 19: Feb 4 -1.5 %, Feb 10 -5.2 %, Feb 18 +4.3 %, Feb 19 -1.3 %), with DB equal to 0.1 K on every
   day. The whole gap comes from overcast days with snow on the ground (the month after the
   1-2 Feb 2011 blizzard; TMYx snow depth 14-53 cm until Feb 17): on Feb 23-25 the TMYx file itself
   reports 10/10 total sky cover with a daily clearness index kt of 0.57-0.68, which is implausibly
   high for a fully overcast day, while MeteoMan (NASA POWER) gives 0.28-0.35; on Feb 1, 5, 6 and 11
   MeteoMan is 42-49 % lower. Both are satellite-model products, so the comparison cannot say
   which is right, but the evidence points at the reference file's cloudy days over snow, not at a
   MeteoMan defect. MeteoMan's GHI (NASA POWER) is lower than TMYx in 9 of the 10 comparable
   months (-0.9 to -26.3 %; -0.9 to -11.7 % without February, October +2.5 %), annual -5.1 %
   (inside 8 %).
2. **Not comparable months: 8 of 36** (Chicago March 2024 and August 2023; Frankfurt February 2023,
   October and November 2024; Singapore February 2025, April 2023, June 2024). TMYx drew them from
   years after 2022, so MeteoMan's 2008-2022 history has nothing to compare them with. They are not
   counted as passes. They show in the typical-year table only: Chicago March is -3.66 K there,
   because the MeteoMan TMY took March from 2011 (a cool month, 2.31 C) and TMYx from 2024
   (5.96 C); in the months that can be compared MeteoMan DB equals TMYx to 0.4 K (mean 0.07 K).
   Running the history to 2025 would make these months comparable; that is a decision for the
   owner (new downloads, ERA5 key).
3. **Reanalysis stations run colder than TMYx.** With the same source year, MeteoMan DB is lower
   than TMYx in every comparable month at Frankfurt (-0.14 to -1.00 K, mean 0.50 K) and Singapore
   (-0.04 to -0.73 K, mean 0.53 K), inside the limits. This is the ERA5 0.25 degree grid
   cell against a station, the case the plan's risk R4 describes; it is now measured. The typical-year
   table makes Frankfurt look worse (DB up to 2.66 K, mean 1.12 K) because it also contains the
   selection and window differences: it would fail the tolerances, and it is not the criterion.
4. **AC7 peak-hour rule (diagnostic): Chicago 84.7 % over the 15 years (487 of 575 tested days;
   86.7 % on the AMY year), Frankfurt 91.1 %, Singapore 70 % on 10 days.** The centroid shows no
   timing offset at any station, so a time shift is not the cause. The misses are mostly one hour early
   or late (Chicago 21 and 62 of 575; 5 are two hours off, 1 early and 4 late). The rule looks at a single peak hour, so where solar noon
   is not near the middle of an hour a small difference between neighbouring hours flips it, and
   NASA POWER hourly values come from a 3-hourly satellite product. At Chicago 757 of 1332 clear
   days are excluded because solar noon lies within 10 min of an hour boundary. Singapore has 27
   clear days over the 15 years, enough for the centroid (20 needed) but too few for the peak rule.
5. EnergyPlus warnings, not failures: Frankfurt AMY has one psychrometric warning at 7 March
   17:00 (wet-bulb solver, temperature outside the range inside a sub-step); Chicago TMY has one
   wet-bulb convergence warning. Worth a look by the developer of the psychrometrics module.
6. AC5 is the owner's manual step (Chicago CSV, see the owner guide).
7. The Frankfurt and Singapore AMY reports carry 12 `MONTH_EXCLUDED` warnings each ("100.0 % of
   core hours not observed"): in reanalysis mode no hour is observed by design, so this is noise
   (existing product behaviour, outside this task).
8. The commit that made the stored products is not recorded in the stored run (`DONE.json`
   predates the field). New runs record it.
