# syntax=docker/dockerfile:1.7
# LogSense images. Build from the repository root.
#   --target runtime  the API alone (Compose puts nginx and the web UI in front of it)
#   (default)         one image with the API serving the web UI too: for hosts that run
#                     a single service, such as Render (see render.yaml)
#   docker build -f backend/Dockerfile --target runtime -t logsense-api .
#   docker build -f backend/Dockerfile -t logsense .

ARG PYTHON_VERSION=3.11

# ---------------------------------------------------------------- dependencies
FROM python:${PYTHON_VERSION}-slim AS deps
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
WORKDIR /build
COPY ml/pyproject.toml ml/pyproject.toml
COPY ml/logsense_ml ml/logsense_ml
COPY backend/requirements.txt backend/requirements.txt
RUN pip install ./ml -r backend/requirements.txt

# ---------------------------------------------------------------- model training
# The model artifact is not committed: it is trained here from the committed,
# seeded synthetic dataset, so every build produces the same model (if-v1).
FROM deps AS train
COPY ml/scripts ml/scripts
COPY datasets/synthetic_logs.log datasets/synthetic_logs_labels.csv datasets/
RUN python ml/scripts/train.py --version if-v1 --models-dir /build/models --no-report

# ---------------------------------------------------------------- runtime
FROM python:${PYTHON_VERSION}-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH \
    ENVIRONMENT=production \
    MODEL_DIR=/app/models \
    UPLOAD_DIR=/app/data/uploads \
    WEB_CONCURRENCY=2

RUN groupadd --system --gid 10001 logsense \
 && useradd --system --uid 10001 --gid logsense --home-dir /app --shell /usr/sbin/nologin logsense

COPY --from=deps /opt/venv /opt/venv
WORKDIR /app/backend
COPY --chown=logsense:logsense backend/alembic.ini ./
COPY --chown=logsense:logsense backend/alembic ./alembic
COPY --chown=logsense:logsense backend/app ./app
COPY --from=train --chown=logsense:logsense /build/models /app/models
COPY --chmod=0755 docker/backend-entrypoint.sh /usr/local/bin/logsense-entrypoint
RUN mkdir -p /app/data/uploads && chown -R logsense:logsense /app/data

USER logsense
EXPOSE 8000
VOLUME ["/app/data"]
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import os,urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT', '8000'), timeout=4).status == 200 else 1)"
ENTRYPOINT ["logsense-entrypoint"]
CMD ["serve"]

# ---------------------------------------------------------------- web UI build
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# Same origin: the API serves the UI, so the browser calls /api directly.
ENV VITE_API_URL=/api
RUN npm run build

# ---------------------------------------------------------------- single service (default)
# The API image plus the built UI and a sample log for demo seeding. Last stage on
# purpose: hosts that cannot pick a build target (Render) build this one.
FROM runtime AS single
COPY --from=web --chown=logsense:logsense /web/dist /app/web
COPY --chown=logsense:logsense datasets/samples/sample_app.log /app/demo/sample_app.log
ENV STATIC_DIR=/app/web
