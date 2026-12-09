# T9 round 2 owner guide

Round 1 left `sun_up` (is the hour night?) depending on neighbouring rows and on a sampled test. Now each row uses its own start and end, plus the upper transit of the sun clamped into the hour (the only place elevation can peak inside an hour), so the test is exact.

Check: `uv run pytest -q tests/unit/solar` passes. Read, in order: `src/meteoman/solar/position.py` (`_nearest_transit`, `interval_sun`), `tests/unit/solar/test_solar_round2.py`, then the two owner-guide edits.

Limits: transit time uses the Spencer equation of time (error of seconds; elevation is flat there). `sun_up_fraction` remains sample-based.
