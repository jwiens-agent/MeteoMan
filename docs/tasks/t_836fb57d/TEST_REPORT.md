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
