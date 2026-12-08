# MeteoMan

## Development

Requires [uv](https://docs.astral.sh/uv/); it installs the pinned Python (3.12) itself.

```
uv sync --locked                                       # create .venv from uv.lock
uv run pytest                                          # unit tests, offline (live and external are deselected)
uv run pytest -m live                                  # live-service tests (none yet; never run in CI)
uv run ruff check . && uv run ruff format --check .    # lint
uv run python scripts/check_licenses.py                # licence allow-list check
```

CI (`.github/workflows/ci.yml`, one job `ci`) runs the same steps on every pull request
that changes more than Markdown or `docs/`.

Dependency licences are checked against an allow-list (MIT, BSD, Apache-2.0, ISC and
similar). A package outside it needs an entry with a one-line reason in
`licenses-overrides.toml`, approved by the architect.

Environment variables (see docs/PLAN.md section 4):

| Variable | Default | Meaning |
|---|---|---|
| `METEOMAN_DATA_DIR` | `./external` if present | Root for `cache/` and `jobs/`; must already exist |
| `METEOMAN_CACHE_DIR`, `METEOMAN_JOBS_DIR` | under the data dir | Raw-data cache, job outputs |
| `METEOMAN_RETENTION_DAYS`, `METEOMAN_MAX_WORKERS` | 7, 1 | Job retention, worker processes |
| `METEOMAN_FAKE_SOURCES` | unset | `1` uses fixture-backed fake sources (demo, no network) |
| `METEOMAN_EXTERNAL_DIR` | drive path | Large test data for `external` tests |
| `CDSAPI_URL`, `CDSAPI_KEY` | default / unset | ERA5 credentials; never commit them |
| `ENERGYPLUS_DIR` | unset | EnergyPlus install for `eplus` tests |

Most of these are read by code that later tasks add.
