# T9 round 3 owner guide

Round 2's "exact" night test could zero real sunlight by a hair (sun peaking 0.0001 deg above the horizon between probes). Now `interval_sun` calls an hour day if the sun is above -0.05 deg (`HORIZON_TOL_DEG`) at start, end or upper transit. Guarantee: no false night. Limit: an hour with the sun up to 0.05 deg below the horizon may count as day.

Check: `uv run pytest -q tests/unit/solar` passes. Read: `src/meteoman/solar/position.py` (`interval_sun`), `tests/unit/solar/test_solar_round3.py`, owner-guide edits in t_4a4d25d4 and t_680128c0. Pressure defaulting (`alt2pres`) is in `split_irradiance`; standalone `decompose` uses standard pressure.
