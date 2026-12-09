# MeteoMan report: New York Central Park

- Product: Typical meteorological year (TMY)
- Job: `job-0001` (created 2026-12-08T12:00:00Z)
- Mode: station
- Report schema version: 1

## Site

- Location: 40.7789, -73.9692; elevation 39.6 m
- Standard time zone: UTC-5 h (no daylight saving)
- Country: US
- Station ID: USW00094728
- WMO ID: 72506

## Request

- location: {"station_id": "USW00094728"}
- mode: station
- options: {"cooling_percentiles": [0.4, 1.0, 2.0]}
- period: {"end_year": 2022, "start_year": 2008}
- product: tmy

## Warnings

- **MONTH_EXCLUDED**: 2012-10: 25.3% of core hours not observed
  - A calendar month had too large a share of non-observed hours over the core variables (dry-bulb, dew point, wind speed, pressure). It is excluded from TMY candidates and from design-day statistics.
- **FEW_YEARS**: 15 years requested
  - The typical year was built from fewer than 10 years of data, so it is less representative of the long-term climate.

## Data sources and attribution

### NOAA NCEI Global Historical Climatology Network hourly (GHCNh)

- Licence: CC0-1.0 (NOAA waiver)
- Attribution: Data from NOAA National Centers for Environmental Information (NCEI), GHCNh.
- Citation: Menne, M. J., et al., 2023. Global Historical Climatology Network-Hourly (GHCNh). Station USW00094728, 2008-2022. NOAA National Centers for Environmental Information. doi:10.25921/jp3d-3v19. 2026-12-08. https://doi.org/10.25921/jp3d-3v19
- Link: <https://doi.org/10.25921/jp3d-3v19>
- Retrieved: 2026-12-08
- Years used: 2008, 2009, 2010, 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022

### ERA5 hourly time-series data on single levels (Copernicus Climate Change Service)

- Licence: CC-BY (CDS catalogue); Licence to use Copernicus Products
- Attribution: Contains modified Copernicus Climate Change Service information 2008–2022
- Citation: Hersbach et al., 2023. ERA5 hourly time-series data on single levels from 1940 to present. Copernicus Climate Change Service (C3S) Climate Data Store (CDS). doi:10.24381/1cf1ad76
- Link: <https://doi.org/10.24381/1cf1ad76>
- Retrieved: 2026-12-08
- Years used: 2008, 2009, 2010, 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022

### NASA POWER (Prediction Of Worldwide Energy Resources), hourly

- Licence: No use restriction; citation requested
- Attribution: The data was obtained from National Aeronautics and Space Administration (NASA) Langley Research Center's Prediction Of Worldwide Energy Resources (POWER) project funded through the NASA Earth Science Division.
- Citation: The data was obtained from the POWER Project's Hourly 2.5.0 version on 2026/12/08.
- Link: <https://power.larc.nasa.gov/docs/referencing/>
- Retrieved: 2026-12-08
- Years used: 2008, 2009, 2010, 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022

### timezonefinder (library MIT; boundary data ODbL)

- Licence: Open Database License (ODbL) v1.0 (data)
- Attribution: Time zones from timezonefinder; boundary data licensed under the Open Database License (ODbL) v1.0, derived from OpenStreetMap contributors.
- Link: <https://github.com/jannikmi/timezonefinder>

### OpenStreetMap (map picker)

- Licence: Open Database License (ODbL) v1.0
- Attribution: © OpenStreetMap contributors
- Link: <https://www.openstreetmap.org/copyright>

## Quality control

| Variable | Values | Failed QC |
|---|---|---|
| dry_bulb | 131472 | 12 |

## Gap filling

| Variable | Interpolated hours | Filled from ERA5 hours |
|---|---|---|
| dry_bulb | 5 | 0 |
| pressure | 2 | 30 |

By variable, year and month:

| Variable | Month | Interpolated | Filled from ERA5 |
|---|---|---|---|
| dry_bulb | 2015-03 | 5 | 0 |
| pressure | 2015-03 | 2 | 30 |

## Excluded months

| Month | Non-observed share |
|---|---|
| 2012-10 | 25.3% |

## Solar radiation

| Year | Source |
|---|---|
| 2008 | ERA5 |
| 2009 | POWER |

Decomposition model: Erbs

## Typical meteorological year

- Years considered: 2008–2022
- Method: Sandia-style weighted ranking
- Smoothing: 12-hour blend at month boundaries

| Month | Source year |
|---|---|
| Jan | 2009 |
| Feb | 2010 |
| Mar | 2011 |
| Apr | 2012 |
| May | 2013 |
| Jun | 2014 |
| Jul | 2015 |
| Aug | 2016 |
| Sep | 2017 |
| Oct | 2018 |
| Nov | 2019 |
| Dec | 2020 |

## Design days

- Years considered: 2008–2022

- **Heating 99.6%** (heating, 99.6 %, Jan)
  - dry_bulb_c: -13.2
  - wind_speed_ms: 4.5

## Output files

| File | Size (bytes) | SHA-256 |
|---|---|---|
| `MeteoMan_TMY_nyc.epw` | 1234567 | `aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa` |

## Software

- MeteoMan 0.1.0; Python 3.12.8; numpy 2.1.0; pandas 2.2.3; pvlib 0.11.2
- EnergyPlus version targeted: 24.2
