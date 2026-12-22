# syntax=docker/dockerfile:1.7
# LogSense API. Build from the repository root:
#   docker build -f backend/Dockerfile -t logsense-api .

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
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"
ENTRYPOINT ["logsense-entrypoint"]
CMD ["serve"]
