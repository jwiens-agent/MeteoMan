# T34 TEST_REPORT

## Docker evidence (owner, host)
Docker is not available in the tester sandbox (no `docker`, no socket, no podman). By owner decision (Discord, 2026-12-10, recorded on the card), the owner ran the Docker check on the Mac host (OrbStack) on commit f2fb910, **before the merge of origin/main**: build; run with fake sources; `/api/health`; `/` returned 200; non-root uid; no `.env` or `external` in the image. Owner's report: "test appears to have passed". The tester did not run these and has no independent output. The CDSAPI_KEY-in-history check and the fake AMY job output in the volume were not itemised in the owner's report.

## Sandbox checks (tester, merged head)
- `git merge origin/main`: README.md conflicted only because both branches appended at the end of the file (the "Run" section and the new "Demo mode" section). Resolved by keeping both, Run first. No other conflicts.
- Dockerfile read against current code: `npm ci` then `npm run build` (script = typecheck + vite build) in `frontend/`, output copied to `/app/frontend/dist`; `src/meteoman/api/app.py` looks for `<repo>/frontend/dist` (parents[3] of app.py = /app); `serve --host 0.0.0.0 --port 8000` matches `__main__.py`. `frontend/package-lock.json` exists. Still consistent. PASS.
- `uv run ruff check .` and `scripts/check_licenses.py`: pass (48 packages).
- Full suite: `pytest -n 0 -q`: 2802 passed, 11 skipped, 7 deselected. With `-n auto` the sandbox gave spurious failures because its 512 MB /tmp tmpfs was full (No space left on device, xdist INTERNALERROR); a sandbox problem, not the code.

## Exact-head CI
See the card completion for the `ci` job conclusion on the final head.

## Round 1

Items 1-6 checked by reading Dockerfile, .dockerignore, README Run section and OWNER_GUIDE against the architect's CHANGES comment: PASS.

### Owner host run (item 7)
Run by the owner on the Mac host (OrbStack, arm64), head bd44de9, 2026-12-12. Verbatim except build-progress lines trimmed to first and last:

```
bd44de9 (HEAD -> wt/t_836fb57d, origin/feat/t34-container) T34 round 1: no uv cache, bytecode, split dep layer, dockerignore, security wording, owner Docker check
[+] Building 21.9s (21/21) FINISHED                                    docker:orbstack
 => [runtime 6/9] RUN uv sync --locked --no-dev --no-install-project   6.5s
 => [runtime 8/9] RUN uv sync --locked --no-dev                        1.0s
 => => naming to docker.io/library/meteoman:latest
IMAGE             ID             DISK USAGE   CONTENT SIZE   EXTRA
meteoman:latest   0e30234f124a        848MB          215MB
.
..
.venv
README.md
frontend
pyproject.toml
src
uv.lock
uid=10001
find done
f5a50bd6a2778a9e26b858f5b4d40e2e28dcc592f9f214a40b29b53dae33ed1f
health 200
root 200
0
meteoman-check
Untagged: meteoman:latest
Deleted: sha256:0e30234f124a1bc96e52c9d1a8e25db507e690bc4c4508f0faae8e50d9833583
```

| Condition | Result |
|---|---|
| /app/.cache absent | PASS |
| uid 10001 | PASS |
| no .env / external | PASS |
| /api/health 200 and / 200 | PASS |
| CDSAPI_KEY= history grep count 0 | PASS |

### Exact-head CI
Code head bd44de9: `ci` run 48887031037 success. This report is a docs-only commit on top; its own `ci` result is checked before the verdict.
