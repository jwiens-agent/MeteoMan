# T1 test handoff: CI and project skeleton

Branch `feat/t1-ci-skeleton`, PR "T1: CI and project skeleton". Work in your own sandbox only.

## Setup (exactly as typed)
```
git fetch origin && git checkout feat/t1-ci-skeleton
uv sync --locked
```
Expected: exits 0, `.venv` created with Python 3.12, `git status` clean (lock unchanged).

## Full suite
```
uv run ruff check . && uv run ruff format --check . && uv run python scripts/check_licenses.py && uv run pytest
```
Expected: every step exits 0; ruff says "All checks passed!"; pytest reports all tests pass.

## Test cases
| # | What | Input | Expected | AC |
|---|---|---|---|---|
| 1 | Workflow triggers | read `.github/workflows/ci.yml` | `on:` has only `pull_request` (with `paths-ignore: ['**/*.md', 'docs/**']`) and `workflow_dispatch`; no `push`, no `schedule` | AC1, AC2 |
| 2 | Concurrency | same file | group `ci-${{ github.event.pull_request.number \|\| github.ref }}`, `cancel-in-progress: true` | AC3 |
| 3 | Single job | same file | exactly one job `ci`, `runs-on: ubuntu-latest`, `timeout-minutes: 10`, no matrix; steps in order: checkout, setup-python 3.12, setup-uv (`enable-cache: true`, `cache-dependency-glob: uv.lock`), `uv sync --locked`, lint, licence check, pytest | AC4 |
| 4 | PR CI green | `gh pr checks <pr>` | job `ci` concluded `success` on the PR head sha | AC5 |
| 5 | GPL probe (unit) | `uv run pytest tests/unit/test_check_licenses.py -v` | all pass, including `test_gpl_expression_fails` and `test_main_exits_nonzero_with_gpl_package` | AC5 |
| 6 | GPL probe (by hand) | script below | prints `exit= 1` and `evil` appears on stderr | AC5 |
| 7 | Offline tests | `uv run pytest` | all tests pass (works with network off) | AC6 |
| 8 | Live marker | `uv run pytest -m live; echo exit=$?` | "no tests collected (N deselected)", `exit=0`. Same for `-m external` and `-m eplus` | AC6 |
| 9 | Markers registered | `uv run pytest --markers` | `live`, `external`, `eplus` listed; `uv run pytest --strict-markers` runs clean | AC6 |
| 10 | Licence table | `uv run python scripts/check_licenses.py` | table of every installed package with licence and status, ends `OK: <n> packages checked, 4 via overrides.`; exit 0 | AC7 |
| 11 | Dependencies limited to section 5 | read `pyproject.toml` | runtime: fastapi, starlette, pydantic, uvicorn, python-multipart, httpx, numpy, pandas, pvlib, cdsapi, timezonefinder; dev group: pytest, ruff, psychrolib; nothing else | AC7 |
| 12 | Version and Python pin | `cat .python-version`; `uv run python -c "import meteoman; print(meteoman.__version__)"` | `3.12`; `0.1.0` | skeleton |
| 13 | Ignore rules | `git check-ignore -v external .venv/x node_modules/x frontend/dist/x a.epw b.ddy` | all ignored; `git check-ignore tests/fixtures/x/a.epw` prints nothing | section 4 |
| 14 | Lock is current | `uv lock --check` | exit 0 | D2 |

GPL probe by hand (case 6), save as `/tmp/probe.py` and run `uv run python /tmp/probe.py`:
```
import sys
sys.path.insert(0, "scripts")
import check_licenses as cl
cl.installed_packages = lambda: [cl.Package("evil", "1", expression="GPL-3.0-only")]
cl.load_overrides = lambda: {}
print("exit=", cl.main())
```

## Edge cases and failure paths
- Free-text licence with no classifier fails (`test_long_license_text_without_classifier_is_unknown`).
- An override entry with no `reason` still fails.
- `Apache-2.0 OR GPL-3.0-only` passes; `MIT AND GPL-3.0-only` fails.
- A PR that edits only a `.md` file or `docs/` must not start the `ci` workflow.
- `ruff format --check .` must not touch Markdown (`pyproject.toml` excludes `*.md`).

## Override entries (flagged for the architect)
`cffi` (MIT-0), `numpy` (expression includes Zlib), `timezonefinder` (licence field is the MIT text), `timezonefinder-data` (ODbL data). Each has a one-line reason in `licenses-overrides.toml`.
