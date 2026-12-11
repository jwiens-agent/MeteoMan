# T34 test handoff (card t_836fb57d, branch feat/t34-container)

**Docker was NOT available in the developer sandbox** (`docker: command not found`, no
`/var/run/docker.sock`). The Dockerfile has never been built by the developer. Every Docker test
below is for the tester. If the tester's sandbox has no Docker either: kanban_block, kind
`capability`, say exactly what is missing; do not pass on a static review alone.

## Setup
```bash
git checkout feat/t34-container
mkdir -p ~/scratch/t_836fb57d/data && chmod 777 ~/scratch/t_836fb57d/data   # writable by uid 10001
docker build -t meteoman-t34 .
export CDSAPI_KEY=dummy-not-a-real-key-12345      # dummy only, never a real key
```

## Cases
| # | Test | Expected | Criterion |
|---|---|---|---|
| 1 | `docker build -t meteoman-t34 .` | exit 0 (needs network for npm and PyPI) | build succeeds |
| 2 | `docker run -d --name t34 -e METEOMAN_FAKE_SOURCES=1 -v ~/scratch/t_836fb57d/data:/data -p 127.0.0.1:8000:8000 meteoman-t34`, then GET `http://127.0.0.1:8000/api/health` | HTTP 200 JSON; `docker logs t34` shows the "serving on 0.0.0.0" warning | serves `/api/health` |
| 3 | GET `http://127.0.0.1:8000/` | 200 HTML with the Vite script tag and `id="root"` | serves the UI |
| 4 | POST one fake AMY job to `/api/jobs` (body per `/docs`; fake-catalog station; period ending 120+ days ago; history mode), poll `/api/jobs/<id>` until it succeeds | job succeeds; `~/scratch/t_836fb57d/data/jobs/<id>/` holds the output files; `/api/jobs/<id>/bundle.zip` downloads | output lands in volume |
| 5 | `docker exec t34 id` | `uid=10001(meteoman)`, not root | non-root |
| 6 | `docker run --rm --entrypoint sh meteoman-t34 -c 'ls -a /app; find / -name .env -o -name external 2>/dev/null'` | `/app` lists `.venv README.md frontend pyproject.toml src uv.lock`; `find` prints nothing | no `.env`, no `external/` |
| 7 | `docker run -d --name t34k -e CDSAPI_KEY -p 127.0.0.1:8001:8000 meteoman-t34`; then count the dummy value in `docker history --no-trunc meteoman-t34` and in `docker image inspect meteoman-t34` (use `grep -c`, never print it) | both 0; the key exists only in the running container's env | key not baked |
| 8 | `docker exec t34 ls /app/frontend/dist`; `docker image inspect meteoman-t34 --format '{{.Config.User}} {{.Config.Volumes}}'` | `index.html`, `assets`; user `meteoman`; volume `/data` | image layout |
| 9 | `docker inspect --format '{{.State.Health.Status}}' t34` after about 30 s | `healthy` | healthcheck |
| 10 | GET `/api/health` with header `Host: other.example` | 200 (container binds 0.0.0.0, so any Host is accepted; the README says so). Not a bug. | README accuracy |

Cleanup: `docker rm -f t34 t34k; docker rmi meteoman-t34; rm -rf ~/scratch/t_836fb57d`.

## Edge and failure paths
- Run without `-v`: starts anyway (`/data` exists in the image, owned by uid 10001); data is lost when the container is removed.
- Root-owned bind mount on Linux: start-up fails clearly; with `--user "$(id -u):$(id -g)"` it works.
- `.dockerignore`: create an empty `.env` and an `external/` folder in the checkout, rebuild, and re-run case 6: still nothing found. Delete them afterwards.
- README Run section: says to publish with `-p 127.0.0.1:8000:8000` and explains why; documents `-e CDSAPI_KEY`, `/data`, the env vars and `METEOMAN_UPLOAD_RETENTION_HOURS`.

## Repo checks (no Docker needed)
```bash
uv run ruff check . && uv run python scripts/check_licenses.py && uv run pytest -n auto --dist loadfile -q
```
Expected: ruff clean, licence check OK, all tests pass (count as on main; no code changed). The
developer's run is recorded in the review summary. `git diff --stat main...HEAD` lists only
`Dockerfile`, `.dockerignore`, `README.md` (appended Run section) and `docs/tasks/t_836fb57d/*`.

CI does not build the image (by design). Report sandbox results and exact-head CI separately.

## Round 1 (architect CHANGES, PR #41 comment 7636045348)
Read the files; no Docker in the sandbox.
1. `Dockerfile` ENV has `UV_NO_CACHE=1` (so no `/app/.cache`).
2. Dependency layer: `COPY pyproject.toml uv.lock README.md`, `uv sync --locked --no-dev --no-install-project`, then `COPY src`, `uv sync --locked --no-dev`.
3. `UV_COMPILE_BYTECODE=1`.
4. `.dockerignore` uses `**/` for `__pycache__`, `*.py[cod]`, `*.egg-info`, `.pytest_cache`, `.ruff_cache`, `pytest-of-*`, and has `**/.cdsapirc`.
5. README Run section has the ODbL / public registry line; OWNER_GUIDE "Known limits" no longer says the image was never built without context.
6. README says 127.0.0.1 does not stop DNS rebinding / cross-site requests from your own browser, and that `-e CDSAPI_KEY` is visible via `docker inspect` and the socket; OWNER_GUIDE check 5 says the history must show no key value.
7. Docker evidence: if no "Owner Docker evidence:" comment from Maxwell exists, block with kind needs_input, reason "owner Docker check needed on head <sha>". Otherwise record the output verbatim in TEST_REPORT (Round 1, owner host run, head sha). PASS only if: `/app/.cache` absent, uid 10001, no `.env`/`external`, health and `/` both 200, key grep prints 0. The commands are in OWNER_GUIDE "Owner Docker check (Round 1)".
Also confirm exact-head `ci` green and `headRefOid` equals HEAD; fill in the Exact-head CI section.
Repo checks: `uv run ruff check . && uv run python scripts/check_licenses.py && uv run pytest -n auto --dist loadfile -q`.
