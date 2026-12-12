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

Criteria:

- **AC1**: AMY parses, 8760 rows, no missing core field. Station mode only: at every hour where the
  regularised GHCNh observation exists and the history kept it, the EPW value equals it to EPW
  rounding. In reanalysis mode there are no observations, so the equality part does not apply and
  only parse, row count and core fields are checked.
- **AC2**, per month, MeteoMan TMY minus TMYx: mean DB |d| <= 1.5 K and 12-month mean |d| <= 0.8 K;
  mean dew point |d| <= 2.0 K and 12-month mean <= 1.0 K; monthly GHI total within 15 % (months
  >= 20 kWh/m2) or 3 kWh/m2 (smaller months); annual GHI within 8 %.
- **AC7**: clear days (daily GHI >= 0.65 x daily extraterrestrial); peak-GHI hour equals the hour
  containing solar noon (LST) on >= 90 % of days; days with solar noon within 10 min of an hour
  boundary are excluded.
- **AC5** (Chicago, owner step): `chicago/chicago_monthly_cooling_db_0.4pct.csv` in the run folder
  holds the MeteoMan monthly cooling DB 0.4 % values for the owner to compare by hand with the
  published monthly design conditions. No ASHRAE data is in the repository.

## Results

<!-- BEGIN GENERATED (scripts/validate_reference.py doc) -->
Run folder `validation/2026-12-11/` on the external drive; MeteoMan commit `25dd5bd`. AMY year 2022; TMY and DDY from 2008-2022; independent TMY: TMYx 2011-2025.

### Summary

| Station | Mode run | AC1 | AC2 (DB) | AC2 (dew point) | AC2 (GHI) | AC7 | EnergyPlus |
|---|---|---|---|---|---|---|---|
| Chicago O'Hare | station | PASS | **FAIL** | PASS | PASS | **FAIL** | pass |
| Frankfurt Main | reanalysis | PASS | **FAIL** | **FAIL** | **FAIL** | PASS | pass |
| Singapore Changi | reanalysis | PASS | PASS | PASS | PASS | **NOT EVALUABLE** (no clear days) | pass |

### Chicago O'Hare (USW00094846, US, humid continental), mode station

**AC1** PASS. AMY file parses; 8760 rows (expected 8760); missing core values: 0.

Equality with the regularised observations at observed hours (EPW value vs an independent regularisation of the raw reports):

| Variable | Observed hours | Compared (kept) | Dropped by QC/other | Mismatches | Max abs diff | Tolerance (EPW rounding) |
|---|---|---|---|---|---|---|
| dew_point_c | 8760 | 8715 | 45 | 0 | 0.000 | 0.05 |
| dry_bulb_c | 8760 | 8734 | 26 | 0 | 0.000 | 0.05 |
| station_pressure_pa | 8665 | 8665 | 0 | 0 | 0.000 | 0.5 |
| wind_speed_ms | 8760 | 8760 | 0 | 0 | 0.000 | 0.05 |

**AC2** **FAIL** against `USA_IL_Chicago.OHare.Intl.AP.725300_TMYx.2011-2025.epw` (delta = MeteoMan - TMYx).

| Month | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Max/mean \|d\| |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DB mean delta (K) | +1.29 | +1.17 | **-3.66** | +0.13 | +1.23 | +0.00 | -0.81 | -0.07 | -0.75 | +0.09 | -0.78 | -0.08 | 3.66 / 0.84 |
| DP mean delta (K) | +0.31 | +0.41 | -1.45 | -0.34 | +1.00 | -0.59 | -0.43 | -0.26 | -1.69 | +0.05 | +0.36 | +1.62 | 1.69 / 0.71 |
| GHI delta (%) | -7.0 | -7.1 | -10.1 | -5.2 | -6.1 | -3.3 | -7.4 | -7.3 | +4.1 | +2.5 | -6.5 | -5.1 | annual -5.0 |
| GHI MeteoMan (kWh/m2) | 55 | 78 | 116 | 136 | 163 | 196 | 193 | 164 | 142 | 93 | 63 | 47 | 1445 |
| GHI TMYx (kWh/m2) | 59 | 84 | 129 | 143 | 174 | 203 | 208 | 177 | 136 | 90 | 67 | 50 | 1520 |

DB: months **FAIL** (limit 1.5 K), mean **FAIL** (limit 0.8 K). Dew point: months PASS (limit 2.0 K), mean PASS (limit 1.0 K). GHI: months PASS (15 % or 3 kWh/m2), annual PASS (limit 8 %). Bold = outside tolerance.

**AC7** **FAIL**. 99 clear days of 365; 54 excluded (solar noon within 10 min of an hour boundary); 45 tested; peak hour contains solar noon on 39 = 86.7 % (limit 90 %; first-peak-only rate 86.7 %).

AC7 diagnostics: first-peak hour minus noon hour over the tested days: -1 h: 1, +0 h: 39, +1 h: 5. The same rule on the TMY year: 40 days tested, 92.5 %.

AC2 month 3: the TMY took it from 2011 (DB 2.31 C; all years 3.89 C, range -0.2 to 11.92, sd 3.07); TMYx month mean DB 5.96 C, dew point -1.14 C; MeteoMan TMY dew point -2.59 C (all years -2.53 C).

EnergyPlus check (amy+ddy): pass.
EnergyPlus check (tmy+ddy): pass.

### Frankfurt Main (GMI0000EDDF, Europe, temperate oceanic), mode reanalysis

**AC1** PASS. AMY file parses; 8760 rows (expected 8760); missing core values: 0.
Equality with observations: not applicable (reanalysis mode: no station observations (non-US station, v1 licensing decision); AC1 equality does not apply). Checked: parse, row count, no missing core fields.

**AC2** **FAIL** against `DEU_HE_Frankfurt.AP.106370_TMYx.2011-2025.epw` (delta = MeteoMan - TMYx).

| Month | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Max/mean \|d\| |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DB mean delta (K) | **-1.62** | -0.20 | -1.36 | -1.11 | -0.54 | **-2.66** | +0.62 | -0.74 | +0.31 | **-2.33** | -1.43 | -0.48 | 2.66 / 1.12 |
| DP mean delta (K) | **-2.01** | +0.46 | -0.43 | -0.79 | +0.60 | **-2.50** | **-2.43** | -0.58 | +1.93 | **-2.82** | -0.75 | +0.17 | 2.82 / 1.29 |
| GHI delta (%) | -11.0 | -11.2 | -3.3 | -1.8 | -7.3 | +1.5 | +3.0 | -1.5 | -8.6 | +3.3 | -6.2 | **-15.4** | annual -2.8 |
| GHI MeteoMan (kWh/m2) | 22 | 44 | 90 | 138 | 154 | 174 | 171 | 150 | 94 | 59 | 26 | 17 | 1140 |
| GHI TMYx (kWh/m2) | 25 | 49 | 93 | 140 | 166 | 171 | 166 | 153 | 103 | 57 | 28 | 20 | 1172 |

DB: months **FAIL** (limit 1.5 K), mean **FAIL** (limit 0.8 K). Dew point: months **FAIL** (limit 2.0 K), mean **FAIL** (limit 1.0 K). GHI: months **FAIL** (15 % or 3 kWh/m2), annual PASS (limit 8 %). Bold = outside tolerance.

**AC7** PASS. 39 clear days of 365; 0 excluded (solar noon within 10 min of an hour boundary); 39 tested; peak hour contains solar noon on 37 = 94.9 % (limit 90 %; first-peak-only rate 94.9 %).

AC7 diagnostics: first-peak hour minus noon hour over the tested days: +0 h: 37, +1 h: 2. The same rule on the TMY year: 37 days tested, 91.9 %.

AC2 month 1: the TMY took it from 2019 (DB 1.48 C; all years 2.66 C, range -2.41 to 12.77, sd 3.5); TMYx month mean DB 3.08 C, dew point 0.98 C; MeteoMan TMY dew point -1.03 C (all years 0.3 C).

AC2 month 10: the TMY took it from 2021 (DB 9.78 C; all years 10.54 C, range 8.74 to 12.94, sd 1.33); TMYx month mean DB 12.11 C, dew point 9.68 C; MeteoMan TMY dew point 6.86 C (all years 7.6 C).

AC2 month 6: the TMY took it from 2008 (DB 18.39 C; all years 18.2 C, range 16.29 to 21.19, sd 1.44); TMYx month mean DB 21.06 C, dew point 13.72 C; MeteoMan TMY dew point 11.22 C (all years 11.44 C).

AC2 month 7: the TMY took it from 2015 (DB 21.72 C; all years 20.04 C, range 16.86 to 22.38, sd 1.47); TMYx month mean DB 21.09 C, dew point 14.47 C; MeteoMan TMY dew point 12.05 C (all years 12.22 C).

EnergyPlus check (amy+ddy): pass.
EnergyPlus check (tmy+ddy): pass.

### Singapore Changi (SNI0000WSSS, tropical, equatorial), mode reanalysis

**AC1** PASS. AMY file parses; 8760 rows (expected 8760); missing core values: 0.
Equality with observations: not applicable (reanalysis mode: no station observations (non-US station, v1 licensing decision); AC1 equality does not apply). Checked: parse, row count, no missing core fields.

**AC2** PASS against `SGP_SG_Singapore-Changi.Intl.AP.486980_TMYx.2011-2025.epw` (delta = MeteoMan - TMYx).

| Month | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Max/mean \|d\| |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DB mean delta (K) | -0.25 | -0.81 | -1.17 | -1.16 | -0.61 | -0.97 | -1.11 | -0.84 | -0.65 | -0.91 | -0.40 | -0.29 | 1.17 / 0.76 |
| DP mean delta (K) | +0.70 | +0.15 | -0.64 | -0.03 | -0.29 | -0.31 | -0.32 | -0.36 | -0.45 | -0.65 | -0.32 | -0.27 | 0.70 / 0.37 |
| GHI delta (%) | -2.4 | -3.1 | -2.5 | -2.6 | -2.0 | +2.1 | -10.4 | -8.2 | -6.1 | -8.5 | -4.2 | +0.3 | annual -4.1 |
| GHI MeteoMan (kWh/m2) | 151 | 145 | 169 | 150 | 143 | 136 | 135 | 139 | 137 | 140 | 125 | 126 | 1697 |
| GHI TMYx (kWh/m2) | 154 | 150 | 173 | 154 | 146 | 134 | 151 | 151 | 146 | 153 | 130 | 126 | 1769 |

DB: months PASS (limit 1.5 K), mean PASS (limit 0.8 K). Dew point: months PASS (limit 2.0 K), mean PASS (limit 1.0 K). GHI: months PASS (15 % or 3 kWh/m2), annual PASS (limit 8 %). Bold = outside tolerance.

**AC7** **NOT EVALUABLE** (no clear days). 0 clear days of 365; 0 excluded (solar noon within 10 min of an hour boundary); 0 tested; peak hour contains solar noon on 0 = nan % (limit 90 %; first-peak-only rate nan %).

AC7 diagnostics: first-peak hour minus noon hour over the tested days: none. The same rule on the TMY year: 1 days tested, 100.0 %.

EnergyPlus check (amy+ddy): pass.
EnergyPlus check (tmy+ddy): pass.
<!-- END GENERATED -->

## Findings raised to the owner

See the handoff on the card for the same text. Nothing was tuned; no tolerance was changed.

Passed: AC1 at all three stations; AC2 at Singapore (all three variables); AC2 dew point and GHI at
Chicago; AC7 at Frankfurt (94.9 %); `eplus_check.py` on all 6 EPW and 3 DDY files (0 severe, 0
fatal; EnergyPlus 26.2.0, aarch64 Linux). Failed or open:

1. **Chicago AC2 dry bulb, March (-3.66 K; limit 1.5 K), so the 12-month mean (0.84 K; limit
   0.8 K) also fails.** Cause: typical-month selection, not a data error. March year means over
   2008-2022 range from -0.2 C to 11.9 C (sd 3.1 K). The MeteoMan TMY took March from 2011 (2.31
   C, a cool March); the TMYx (2011-2025 window, other selection method) has 5.96 C. Every other
   month is within 1.3 K. Chicago GHI is 3 to 10 % lower than TMYx in 10 of 12 months (annual
   -5.0 %, inside 8 %), so a part of the DB gap in other months is not selection.
2. **Frankfurt AC2 (reanalysis mode): DB months 1, 6 and 10 (-1.62, -2.66, -2.33 K), 12-month mean 1.12
   K; dew point months 1, 6, 7, 10 (up to -2.82 K), mean 1.29 K; GHI December -15.4 % and
   January/February -11 %, annual -2.8 % (inside 8 %).** MeteoMan is colder and drier than TMYx
   in 10 of 12 months for DB, 8 of 12 for dew point. Causes seen in the stored diagnostics: months again come from single
   years (June 2008, October 2021, January 2019) that are cooler than the TMYx months; ERA5 grid
   smoothing (0.25 degree cell, no station), and a 2008-2022 window against TMYx 2011-2025, which
   contains the warmer recent years. Reanalysis is expected to be less exact than station data; this
   is the case the plan's risk R4 describes.
3. **Chicago AC7: 86.7 % (39 of 45 days; limit 90 %).** The six misses are one hour early (1) or
   one hour late (5) than the noon hour. The extraterrestrial curve peaks in the noon hour on all
   45 days, so the test convention is consistent. The AMY solar comes from NASA POWER (hourly
   satellite-model values, not ground data), likely shifting the peak (hour stamping and cloud smoothing; not isolated here)
   by one hour on near-ties. On the TMY year the same rule gives 92.5 %. No tolerance was changed.
   54 of the 99 clear days are excluded because Chicago's solar noon
   lies within 10 min of the hour boundary for much of the year, so only 45 days are tested.
4. **Singapore AC7 cannot be evaluated: no day in 2022 reaches 0.65 x extraterrestrial GHI**
   (0 clear days of 365; equatorial cloud and humidity). The criterion needs a different threshold
   or a multi-year sample at such sites; the owner decides.
5. EnergyPlus warnings, not failures: Frankfurt AMY has one psychrometric warning at 7 March
   17:00 (wet-bulb solver, temperature outside the range inside a sub-step); Chicago TMY has one
   wet-bulb convergence warning. Worth a look by the developer of the psychrometrics module.
6. AC5 is the owner's manual step (Chicago CSV, see the owner guide).

Singapore's reanalysis result passes AC2 although the plan expects tropical sites to be hard:
DB is 0.3 to 1.2 K cooler than TMYx in every month (mean 0.76 K).
