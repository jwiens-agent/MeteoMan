# T17 Derived quantities: owner guide

## What changed and why

After QC and gap filling, the hourly history still lacks columns an EPW needs. `meteoman.preprocess.derive(data, site)` adds them: station pressure (from altimeter, sea-level pressure or elevation), relative humidity, humidity ratio, wet bulb and enthalpy (via `meteoman.psychro`), sky-cover defaults, horizontal infrared, and the solar set (closure check, decomposition, zero at night, extraterrestrial radiation, illuminance) via `meteoman.solar`. Every value it writes is flagged `DERIVED` (or `MODELLED` for a recomputed DNI/DHI). `meteoman.preprocess.ground` builds the EPW ground-temperature block at 0.5, 2 and 4 m with the Kusuda–Achenbach formula (decision D16). No existing module was edited.

## How to run

```
git checkout feat/t17-derive
uv sync --locked
uv run pytest tests/unit/preprocess -q
```
Expected: all pass, about 2 seconds.

A quick look at the output:
```
uv run python - <<'EOF'
from tests.unit.preprocess.test_derive import _history, SITE
from meteoman.preprocess import derive
out = derive(_history("2023-06-01", "2023-06-03"), SITE)
print(out.values[["dry_bulb_c","rel_humidity_pct","wet_bulb_c","ghi_wh_m2","dni_wh_m2","dhi_wh_m2"]].head(30))
print(out.flags[["wet_bulb_c","dni_wh_m2"]].head(30))
EOF
```

## Manual checks

1. Night rows (first rows are before sunrise in UTC-6): GHI, DNI, DHI show exactly `0.0`.
2. `wet_bulb_c` is never above `dry_bulb_c`; `rel_humidity_pct` is between 0 and 100.
3. Flags of `wet_bulb_c` are all 4 (DERIVED).
4. Ground temperatures: `ground_temperature_layers([-5, -3, 2, 8, 14, 19, 22, 21, 16, 9, 3, -2])` returns three layers; the deeper the layer, the smaller the yearly swing and the later the peak.

## Files worth reading, in order

1. `src/meteoman/preprocess/ground.py`: the Kusuda formula, its source and the soil-diffusivity note in the docstring.
2. `src/meteoman/preprocess/derive.py`: `derive()` step by step.
3. `tests/unit/preprocess/test_ground.py`: formula check within 0.05 K.
4. `tests/unit/preprocess/test_derive.py`: acceptance tests on a synthetic year.

## Decisions and limits

* Soil diffusivity is 0.025 ft²/h = 0.0557418 m²/day. The EnergyPlus documentation prints `2.3225760E-03`, which is exactly 0.025 ft² in m² (0.025 × 0.09290304): the digits are right but the time unit is per hour, not per day. 0.025 ft²/h is the average diffusivity Kusuda and Achenbach report (ASHRAE Trans. 71(1), 1965; also Kusuda, *Early history and future prospects of building system simulation*, IBPSA BS 1999, and ORNL 1982 B2 paper 005: "0.025 ft²/hr (0.056 m²/day)"). Matching the converter's printed header values exactly is not a goal. (Changed in fix round 1; the architect settled this.) Soil conductivity, density and specific heat are left blank in the header, as the Weather Converter does.
* Altimeter reduction uses the NWS formula; sea-level reduction uses the standard-lapse hypsometric formula; with neither, the ASHRAE elevation formula is used.
* Sky cover with no total and no opaque value defaults to 5 tenths (flagged DERIVED). This is a plan-level placeholder; tell me if another default is wanted.
* A daytime hour with GHI still missing stays NaN. Filling GHI is the gap-fill step's job (T16), not this one.
* Not tested: real station data. Everything uses a synthetic year; the pipeline wiring comes with T18.
