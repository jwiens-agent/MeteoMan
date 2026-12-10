# T34 owner guide: container and run documentation

## What changed and why
MeteoMan can now be packaged as one Docker image: a build stage makes the web front end, and a
small Python image runs the server as a non-root user. The README has a new **Run** section
(local, container, environment variables, data attribution). No application code changed.
Your ERA5 key is never put in the image; you pass it when you start the container.

## Run it on the Mac (Apple silicon, arm64)
Docker Desktop (or OrbStack) must be running. From the repo folder:

```bash
docker build -t meteoman .
mkdir -p ~/meteoman-data

# Demo, no network and no key:
docker run --rm -p 127.0.0.1:8000:8000 -v ~/meteoman-data:/data -e METEOMAN_FAKE_SOURCES=1 meteoman

# Real data (CDSAPI_KEY must already be set in your shell; the value is not typed here):
docker run --rm -p 127.0.0.1:8000:8000 -v ~/meteoman-data:/data -e CDSAPI_KEY meteoman
```
Open <http://127.0.0.1:8000>. Stop with Ctrl-C. The first build takes a few minutes. The image is
built natively for arm64 on your Mac.

## Manual checks
1. Open `http://127.0.0.1:8000/api/health`. Expect a small JSON "ok" answer.
2. Open `http://127.0.0.1:8000/`. Expect the MeteoMan page with the map.
3. In demo mode, pick a station, ask for one AMY file for a period ending more than 120 days ago,
   and run it. Expect it to finish; the files appear under `~/meteoman-data/jobs/`.
4. `docker run --rm --entrypoint sh meteoman -c 'id -u; ls -a /app; find / -name .env -o -name external 2>/dev/null'`
   Expect `10001` (not root), no `.env` and no `external` in the list.
5. `docker history --no-trunc meteoman` shows no key. (Only the start command shows `-e CDSAPI_KEY` without a value.)

## Why `127.0.0.1:` in `-p`
Inside the container the server must listen on all addresses. It then switches off its Host and
Origin checks (it warns in the log). `-p 127.0.0.1:8000:8000` makes Docker publish the port to your
own Mac only. Without that prefix anyone on your network could use the tool, and there is no login.

## Files worth reading, in order
1. `Dockerfile`: the two stages, the lockfile installs, the non-root user, `/data`, the start command.
2. `.dockerignore`: what is kept out of the image (`.env`, `external`, `.venv`, `node_modules`, `.worktrees`, `frontend/dist`).
3. `README.md`: the new **Run** section at the end.

## Known limits
- **Docker was not available where this was written, so the image has not been built or run.** The
  tester checks that. If the build fails, expect a small fix in the `Dockerfile` only.
- The server needs the front end at `/app/frontend/dist`, so the source folder layout in the image
  matters; it is kept as in the repo.
- A bind mount owned by another user on Linux needs `--user "$(id -u):$(id -g)"`.
- No image is published and CI does not build it (to save CI minutes).
- uv is installed with `pip install uv==0.13.7` (pinned) instead of copying it from a registry image.
