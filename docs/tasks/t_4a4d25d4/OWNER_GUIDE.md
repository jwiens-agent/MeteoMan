# T9 round 2 owner guide

Round 1 left `sun_up` (is the hour night?) depending on neighbouring rows and on a sampled test. Now each row uses its own start and end, plus the upper transit of the sun clamped into the hour (the only place elevation can peak inside an hour), so the test is conservative, not exact: an hour counts as day when the apparent zenith is < 90.05° (`HORIZON_TOL_DEG`) at start, end and clamped transit. Scoped guarantee: no false night whenever pvlib's apparent elevation just above its refraction cutoff is ≤ -0.05° (every default-atmosphere call); a false day can occur when the sun stays within 0.05° below the horizon all hour. Pressure defaulting (`alt2pres`) happens in `split_irradiance`; standalone `decompose` uses standard pressure.

Check: `uv run pytest -q tests/unit/solar` passes. Read, in order: `src/meteoman/solar/position.py` (`_nearest_transit`, `interval_sun`), `tests/unit/solar/test_solar_round2.py`, then the two owner-guide edits.

Limits: transit time uses the Spencer equation of time (error of seconds; elevation is flat there). `sun_up_fraction` remains sample-based.
