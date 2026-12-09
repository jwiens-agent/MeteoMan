# T23 test handoff

## Setup
```
git fetch origin && git checkout feat/t23-design-stats
uv sync --locked
```
Full suite: `uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest`
Expected: all green, no failures. Design tests alone: `uv run pytest tests/unit/design -q`.
API: `compute_design_stats(data: HourlyData, tz_offset_h, *, cooling_percentiles=(0.4,1,2), heating_percentiles=(99.6,99), eligibility=OBSERVED_ONLY, excluded_months=(), years=None, months=1..12) -> DesignStats`; `DesignStats.rows`, `.select(**attrs)`, `.to_csv(path=None)`.
Hour table: `HourlyData` indexed by UTC interval-end instants; the module uses core columns dry_bulb_c, dew_point_c, wind_speed_ms, station_pressure_pa (all required) and wind_dir_deg.

## Cases (all must hold; write your own independent script for each)
1. **Uniform percentiles (AC1).** 1000 hourly values 1..1000 in January (744 hours of 2019 + 256 of 2020, dp = db-5, flags 0), tz 0.
   Cooling DB 0.4/1/2 % = 996.004 / 990.01 / 980.02; heating DB 99.6/99 = 4.996 / 10.99 (= `np.quantile(x, q, method="linear")` with q = 1-p/100 cooling, (100-p)/100 heating).
   n_hours 1000, n_years 2, years (2019, 2020).
2. **MCWB/MCDB exact (AC2).** 24 January hours: 12 at db 30 with dp 15 (6) and 17 (6), 12 at db 20 dp 10. Cooling 0.4 % DB: value 30.0, 12 coincident hours, MCDB 30.0, mean dp 16.0, MCWB = mean of wet bulb(30,15) and wet bulb(30,17) at 101325 Pa (use your own psychrometric formula; about 21 °C), band 0.5.
3. **Band widening (AC3).** db = 1,2,...,100 (one hour each): cooling 2 % DB row has band 8.0, 4 doublings (`band_widenings == 4`), >= 10 coincident hours; CSV `band` = 8.0. Dense data (2000 values over 0..100 in January): band 0.5, not widened. Enthalpy rows start at 1000 J/kg.
4. **Daily range (AC4).** Day1 linspace(10,20,24), day2 linspace(12,18,24), day3 linspace(0,30,24), day4 linspace(10,40,24) with its first 6 hours non-observed (flag 1). Cooling 12 %: only day 3 qualifies (day 4 has 18 valid hours < 20): daily_range_k = 30.0. A day with exactly 20 valid hours qualifies; 19 does not.
5. **PCWD.** Directions 88, 92, 90 (sector 90) vs 270, 271 -> 90; 358, 2 -> 360; 94.9 -> 90, 95.0 -> 100; speeds <= 0.5 ignored; none left -> blank in CSV. Only hours inside the band are used.
6. **Exclusions (AC5).** `excluded_months=[(2020,1)]` removes January 2020 hours, row shows years (2019,) and excluded_months `2020-01` in the CSV. Hours with flag != 0 (any core variable) are unused by default; `eligibility={0,5}` or a callable includes them.
7. **CSV (AC6).** First line is exactly `month,type,metric,percentile,value,coincident_db_c,coincident_wb_c,coincident_dp_c,coincident_h_j_kg,wind_speed_ms,wind_dir_deg,daily_range_k,band,n_coincident_hours,n_hours,n_years,years,excluded_months`; one row per month x type x metric x percentile (default 10 rows per month with data).
8. **Configurable percentiles (AC7).** `cooling_percentiles=(5,)`, `heating_percentiles=(95,90)` give exactly those rows.
9. **Negative enthalpy.** db -40..-20, dp = db-4: enthalpy percentiles and coincident h negative, equal to `np.quantile` of your own enthalpy 1006 t + W (2501000 + 1860 t); CSV keeps the minus sign.

## Edge cases
- tz offset -6: interval ending 2020-02-01 06:00 UTC is hour 24 of Jan 31 (January); 07:00 UTC is February. Fractional offsets (5.75) work.
- A month with no eligible hours yields no rows. Missing core column -> `ValueError`.
- Fewer than 10 coincident hours even after 4 doublings: reported as is (n_coincident_hours < 10, band 8x).
- Do not edit src/meteoman core, psychro, timegrid, solar, tmy, epw, ddy, PLAN.md.
