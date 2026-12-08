# T1 owner guide: CI and project skeleton

## Setup and test commands
```
git checkout feat/t1-ci-skeleton
uv sync --locked
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest
```
All four should succeed and pytest should report all tests passing. Install uv from https://docs.astral.sh/uv/ if you do not have it (it fetches Python 3.12 itself).

## What changed and why
This adds the empty Python project (`src/meteoman`, version 0.1.0), every dependency the plan lists (so later tasks never fight over the lock file), and the CI that guards every later pull request. CI runs one job, `ci`: lint, a licence check that fails on GPL-style or unknown licences, then the tests. It starts only on pull requests that change more than Markdown or `docs/`, or when started by hand.

## Manual checks
1. `uv run pytest` gives all tests passing, offline.
2. `uv run pytest -m live` prints "no tests collected" and exits 0 (live tests come later).
3. `uv run python scripts/check_licenses.py` prints a table of every installed package with its licence and ends with `OK`.
4. Open the PR on GitHub: the `ci` check is green.
5. `uv run pytest tests/unit/test_check_licenses.py -v`: the GPL cases pass because the checker rejects those packages.
6. Edit only a `.md` file on a branch and open a PR: no CI run starts.

## Files worth reading, in order
1. `.github/workflows/ci.yml`: the whole CI, about 30 lines.
2. `pyproject.toml`: dependencies, pytest markers (`live`, `external`, `eplus`), ruff rules.
3. `scripts/check_licenses.py`: the licence checker and allow-list.
4. `licenses-overrides.toml`: the four exceptions, each with a reason.
5. `tests/unit/test_check_licenses.py`: proves GPL packages fail the check.
6. `tests/unit/test_smoke.py`, `tests/conftest.py`, `README.md` (Development section).

## Decisions for the architect
Four packages do not match the plain allow-list and have overrides: `cffi` (MIT-0), `numpy` (also contains Zlib-licensed code), `timezonefinder` (licence given as the full MIT text), `timezonefinder-data` (ODbL boundary data, which the plan already expects). All allow commercial use.

## Known limits
- `pytest -m live` exits 0 when nothing matches, through a small hook in `tests/conftest.py` (plain pytest exits 5).
- `pyproject.toml` excludes `*.md` from ruff so the Python snippets in the docs are not reformatted.
- Only the Python licence check exists; the npm one comes with the front-end task.
- No EnergyPlus step yet (T8). The CI run itself can only be seen on GitHub after the push.
