# syntax=docker/dockerfile:1

# Single image: one container serves the API and the built frontend, on a
# single port. That is what lets an installation fit in one command and
# require neither a reverse proxy nor a database to administer.

# ---------------------------------------------------------------------------
# 1. Frontend build
# ---------------------------------------------------------------------------
FROM --platform=$BUILDPLATFORM node:26-alpine AS frontend

WORKDIR /build
COPY frontend/package.json frontend/package-lock.json* ./
# `npm ci` requires a lockfile; on a first clone it does not exist yet.
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------------------
# 2. Runtime
# ---------------------------------------------------------------------------
FROM python:3.14-slim AS runtime

# Injected by `.github/workflows/release.yml` (`--build-arg VERSION=<tag>`) when
# a git tag is pushed: the version shown in the app is thus always that of the
# tag that produced the image, never maintained by hand in the code.
ARG VERSION=v0.0.0-dev

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    STITCHHAVEN_DATA_DIR=/config \
    STITCHHAVEN_FRONTEND_DIST=/app/frontend-dist \
    STITCHHAVEN_APP_VERSION=$VERSION

WORKDIR /app

# Dependencies are read from pyproject.toml: a single source of truth for
# development and for the image. This layer is only rebuilt when
# pyproject.toml changes.
COPY backend/pyproject.toml /tmp/pyproject.toml
RUN python -c "\
import subprocess, sys, tomllib;\
data = tomllib.load(open('/tmp/pyproject.toml', 'rb'));\
subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--no-cache-dir', *data['project']['dependencies']])\
" && rm /tmp/pyproject.toml

COPY backend/ /app/
COPY --from=frontend /build/dist /app/frontend-dist
# StitchHaven (ADR 0025): the face finder for Create mode — OpenCV Zoo's YuNet (MIT),
# fetched at build time and checked against its known hash; never stored in git.
# The app works without it (no face rules).
ADD --checksum=sha256:8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4 \
    https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx \
    /app/models/face_detection_yunet_2023mar.onnx
# StitchHaven (ADR 0027): the subject finder for Create — U²-Net (Apache 2.0), 176 MB,
# from the rembg project's copy of the authors' weights, checked against its known hash.
ADD --checksum=sha256:8d10d2f3bb75ae3b6d527c77944fc5e7dcd94b29809d47a739a7a728a912b491 \
    https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx \
    /app/models/u2net.onnx

# The application runs unprivileged. The container still starts as root: the
# entrypoint first makes the data directory writable (whoever owns it on the
# host), then drops to an unprivileged uid — see docker-entrypoint.sh.
# The code stays root's and only readable: the uid chosen at startup is not
# necessarily `stitchhaven`, and the application never writes to it anyway.
RUN groupadd --system --gid 10001 stitchhaven \
    && useradd --system --uid 10001 --gid stitchhaven --home /app stitchhaven \
    && chmod -R a+rX /app \
    && mkdir -p /config \
    && chown stitchhaven:stitchhaven /config
COPY --chmod=755 docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

# StitchHaven: Haven conventions, /config volume and port 7373 (SPEC.md §4, §9).
VOLUME ["/config"]
EXPOSE 7373

# `curl` is not installed in the slim image: the probe uses Python.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request, sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:7373/api/health', timeout=4).status == 200 else 1)"

ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7373", "--no-access-log", "--no-proxy-headers"]
