# T9 Owner guide: solar and sky utilities

## What changed and why
`meteoman.solar` is new. It gives the rest of the pipeline the sun and sky maths it needs:
solar position and extraterrestrial radiation for each hour-ending interval, a check that
GHI, DNI and DHI agree with each other, a split of GHI into DNI and DHI (pvlib DIRINT,
Erbs where DIRINT gives nothing), night zeroing, a clear-sky model, horizontal infrared
(Clark and Allen, as in the EnergyPlus Engineering Reference), and Perez (1990)
illuminance and zenith luminance written in-house (pvlib has none). GHI stays the master
value (D12). T15 (QC limits) and T17 (derivations) build on this.

## Run it
```
uv sync --locked
uv run pytest tests/unit/solar -q
```
Quick look at the API:
```
uv run python -c "
from meteoman import timegrid
from meteoman.solar import clear_sky, split_irradiance
g = timegrid.lst_grid('2023-06-21','2023-06-21',-6.0)
cs = clear_sky(g, 41.98, -87.9, 200.0)
r = split_irradiance(g, cs['ghi'], 41.98, -87.9, elevation_m=200.0)
print(r.frame().assign(model=r.model).iloc[10:16])"
```
Expect GHI around 900 near local noon with DNI and DHI filled, and `model` `dirint` or `erbs`
(`night` for dark hours).

## Manual checks
1. `uv run pytest tests/unit/solar -q`: all pass.
2. Solar noon (AC7): `tests/unit/solar/test_solar_position.py::test_ac7_peak_ghi_hour_contains_solar_noon_lst`
   runs five dates at Chicago (-87.9, UTC-6), Madrid (-3.7, UTC+1), Sydney (151.2, UTC+10) and
   one +5.5 zone. The hour with the highest clear-sky GHI must be the EPW hour holding solar noon.
3. Decomposition: `test_solar_split.py::test_decomposition_of_clear_sky_ghi_recovers_dni_within_10_percent`.
   Hidden DNI recovered within 10 % at zenith under 60 degrees.
4. Closure: `test_closure_holds_after_split`: after splitting, every daytime hour satisfies
   |GHI - (DNI cos z + DHI)| <= max(5 % GHI, 10 Wh/m2).
5. IR: `test_solar_sky.py` has five worked cases, the arithmetic is in the comments. Redo one
   with a calculator: Tdb 20 C, Tdp 10 C, clear sky: 0.787 + 0.764 ln(283.15/273) = 0.81489;
   times 5.6697e-8 * 293.15^4 = 418.72 gives 341.2 W/m2.
6. Perez: `test_solar_illuminance.py` has three worked cases (overcast, intermediate, clear),
   coefficients typed in from Table 4 of the paper; the code must agree within 2 %.

## Files to read, in order
1. `src/meteoman/solar/position.py`: midpoint solar position, sub-interval sun-up fraction and ETR.
2. `src/meteoman/solar/split.py`: closure rule, DIRINT/Erbs, night zeroing, `SplitResult`.
3. `src/meteoman/solar/illuminance.py`: Perez tables and equations.
4. `src/meteoman/solar/sky.py`: oktas to tenths and horizontal IR.
5. `src/meteoman/solar/clearsky.py`: hour-mean Ineichen clear sky.
6. `tests/unit/solar/*`: the evidence for each acceptance criterion.

## Decisions worth knowing
* Position is taken at the interval midpoint; ETR and the sun-up fraction average six
  sub-steps. An interval is "night" (everything zeroed) only if the sun is below the horizon
  throughout `[end - 1 h, end]`. The test is conservative: apparent zenith is checked at the row's own
  start, its own end, and the upper transit nearest the interval midpoint clamped into the
  interval (elevation within an hour peaks at one of those three), with the rule `apparent
  zenith < 90.05°` (start, end and clamped transit, with the scoped guarantee: see `interval_sun`). A row never depends on its neighbours (`sun_up` column of `interval_sun`).
  `sun_up_fraction` stays sample-based.
* Closure tolerance: max(5 % of GHI, 10 Wh/m2), checked only where zenith < 85 degrees.
* When DNI/DHI are replaced they are flagged `MODELLED` (the `modelled` series); DHI is set to
  GHI - DNI cos z so closure is exact afterwards. DNI is capped by I0 and by GHI / cos z.
* Clear-sky GHI averaged over the hour differs from a midpoint value by a few percent;
  tests feed the midpoint clear sky to the splitter for a clean DIRINT comparison.

## Known limits
* DIRINT's accuracy depends on its hour-to-hour context; the first and last hour and
  low-sun hours fall back to Erbs. Winter high-latitude cases are checked less (few
  hours with zenith < 60).
* Perez coefficients are the original 1990 Table 4 set, not later recalibrations. Zenith
  luminance is least reliable for Z < 17 or Z > 85 degrees, as the paper warns.
* The package is not wired into the pipeline yet (T15 and T17 do that). pvlib emits
  pandas deprecation warnings (`dayofyear`); they are harmless.
