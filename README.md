# LogSense

**AI-powered system log anomaly detection and monitoring.** Upload application logs, and LogSense parses them, scores every event with an Isolation Forest, groups recurring errors, and explains flagged events. Facts are kept apart from hypotheses throughout.

**Live demo: [logsense-h6gc.onrender.com](https://logsense-h6gc.onrender.com/)**. It runs on Render's free plan, so the first visit after a quiet spell takes about a minute to wake. It is a limited demo: 5 MB uploads and rule-based explanations only.

- **Ingest** plain-text, JSON-lines, CSV, syslog and web access logs, up to 50 MB per file. Encodings, multi-line stack traces, duplicates and missing timestamps are handled.
- **Detect** unusual events with an Isolation Forest over message templates and traffic features. The threshold is tuned on labelled validation data.
- **Investigate** each anomaly: its score and percentile, why it was flagged, and surrounding events from the same service.
- **Explain** with Claude (optional) or a built-in rule engine. Observed facts always come from the database, AI output is checked against the evidence, and suggested steps are never executed.
- **Analyse** recurring error patterns by category, and **export** CSV/PDF reports.

> Anomaly scores are uncalibrated rankings, **not probabilities**. A high score is a reason to look, not proof of an incident.

## Quick start (Docker)

Requires Docker with Compose v2.

```
cp .env.example .env          # set POSTGRES_PASSWORD (letters and digits only)
docker compose up --build
```

Open **http://localhost:8080**. Try `datasets/samples/sample_app.log` or `datasets/synthetic_logs.log`.

The first build trains the model inside the image, which takes a few minutes. Data lives in the `pgdata` and `uploads` volumes. `docker compose down -v` deletes it.

To check a running stack end to end:

```
bash scripts/smoke_test.sh
```

## Public demo on Render

The live demo at https://logsense-h6gc.onrender.com/ runs this setup. `render.yaml` deploys LogSense to [Render](https://render.com)'s free plan as one web
service plus a PostgreSQL database. In the Render dashboard choose **New > Blueprint**,
connect this repository and apply it.

- The default target of `backend/Dockerfile` is a single image: the API also serves the
  built web UI (`STATIC_DIR`), with the same security headers as the nginx setup.
- It runs as a limited demo: 5 MB uploads, AI explanations off, and
  `datasets/samples/sample_app.log` loaded once into an empty database (`DEMO_SEED_FILE`),
  in the background after start-up.
- There is no login: anyone with the link can upload files and change anomaly status.
- Free-plan limits: the service sleeps after 15 idle minutes (about a minute to wake),
  has 0.1 CPU and 512 MB of memory, and the free database is deleted 30 days after it is
  created unless upgraded. See [Render's free plan](https://render.com/docs/free).

The CI job "Single-service image (Render)" builds this image and checks it with the same
settings.

## Architecture

```
Browser ──► nginx (frontend container, :8080)
              ├── /            React SPA (static build)
              └── /api/*  ──►  FastAPI (backend container, uvicorn × WEB_CONCURRENCY)
                                 ├── parsing → cleaning → features → Isolation Forest   (logsense_ml)
                                 ├── SQLAlchemy ──► PostgreSQL 16 (db container)
                                 └── optional: redacted evidence ──► Claude API
```

| Part | Stack | Path |
|---|---|---|
| Frontend | React 19, Vite, Tailwind 4, Recharts, Lucide | `frontend/` |
| API | FastAPI, Pydantic, SQLAlchemy 2, Alembic | `backend/` |
| ML | scikit-learn, pandas, numpy (installable package `logsense-ml`) | `ml/` |
| Data | Labelled synthetic dataset + sample log | `datasets/` |
| Docs | Model card, evaluation, test report | `docs/` |

On startup the backend container runs `alembic upgrade head`, marks any uploads left half-processed by a previous container as failed, then starts the workers. Uploads return immediately and are processed in the background; the UI polls their status.

## Local development

Prerequisites: Python 3.11, Node 22, PostgreSQL 16. SQLite works for quick experiments and tests.

**Backend and ML**

```
python -m venv .venv
.venv/Scripts/activate            # Windows;  macOS/Linux: source .venv/bin/activate
pip install -e ./ml -r backend/requirements-dev.txt
python ml/scripts/train.py        # writes models/if-v1.joblib (not committed)
cp .env.example .env              # set DATABASE_URL
cd backend
alembic upgrade head
uvicorn app.asgi:app --reload --port 8000
```

API docs: http://localhost:8000/docs.

**Frontend**

```
cd frontend
npm install
npm run dev                       # http://localhost:5173, proxies /api to :8000
```

## Configuration

All settings are environment variables; see `.env.example`.

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | — (required) | SQLAlchemy URL, e.g. `postgresql+psycopg://user:pass@host:5432/logsense`. Compose builds it from `POSTGRES_PASSWORD`. |
| `MAX_UPLOAD_MB` | `50` | Upload size limit |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated origins. Not needed behind the bundled nginx. |
| `WEB_CONCURRENCY` | `2` | API worker processes (container) |
| `MODEL_DIR`, `UPLOAD_DIR` | `models/`, `data/uploads/` | Artifact and upload locations |
| `LLM_PROVIDER` | `none` | `none` (rule-based only) or `anthropic` |
| `LLM_API_KEY` | — | Claude API key; `ANTHROPIC_API_KEY` also works. Never returned by the API. |
| `LLM_MODEL` | `claude-opus-5-5` | Model used for explanations |
| `LLM_EFFORT` | `medium` | `low` … `max` |
| `LLM_TIMEOUT_SECONDS` | `60` | Per-request timeout |
| `LLM_REFUSAL_FALLBACK` | `true` | Let the API retry on another model if the request is declined |

### AI explanations and privacy

With `LLM_PROVIDER=anthropic` and a key set, clicking **Generate explanation** sends one anomaly's evidence to the Claude API: the event, nearby same-service events, and the detector's figures. Before it is sent, emails, IPs, user names and IDs, passwords, tokens, keys, card numbers and URL credentials are masked.

The model writes only the interpretation; observed facts come from the database. Its answer is rejected if it:
- cites numbers that are not in the evidence,
- suggests destructive commands, or
- calls the score a probability.

On any failure (network, refusal, invalid output) the rule-based explanation is shown with a notice explaining why. Without a key, nothing leaves your server.

## API

| Area | Endpoints |
|---|---|
| Logs | `POST /api/logs/upload`, `GET /api/logs/files`, `GET/DELETE /api/logs/files/{id}`, `GET /api/logs/entries`, `GET /api/logs/entries/{id}`, `GET /api/logs/services` |
| Dashboard | `GET /api/dashboard/summary` |
| Anomalies | `GET /api/anomalies`, `GET/PATCH /api/anomalies/{id}`, `POST /api/anomalies/{id}/explain` |
| Errors | `GET /api/errors/patterns`, `GET /api/errors/categories` |
| Reports | `GET /api/reports/export?type=anomalies\|errors\|summary&format=csv\|pdf` |
| System | `GET /api/health`, `GET /api/settings`, `GET /api/model/info` |

Errors share one envelope, `{"error": {"code", "message", "details"}}`. Lists are paginated as `{items, total, page, page_size, pages}`.

## Testing

```
cd ml && pytest                    # 55 tests
cd backend && pytest               # 109 tests (SQLite by default)
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/logsense_test pytest   # same suite on PostgreSQL
cd frontend && npm run lint && npm test && npm run build
python scripts/load_test.py <work-dir>   # against a running backend
```

CI (`.github/workflows/ci.yml`) runs these checks on every push and pull request:
- the ML, backend and frontend suites, with the backend on PostgreSQL 16;
- migration up/down and drift checks;
- a Docker Compose smoke test.

Results and performance numbers are in [docs/testing.md](docs/testing.md).

## Model

See the [model card](docs/model_card.md) and the [evaluation report](docs/model_evaluation.md). Headline results on the held-out test split: precision 0.56, recall 0.96, F1 0.71, FPR 1.9%. The baseline of flagging every ERROR line gets F1 0.54. All of this is measured on synthetic data, so validate on your own labelled incidents before relying on it.

## Project structure

```
backend/   app/ (api, core, db, llm, models, repositories, schemas, services), alembic/, tests/
ml/        logsense_ml/ (parsing, preprocessing, templates, features, model, scoring, evaluate, synthetic), scripts/, tests/
frontend/  src/ (pages, components, hooks, context, api, utils), test/
datasets/  synthetic_logs.log + labels, samples/
docker/    backend entrypoint
docs/      model_card.md, model_evaluation.md, testing.md
scripts/   smoke_test.sh, load_test.py
```
