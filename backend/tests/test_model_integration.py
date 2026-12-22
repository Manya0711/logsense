"""End-to-end: real Isolation Forest scorer through upload -> anomalies -> explanation."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from logsense_ml.evaluate import train_and_evaluate
from logsense_ml.model import IsolationForestScorer, ModelParams
from logsense_ml.synthetic import generate, write_dataset
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.main import create_app, load_scorer


@pytest.fixture(scope="module")
def artifact(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    out = tmp_path_factory.mktemp("model")
    log, labels = out / "train.log", out / "labels.csv"
    write_dataset(generate(seed=5, normal_events=4000), log, labels)
    model, metrics = train_and_evaluate(log, labels, ModelParams(n_estimators=60), version="it-v1")
    model.save(out / "it-v1.joblib")
    (out / "metrics_it-v1.json").write_text(json.dumps(metrics))
    upload = out / "upload.log"
    write_dataset(generate(seed=6, normal_events=4000), upload, out / "upload.csv")
    return out, upload


def test_load_scorer_falls_back_without_artifact(settings: Settings) -> None:
    assert type(load_scorer(settings)).__name__ == "NullScorer"


def test_real_model_end_to_end(
    settings: Settings, session_factory: sessionmaker[Session], artifact: tuple[Path, Path]
) -> None:
    model_dir, upload = artifact
    configured = settings.model_copy(update={"model_dir": model_dir, "model_version": "it-v1",
                                             "max_upload_mb": 10})
    scorer = load_scorer(configured)
    assert isinstance(scorer, IsolationForestScorer)

    with TestClient(create_app(configured, session_factory)) as client:
        info = client.get("/api/model/info").json()
        assert info["trained"] is True and info["model_version"] == "it-v1"
        assert "roc_auc" in info["metrics"]["test"]["baseline_model"]

        created = client.post("/api/logs/upload", files={"file": ("u.log", upload.read_bytes(), "text/plain")}).json()
        f = client.get(f"/api/logs/files/{created['id']}").json()
        assert f["status"] == "completed", f
        assert f["model_version"] == "it-v1"           # in-domain file -> trained model
        assert f["parsed_count"] == len(upload.read_text().splitlines())

        # Compare the API's per-entry flags with the ground-truth labels.
        labels_path = upload.with_suffix(".csv")
        truth = {int(r["line_number"]): r["is_anomaly"] == "1" for r in csv.DictReader(labels_path.open())}
        flagged: dict[int, bool] = {}
        page = 1
        while True:
            body = client.get("/api/logs/entries", params={"page": page, "page_size": 200}).json()
            flagged |= {e["line_number"]: e["is_anomaly"] for e in body["items"]}
            if page >= body["pages"]:
                break
            page += 1
        tp = sum(flagged[n] and truth[n] for n in truth)
        precision = tp / max(1, sum(flagged.values()))
        recall = tp / max(1, sum(truth.values()))
        assert precision > 0.6 and recall > 0.6, (precision, recall)

        top = client.get("/api/anomalies", params={"page_size": 1}).json()["items"][0]
        detail = client.get(f"/api/anomalies/{top['id']}").json()
        assert detail["anomaly_score"] >= detail["threshold"]
        assert detail["detection_reasons"], "flagged anomalies carry detection reasons"
        explanation = client.post(f"/api/anomalies/{top['id']}/explain").json()["explanation"]
        assert any(r["description"] in " ".join(explanation["observed_facts"])
                   for r in detail["detection_reasons"])

        kpis = client.get("/api/dashboard/summary").json()["kpis"]
        assert kpis["anomalies"] == f["anomaly_count"]
