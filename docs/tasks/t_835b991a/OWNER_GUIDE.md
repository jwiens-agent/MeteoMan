# Shared LST conversion (card t_835b991a)

## What changed and why
Converting UTC to local standard time with a float-hour offset such as 5.1 put some values 1 ns before the hour. Quality control then filed Jan 1 hour 1 under December while `epw_fields` filed it under January. There is now one helper, `timegrid.to_lst(idx, tz_offset_h)`, which rounds the offset to whole seconds, as the grid builder does. It replaces the old expression in `HourlyData.fill_counts`, `epw/build.py`, `preprocess/fill.py`, `ground.py`, `qc.py`, `design/stats.py` and `tmy/fs.py`.

Also in `preprocess/qc.py` (T15 follow-ups): the `stuck_tolerance` knob is gone (stuck = exactly equal, calm = speed exactly 0; no test used it). `dp_correction_band_k` must be finite and ≥ 0, and the `1e-9` fudge is removed. The module docstring now says provenance is unchanged after a correction, and that consistency compares only pairs that survived the range, step and stuck checks.

## Run it
`uv sync --locked && uv run pytest -q` should give 1278 passed. `uv run pytest tests/unit/test_timegrid_lst.py -q` should give 84 passed.

## Manual checks
1. `uv run python -c "from meteoman.timegrid import *; g=lst_grid('2023-12-31','2024-01-01',5.1); print(to_lst(g,5.1)[0], epw_fields(g,5.1)[:2][0][-1])"` prints `2023-12-31 01:00:00 2024`.
2. `uv run python -c "from meteoman.preprocess.qc import QcConfig; QcConfig(dp_correction_band_k=-1)"` raises ValueError.

## Files to read, in order
1. `src/meteoman/timegrid.py`: the new `to_lst`.
2. `src/meteoman/preprocess/qc.py`: knob removal, validation, docstring.
3. `core/model.py`, `epw/build.py`, `preprocess/fill.py`, `preprocess/ground.py`, `design/stats.py`, `tmy/fs.py`: one-line swaps to `to_lst(...) - 1 h`.
4. `tests/unit/test_timegrid_lst.py`: one parametrised test per consumer; `tests/unit/preprocess/test_qc.py`: band tests.

## Limits
`epw/convert.py` still uses the integer EPW header offset, which is not affected. The jobs and ddy modules are not touched. The older note in `docs/tasks/t_0329ba04/OWNER_GUIDE.md` mentions `stuck_tolerance` and is left as history.
