# T3 Psychrometrics: tester handoff

Branch `feat/t3-psychro`. Files: `src/meteoman/psychro.py`, `tests/unit/test_psychro.py`.

## Setup
```
git fetch origin && git checkout feat/t3-psychro
uv sync --locked
```

## Full check (all tests pass; lint and licence check clean)
```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q
```

## API (EPW units, PLAN D4)
T in degC, pressure in Pa, RH in percent, W in kg/kg, h in J/kg. Scalars in give `float` out; arrays give arrays (broadcast).
`sat_vapor_pressure(t)`, `standard_pressure(z_m)`, `w_from_dew_point(dp, p)`, `w_from_rh(t, rh, p)`, `rh_from_w(t, w, p)`, `w_from_wet_bulb(t, wb, p)`, `enthalpy(t, w)`, `w_from_t_h(t, h)`, `dew_point_from_w(w, p)`, `wet_bulb_from_w(t, w, p)`, `wet_bulb_from_rh(t, rh, p)`, `wet_bulb_from_dew_point(t, dp, p)`.

## Acceptance cases
1. **Match psychrolib within 0.1 %** (−40..+50 °C step 5, RH 0..100 %, pressures 101325, 79495, 54020 Pa): `uv run pytest -q tests/unit/test_psychro.py -k psychrolib`. Expect pass (sat pressure, W, RH, enthalpy, wet bulb, dew point).
   - Documented exception: eq. 33 (water) and eq. 35 (ice) do not join at 0 °C, so for wet bulbs within 1 K of freezing two roots exist; the test allows < 1 K there only. By hand: `wet_bulb_from_rh(10, 10, 79495)` ≈ +0.23 (water root); psychrolib gives ≈ −0.39 (ice root).
2. **Round trips within 0.01 K**: `-k roundtrip`. (T,DP)→W→DP and (T,WB)→W→WB, three pressures, including ice cases.
3. **Standard pressure**: `-k standard_pressure`. 101325 Pa at 0 m, ≈ 89874.6 at 1000 m, ≈ 79495.2 at 2000 m, each within 1 Pa of `101325*(1-2.25577e-5*z)**5.2559`.
4. **NaN in → NaN out**: `-k nan`. Scalars give a NaN float; arrays give NaN only in the NaN row.
5. **Below freezing by hand**: `w_from_rh(-10, 50, 101325)` ≈ 0.00080; `wet_bulb_from_w` of that ≈ −11.6 (below the dry bulb); `dew_point_from_w` ≈ −17.6.

## Edge cases
- RH 0 % (W = 0): wet bulb finite, dew point NaN (undefined). Negative W: wet bulb and dew point NaN.
- RH 100 %: wet bulb = dew point = dry bulb.
- Empty array in gives empty array out; 2-D arrays keep their shape.
- psychrolib appears only in tests: `grep -rn psychrolib src/` prints nothing.
