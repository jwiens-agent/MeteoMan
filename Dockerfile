# MeteoMan web tool: React front end + FastAPI server in one image.
#   docker build -t meteoman .
#   docker run --rm -p 127.0.0.1:8000:8000 -v meteoman-data:/data -e CDSAPI_KEY meteoman
# No credentials are baked in: pass CDSAPI_KEY at run time with `-e CDSAPI_KEY`.

# ---- stage 1: build the front end -------------------------------------------------------
FROM node:24-bookworm-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# `npm run build` = typecheck + vite build -> /build/frontend/dist
RUN npm run build

# ---- stage 2: Python runtime --------------------------------------------------------------
FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_NO_CACHE=1 \
    PATH="/app/.venv/bin:$PATH" \
    METEOMAN_DATA_DIR=/data

RUN pip install uv==0.13.7

# Non-root user; /data is writable by it (a named volume copies this ownership on first use).
RUN groupadd --system --gid 10001 meteoman \
    && useradd --system --uid 10001 --gid meteoman --home-dir /app --shell /usr/sbin/nologin meteoman \
    && mkdir -p /app /data \
    && chown meteoman:meteoman /app /data

WORKDIR /app
USER meteoman

# Dependencies first (cached until the lockfile changes), exactly as locked, no dev group.
COPY --chown=meteoman:meteoman pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
# Then the project itself (only these layers are rebuilt when src changes).
COPY --chown=meteoman:meteoman src ./src
RUN uv sync --locked --no-dev

# The server looks for the front end at <repo>/frontend/dist, i.e. /app/frontend/dist.
COPY --from=frontend --chown=meteoman:meteoman /build/frontend/dist ./frontend/dist

VOLUME /data
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"]

# Bind all interfaces inside the container (serve then warns and accepts any Host header).
# Publish the port on the host's loopback only: -p 127.0.0.1:8000:8000.
CMD ["python", "-m", "meteoman", "serve", "--host", "0.0.0.0", "--port", "8000"]
