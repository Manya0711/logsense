# LogSense – Test Report (Phase 6)

Date: 2026-12-22. Environment: Windows 11, Python 3.11, PostgreSQL 16.2 (local), Node 22 / Vite 8.

## 1. Automated suites

| Suite | Command | SQLite | PostgreSQL 16 |
|---|---|---|---|
| Backend (API, services, LLM, integration, edge cases, migrations) | `pytest` in `backend/` | 109 passed | 109 passed |
| ML (parsing, features, model, evaluation) | `pytest` in `ml/` | 55 passed | n/a |
| Frontend (utils, API client, components) | `npm test` in `frontend/` | 19 passed | n/a |
| Frontend lint / build | `npm run lint`, `npm run build` | clean / OK | n/a |

Run the backend suite on PostgreSQL by pointing it at an empty database:

```
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/logsense_test pytest
```

The migration test then runs `upgrade head` and `downgrade base` against that database as well.

### What the backend tests cover

| File | Focus |
|---|---|
| `test_logs_api.py` | Upload validation, processing, filters, pagination, cascade delete |
| `test_analytics_api.py` | Dashboard, anomalies, triage, explanations, error patterns, CSV/PDF reports, CSV formula injection |
| `test_model_integration.py` | Trains a real Isolation Forest, uploads a labelled file, checks precision/recall through the API |
| `test_llm.py` | Redaction, prompt contents, output validation (ungrounded numbers, destructive steps, probability claims), Anthropic SDK error/stop-reason mapping, rule-based fallback |
| `test_integration.py` | Same events in plain text, JSON lines and CSV give identical entries; syslog and access-log formats; **every page's counts agree** (dashboard, explorer, anomalies, error analytics, file list, CSV exports, file scope); full lifecycle upload → investigate → triage → export → delete |
| `test_edge_cases.py` | BOM, CRLF, Unicode/emoji, Latin-1 bytes, 50k-char lines, blank lines, timezone offsets, missing timestamps, duplicates; SQL-injection strings and LIKE wildcards in every search; stored markup; path-traversal filenames; binary disguised as `.log`; invalid parameters → 422 envelope; unhandled errors → 500 without internals; CORS allow-list |
| `test_system_and_migrations.py` | Health, settings (API key never returned), model info, OpenAPI coverage, migrations up/down |

## 2. Migrations on PostgreSQL

`alembic upgrade head` → `alembic check` (no drift) → `downgrade` → `upgrade` all clean.
Columns use native types (`jsonb`, `timestamptz`); the partial index `ix_log_entries_anomaly_score … WHERE is_anomaly` is created.

Migration `0002` adds GIN trigram indexes for substring search when the `pg_trgm` extension is available.
The PostgreSQL build used locally ships without `pg_trgm`, so 0002 was a no-op there. CI verifies the index is created on the official `postgres:16` image.

## 3. Load and performance

Script: `python scripts/load_test.py <work-dir>` against one uvicorn worker on PostgreSQL with model `if-v1`.

**Ingestion** (parse → clean → features → score → store):

| File | Lines | Time | Throughput | Anomalies |
|---|---|---|---|---|
| mid.log (2.7 MB) | 29,685 | 16.2 s | ~1,840 lines/s | 1,876 |
| big.log (8.6 MB) | 96,436 | 50.0 s | ~1,930 lines/s | 8,304 |

Uploads return `202` in about 0.1 s; processing runs in the background and the UI polls status.

**Endpoint latency** with 126k entries in the database (15 requests each, 5 for exports):

| Endpoint | p50 | p95 |
|---|---|---|
| Dashboard summary | 485 ms | 533 ms |
| Log explorer, page 1 / page 400 | 169 / 267 ms | 190 / 295 ms |
| Log explorer, text search | 738 ms | 775 ms |
| Log explorer, level + service + time filter | 25 ms | 31 ms |
| Anomalies (sorted / filtered) | 47–57 ms | 50–63 ms |
| Anomaly detail with 30-min context | 11 ms | 15 ms |
| Error patterns / categories | 4–6 ms | 5–9 ms |
| Export anomalies CSV | 910 ms | 952 ms |
| Export summary PDF | 1.13 s | 1.16 s |

**Concurrency:** 20 clients × 10 requests (dashboard and explorer): 200/200 succeeded, 19 req/s, p50 771 ms, p95 2.65 s.

Observations:
- The dashboard is five aggregate queries (~330 ms SQL). That is fine at this scale; at millions of rows it would need pre-aggregated rollups.
- Text search is an unindexed `ILIKE '%…%'` scan without `pg_trgm` (227 ms in the database, run once for the count and once for the page). Migration 0002 addresses this where the extension exists.
- The concurrency limit is CPU in a single Python worker, not the database pool (10 + 20 overflow). Production should run several uvicorn workers (Phase 7).

## 4. Detection quality at scale (labelled synthetic data)

| File | Precision | Recall | F1 | FPR |
|---|---|---|---|---|
| Phase 3 held-out test set (reference) | 0.562 | 0.958 | 0.708 | 1.9% |
| mid.log, ~30k events over the training time span | 0.703 | 0.914 | 0.795 | 1.97% |
| big.log, ~96k events over the same span (7× denser traffic) | 0.509 | 0.909 | 0.653 | 4.44% |

**Known limitation:** several features are event rates (events per service per minute, errors per 5-minute window). When a file's normal traffic is much denser than the training data, normal bursts look unusual and false positives rise. The per-file model (`if-v1-file`) is only used for out-of-domain files. Mitigations would be rate features normalised per file, or retraining on representative traffic. Scores remain uncalibrated rankings, not probabilities.

## 5. Browser smoke test (PostgreSQL-backed)

Every page loaded against the PostgreSQL backend:
- Overview: 29,685 logs and 1,876 anomalies, matching the API.
- Log Explorer search.
- Anomaly filters: TIMEOUT gives 184.
- Anomaly detail: rule-based explanation generated and stored as JSONB; Acknowledge persisted.
- Error Analytics: 16 patterns.
- Reports and Settings.

The LLM fallback notice was verified in Phase 5.

## 6. Deployment checks (Phase 7)

Docker is not installed on the development machine, so the images have not been built locally. Every step they run was executed natively instead:

| Step | Result |
|---|---|
| `pip install ./ml -r backend/requirements.txt` in a clean venv (non-editable, as in the image) | OK |
| Build-time training `train.py --no-report` | 19 s; threshold and every test/holdout metric identical to the committed `metrics_if-v1.json` |
| Entrypoint `serve` on an empty PostgreSQL database | Migrations 0001 → 0002, recovery, model loaded in each worker |
| `scripts/smoke_test.sh` through the dev proxy | Steps 1–5 passed: UI, health, model, upload → 10,000 entries, dashboard total, explanation, PDF. Step 6 (nginx headers) cannot pass without nginx. |
| Interrupted upload, then restart | Stuck file marked failed with a clear message; completed file untouched |

**Verified in CI** (GitHub Actions, Ubuntu): every item the local run could not check now passes.

- Both images build.
- The Compose stack starts healthy with 2 API workers.
- Migration 0002 creates `ix_log_entries_message_trgm` on `postgres:16`.
- `scripts/smoke_test.sh` passes through nginx, including the security headers.
- Data survives a backend restart.

The first CI runs found three problems that the Windows environment hid, all fixed:
- `frontend/.gitignore` ignored the `src/components/logs/` folder, so it was never committed.
- Upload names were not stripped of Windows-style paths when running on Linux.
- The smoke test piped `curl` into readers that stop early (SIGPIPE).

## 7. Open items

- Rate-feature density sensitivity (section 4) is documented in the model card; no code change.
- No live LLM call has been made (no API key available). The Anthropic path is covered by SDK-level stubs.
