# T9 round 1: what changed (card t_680128c0)

The architect found three defects in the solar utilities; all are fixed on the same branch and PR (#12).

1. **Night rule.** An hour was zeroed as night when no mid-hour sample had the sun up, even if the sun rose in the last minutes of the hour. Now an interval is night only if the sun is down throughout the whole hour, endpoints included. This is a conservative test, not an exact one: the sun counts as up at start, end and clamped transit at < 90.05° apparent zenith (`HORIZON_TOL_DEG`), with the scoped guarantee: no false night whenever pvlib's apparent elevation just above its refraction cutoff is ≤ -0.05° (every default-atmosphere call); a false day can occur when the sun stays within 0.05° below the horizon all hour (round 3). Read `interval_sun` in `solar/position.py` (new `sun_up` column).
2. **Pressure Series.** A pressure Series on the hour-ending grid was misaligned to the midpoint times, so DIRINT failed and every hour fell back to Erbs. It is now reindexed like GHI; missing pressure falls back to the elevation default (`alt2pres`). Dew point is aligned the same way, then forward/back-filled, and dropped when it is entirely missing. See `decompose` in `solar/split.py`.
3. **Perez zenith luminance, lowest clearness bin.** Z is floored at 0.6 rad in both the cosine and exponential terms. See `_illuminance` in `solar/illuminance.py`.

Docs in the t_f7a1a713 folder were corrected (T15/T17 references, night rule, CI pointer).

## Check it
`uv sync --locked && uv run pytest -q` should pass (611 locally). Then
`uv run pytest -q tests/unit/solar/test_solar_round1.py` runs the 16 new tests.

## Files to read
1. `src/meteoman/solar/position.py`: endpoint sun test.
2. `src/meteoman/solar/split.py`: night mask and pressure/dew alignment.
3. `src/meteoman/solar/illuminance.py`: Z' fix.
4. `tests/unit/solar/test_solar_round1.py`: regression tests.

## Limits
`sun_up_fraction` is still sample-based. Closure is only checked below 85 degrees zenith (architect accepted). Polar transitions are checked by the tester, not by new unit tests.
