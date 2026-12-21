# Backend image: FastAPI + SQLAlchemy app served by uvicorn on port 5000.
#
#   docker build -t radshift-backend .
#
# Multi-stage: `deps` installs the Python dependencies with uv; `runtime`
# starts from a clean base and copies in only the virtualenv and the files the
# app reads at runtime. Build tooling, the lockfile, tests and local caches
# never reach the final image.

# uv comes from Astral's image (a named stage so Dependabot can bump it).
FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

# Pinned by digest (Python 3.12.16, pushed 2026-11-08): a bare tag means
# whatever copy the build host has cached, which is how an unpatched base
# (Python 3.12.15, a brotli CVE on CISA's exploited list) kept being built.
# Dependabot bumps the digest; both stages must match.
# ── deps: resolve and install the third-party dependencies into /opt/venv ──
FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b AS deps

# UV_PROJECT_ENVIRONMENT: build the venv at the path the runtime stage uses
# (venvs hold absolute paths, so it must not move).
# UV_LINK_MODE=copy: the cache is a build mount, so copy files out of it
# instead of hard-linking to something that won't exist in the image.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy

WORKDIR /build

# Only the dependency files: this layer is cached until one of them changes,
# so editing app code doesn't trigger a reinstall.
# --locked: exactly uv.lock (fails if it is stale); --no-dev: no test or lint
# tools; --no-install-project / --no-install-workspace: third-party only.
COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project --no-install-workspace


# ── runtime: what actually runs ─────────────────────────────────────────────
# Freedoom's game data and its engine's source (app/widgets/freedoom_catalog.py),
# fetched and checksum-checked; the build fails on any mismatch.
FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b AS freedoom
WORKDIR /build
COPY app/widgets/freedoom_catalog.py ./app/widgets/freedoom_catalog.py
COPY app/widgets/freedoom/game.html ./app/widgets/freedoom/game.html
COPY scripts/fetch_freedoom.py ./scripts/fetch_freedoom.py
RUN touch app/__init__.py app/widgets/__init__.py && python scripts/fetch_freedoom.py /freedoom-data

FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b AS runtime

# PYTHONDONTWRITEBYTECODE: no .pyc files (the app user can't write them anyway).
# PYTHONUNBUFFERED: logs reach `docker logs` immediately.
# PLAYWRIGHT_BROWSERS_PATH: shared location so the non-root user can use the browsers.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

# ffprobe (from ffmpeg) extracts duration/dimensions from uploaded video.
# Installed with apt, not copied from a build stage: copying ffprobe plus the
# 210 libraries it links would save ~240 MB, but files outside the package
# database are invisible to image vulnerability scanners.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*


COPY --from=deps /opt/venv /opt/venv


# Run as an unprivileged user. UID 1000 matches the usual first desktop user,
# so a bind-mounted ~/.aws (see compose.yaml) is readable.
RUN useradd --create-home --uid 1000 app

# An explicit list, not `COPY . .`: a new file in the repo can't end up in the
# image by accident (a 48 MB .mypy_cache did). Left root-owned, so the app
# user can read its code but not change it; runtime writes go to /tmp.
COPY alembic.ini ./
COPY alembic ./alembic
COPY scripts ./scripts
COPY app ./app
COPY --from=freedoom /freedoom-data ./app/widgets/freedoom/data
COPY --chmod=755 docker-entrypoint.sh ./

USER app

# The commit this image was built from (publish.yml passes it), reported to
# Sentry as the release so an error names the deploy that introduced it.
# Last, so a new commit only changes this layer.
ARG GIT_SHA=""
ENV SENTRY_RELEASE=$GIT_SHA

EXPOSE 5000

ENTRYPOINT ["./docker-entrypoint.sh"]
# One worker on purpose: each worker would start its own generator scheduler.
# Keep idle connections open longer than the load balancer does (idle_timeout in
# infra/alb.tf), so it never reuses one the server has just closed: the 5 s
# default dropped requests in the load test (tests/deploy/test_keep_alive.py).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "5000", "--no-server-header", "--timeout-keep-alive", "125"]
