# syntax=docker/dockerfile:1

# ---- Builder stage -----------------------------------------------------------
# Resolve and install the Python dependencies into an isolated prefix so the
# build toolchain and pip caches never reach the runtime image. Most wheels here
# are prebuilt (psycopg2-binary, lxml, pdfplumber, cryptography, tiktoken), but
# build-essential keeps this stage self-contained for any sdist-only transitive
# dependency. None of it is copied forward.
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
# --prefix=/install lays the packages out under /install/{bin,lib} so they drop
# straight onto /usr/local in the runtime stage.
RUN pip install --upgrade pip \
    && pip install --prefix=/install -r requirements.txt

# ---- Framer helper stage ------------------------------------------------------
# The Framer publish (gtm/integrations/framer.py) talks to Framer through one small Node helper, because the only Framer API is the npm package framer-api, which needs
# Node 22 or newer (the apt Node in the runtime stage is 20). Installed here, with the committed lockfile and no install scripts, and only this stage's node binary and
# node_modules are copied forward. The helper makes DRAFT items only (it has no publish or deploy call) and is never run without a saved key in Settings.
# Pinned by digest: the index digest of node:22-bookworm-slim as read from Docker Hub (docker buildx imagetools inspect) on 2026-11-17. Bump it on purpose, never by tag.
FROM node:22-bookworm-slim@sha256:e9f565d32859f0cbfb52125eafe8be39390f24dac302dc3cdf566e8ba3ab21ee AS framer-helper
WORKDIR /helper
COPY tools/framer/package.json tools/framer/package-lock.json tools/framer/.npmrc ./
RUN npm ci --omit=dev --ignore-scripts && npm cache clean --force

# ---- Runtime stage -----------------------------------------------------------
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# ffmpeg is required to strip the audio track out of MP4 uploads before
# transcription (see app/services/text_extraction.py:_extract_video and
# app/tasks/transcribe_call.py). The same image runs backend, worker, and beat,
# so it must live in the final stage.
# Node, Chromium and mermaid-cli draw the charts in the deal cycle's before/after documents (spec 33.16).
ENV PUPPETEER_SKIP_DOWNLOAD=1 \
    PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg chromium nodejs npm fonts-liberation \
    && npm install -g @mermaid-js/mermaid-cli@11.4.2 \
    && npm cache clean --force \
    && rm -rf /var/lib/apt/lists/*

# Pull the dependencies installed in the builder onto the runtime interpreter.
# /install was populated with --prefix=/install, so its tree maps 1:1 onto
# /usr/local (site-packages + console scripts like alembic and uvicorn).
COPY --from=builder /install /usr/local

# The runtime base carries its own pip; the builder upgrade is not copied.
RUN python -m pip install --no-cache-dir --upgrade pip==26.2.1

# Create a non-root user up front. uvicorn binds 8000 (>1024, no privilege
# needed) and Alembic only talks to the DB, so neither the migrate initContainer
# nor the server require root. Fixed uid/gid 10001 matches the Helm
# securityContext runAsUser/fsGroup so the K8s emptyDir for /tmp is writable.
RUN groupadd --system --gid 10001 appuser \
    && useradd --system --uid 10001 --gid appuser --home-dir /app --no-create-home appuser

COPY . .

# The Framer helper: Node 22 (the binary only, not on PATH: mermaid-cli keeps the apt Node 20) at an absolute path the CRM calls by name.
COPY --from=framer-helper /usr/local/bin/node /opt/node22/bin/node
ENV FRAMER_NODE=/opt/node22/bin/node

# Stamp the built commit into the image so "what is actually running" is a
# question the cluster can answer. Production once ran an image tagged
# v0.260904-3b904af whose code was really ea2f3fb — confirmed only by grepping
# inside a live pod and cross-checking the alembic version. A tag that does not
# identify its code makes rollback a guess. Passed at build time:
#   docker build --build-arg GIT_SHA=$(git rev-parse --short HEAD) ...
# Unset builds report "unknown", which is honest rather than wrong.
ARG GIT_SHA=unknown
ARG BUILD_TIME=unknown
ENV BEACON_GIT_SHA=$GIT_SHA \
    BEACON_BUILD_TIME=$BUILD_TIME

# Hand the whole app dir to the runtime user after the source is in place.
RUN chown -R appuser:appuser /app

# The helper's locked packages, AFTER the chown so they stay root-owned and read-only to the app user (the app can run them, not change them).
COPY --from=framer-helper --chown=root:root /helper/node_modules /app/tools/framer/node_modules
# Belt and braces, after every copy and every chown of /app: the helper's folder is root-owned and its packages are read-only (the app user can run them, not change them).
RUN chown -R root:root /app/tools/framer && chmod -R a-w /app/tools/framer/node_modules

USER appuser

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
