# T8: EnergyPlus check (tester handoff)

Kanban card: t_9ab083ec. Branch: `feat/t8-eplus-check`.

## Setup
```
git fetch origin && git checkout feat/t8-eplus-check
uv sync --locked
mkdir -p ~/scratch/<your-card-id> && cd ~/scratch/<your-card-id>
curl -L -o ep.tgz https://github.com/NREL/EnergyPlus/releases/download/v26.2.0/EnergyPlus-26.2.0-4bd7a1f26f-Linux-Ubuntu24.04-arm64.tar.gz
mkdir ep && tar -xzf ep.tgz -C ep --strip-components=1
export ENERGYPLUS_DIR=$PWD/ep          # return to the repo afterwards; delete the scratch folder at the end
```

## Cases
1. Skip without the variable. `env -u ENERGYPLUS_DIR uv run pytest -rs tests/eplus`.
   Expected: `4 passed, 3 skipped`; each skip reason contains `ENERGYPLUS_DIR is not set`. (AC: skip with message)
2. Eplus tests run. `uv run pytest -m eplus -rA` with the variable set.
   Expected: `3 passed, 4 deselected`, no skips. (AC: tests ran and passed)
3. Script on good files. Generate files with the fixtures in `tests/eplus/test_energyplus.py`
   (`synthetic_hourly`, `synthetic_design_days`, `from_hourly`, `write_epw`, `ddy_text`), then
   `uv run python scripts/eplus_check.py s.epw s.ddy; echo $?`.
   Expected: `sizing run (DDY): OK ...`, `annual run (EPW): OK ...`, exit 0.
4. Broken DDY. Copy the DDY, replace the first design day's wind speed by `999`, rerun case 3.
   Expected: `FAILED`, a `SEVERE:` line, exit 1. (AC: non-zero on severe error)
5. DDY content. In the generated DDY: one `Enthalpy` day in range (78500 and 8000 J/kg), one
   `HumidityRatio` day with a comment line (negative h -9650 J/kg); both accepted with 0 severe.
6. Bad usage. Unset the variable: `uv run python scripts/eplus_check.py a b; echo $?` gives exit 2 and
   a message naming `ENERGYPLUS_DIR`.
7. CI evidence on the exact head: the `ci` job log shows the "EnergyPlus check" step with 3 PASSED
   tests; a later run shows "Cache EnergyPlus" with a cache hit and "Download EnergyPlus" skipped; the
   job is under 10 minutes. Quote these lines in TEST_REPORT.md.

## Edge cases
- Missing `energyplus` in `ENERGYPLUS_DIR`: tests skip, script exits 2.
- A DDY without a Site:Location or with a malformed object: severe error, exit 1.

## Full suite
`uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest -q`
Expected: all pass, 3 skipped without `ENERGYPLUS_DIR`; with it, 0 skipped.
