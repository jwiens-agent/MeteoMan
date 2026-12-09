# T3 Psychrometrics: owner guide

## What changed and why
New module `src/meteoman/psychro.py`: the humidity and enthalpy maths that later tasks (derived EPW fields, TMY, design days) need. It follows ASHRAE Handbook—Fundamentals ch. 1: saturation pressure over ice and water, humidity ratio, RH, enthalpy, wet bulb, dew point, standard pressure from elevation. It works on single numbers and numpy arrays, in EPW units (°C, Pa, % RH, J/kg). `psychrolib` is used only in tests as an independent cross-check, never in product code.

## Run it on the Mac
```
cd <repo> && git checkout feat/t3-psychro && uv sync --locked
uv run pytest -q tests/unit/test_psychro.py
```
Then try, in `uv run python`:
```
from meteoman import psychro as p
w = p.w_from_rh(20, 50, 101325)
print(w, p.wet_bulb_from_w(20, w, 101325), p.dew_point_from_w(w, 101325), p.enthalpy(20, w))
```
Expected: W ≈ 0.00726, wet bulb ≈ 13.8 °C, dew point ≈ 9.3 °C, enthalpy ≈ 38 550 J/kg.

## Manual checks
1. `p.standard_pressure(0)` → 101325.0; `p.standard_pressure(2000)` → about 79495.
2. `w = p.w_from_rh(-10, 50, 101325); p.wet_bulb_from_w(-10, w, 101325)` → about −11.6 (below the dry bulb; ice formula).
3. `p.wet_bulb_from_rh(float("nan"), 50, 101325)` → nan.
4. Full suite: `uv run pytest -q` → all tests pass.

## Files to read, in order
1. `src/meteoman/psychro.py`: the module, with equation numbers in docstrings and comments.
2. `tests/unit/test_psychro.py`: psychrolib comparison, round trips, NaN handling, pressure.

## Known limits
- Near a wet bulb of 0 °C the ASHRAE water and ice equations do not join, so one humidity can have two valid wet bulbs less than 1 K apart. The code prefers the water root; psychrolib sometimes returns the other. Tests allow this only within 1 K of freezing.
- Dew point is NaN for W = 0 (bone-dry air).
- Wet bulb and dew point use a fixed 60-step bisection (vectorised); not tuned further for speed.
