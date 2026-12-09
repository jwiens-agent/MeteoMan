# T8: EnergyPlus check (owner guide)

Kanban card: t_9ab083ec

## What changed and why
Acceptance criterion AC4 says the EPW and DDY files MeteoMan writes must be accepted by EnergyPlus.
This task adds the check. A one-zone model (`tests/eplus/minimal.idf`) is run twice: a sizing run
with the generated DDY and an annual run (Jan 1 to Dec 31) with the generated EPW. The check fails
on any severe or fatal error in `eplusout.err`. It runs in CI on every pull request that changes more than docs (`paths-ignore` excludes `**/*.md` and `docs/**`) and locally with
`scripts/eplus_check.py`. No `src/` code changed: EnergyPlus 26.2 accepted the synthetic EPW/DDY pair that the T5 and T7
writers produce in the tests, including the T7 re-encoded enthalpy day (negative h written as HumidityRatio).

## Run it
```
export ENERGYPLUS_DIR=<folder with the energyplus executable>   # see README "EnergyPlus check"
uv run pytest -m eplus -rA
uv run python scripts/eplus_check.py my.epw my.ddy
```
Without `ENERGYPLUS_DIR`, `uv run pytest` skips the eplus tests with a message naming the variable.

## Manual checks
1. `uv run pytest -rs tests/eplus` without the variable: 8 skipped, message `ENERGYPLUS_DIR is not set`.
2. With `ENERGYPLUS_DIR` set: `uv run pytest -m eplus` passes (8 tests, about 1 s).
3. Run `scripts/eplus_check.py` on a good EPW and DDY: two `OK` lines, exit 0.
4. Edit a DDY so a wind speed is 999 and run again: a `SEVERE:` line, `FAILED`, exit 1.
5. On the PR, open the `ci` run: the step "EnergyPlus check" shows the eplus tests PASSED; on the
   next run the step "Download EnergyPlus" is skipped and "Cache EnergyPlus" reports a hit.

## Files to read, in order
1. `tests/eplus/minimal.idf`: the model (no Site:Location or design days; the DDY supplies them).
2. `scripts/eplus_check.py`: runs EnergyPlus, parses `eplusout.err`, sets the exit status.
3. `tests/eplus/test_energyplus.py`: synthetic year and design days, tests, broken-DDY case.
4. `.github/workflows/ci.yml`: cache, download and `pytest -m eplus` steps.
5. `README.md`: the local check, including the arm64 tarball.

## Limits
- The DDY is appended to the model text, which is how DDYs are normally imported; the EPW run
  also carries the DDY's `Site:Location`, which EnergyPlus ignores in favour of the EPW header.
- Warnings are listed but never fail the check.
- Only the Linux x86_64 build runs in CI; the arm64 Linux build was run in the sandbox only.
- The model is deliberately tiny: it proves input acceptance, not energy-model quality.
