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
5. Check the image history for the key: `docker history --no-trunc meteoman | grep -c CDSAPI_KEY=`
   must print `0`. The image history must show no key value, ever. (The start command does not
   contain `CDSAPI_KEY` at all; the key only arrives at run time with `-e CDSAPI_KEY`.) Note that
   the key is still visible through `docker inspect <container>` and to anyone who can reach the
   Docker socket.

## Why `127.0.0.1:` in `-p`
Inside the container the server must listen on all addresses. It then switches off its Host and
Origin checks (it warns in the log). `-p 127.0.0.1:8000:8000` makes Docker publish the port to your
own Mac only. Without that prefix anyone on your network could use the tool, and there is no login.
The prefix does not stop DNS rebinding or cross-site requests from pages open in your own browser:
the Host and Origin checks are off in the container.

## Owner Docker check (Round 1)
Run this on your Mac (OrbStack, arm64) from the repo folder, on the branch head, and send the
whole output back. It needs no real key; it never prints one.

```bash
docker build -t meteoman .
docker image ls meteoman                      # image size
docker run --rm --entrypoint sh meteoman -c 'ls -a /app; echo "uid=$(id -u)"; find / \( -name .env -o -name external \) -not -path "/proc/*" 2>/dev/null; echo "find done"'
docker run -d --name meteoman-check -p 127.0.0.1:8000:8000 -e METEOMAN_FAKE_SOURCES=1 meteoman
sleep 8
curl -s -o /dev/null -w "health %{http_code}\n" http://127.0.0.1:8000/api/health
curl -s -o /dev/null -w "root %{http_code}\n" http://127.0.0.1:8000/
docker history --no-trunc meteoman | grep -c CDSAPI_KEY=     # must print 0
docker rm -f meteoman-check                   # cleanup
docker rmi meteoman                           # optional: remove the image
```
Expect: no `.cache` in `ls -a /app`; `uid=10001`; nothing printed between the `ls` list and
`find done` (no `.env`, no `external`); `health 200`; `root 200`; `0`.

## Files worth reading, in order
1. `Dockerfile`: the two stages, the lockfile installs, the non-root user, `/data`, the start command.
2. `.dockerignore`: what is kept out of the image (`.env`, `external`, `.venv`, `node_modules`, `.worktrees`, `frontend/dist`).
3. `README.md`: the new **Run** section at the end.

## Known limits
- **The image has not been built or run in the sandbox (no Docker there).** Round 1 changes
  (no uv cache, compiled bytecode, split dependency layer) are verified only by reading. The
  "Owner Docker check" above gives the real evidence; until it is recorded, treat size and
  start-up as unmeasured.
- The image contains the timezonefinder ODbL database: do not push it to a public registry
  without a licence review.
- The server needs the front end at `/app/frontend/dist`, so the source folder layout in the image
  matters; it is kept as in the repo.
- A bind mount owned by another user on Linux needs `--user "$(id -u):$(id -g)"`.
- No image is published and CI does not build it (to save CI minutes).
- uv is installed with `pip install uv==0.13.7` (pinned) instead of copying it from a registry image.
