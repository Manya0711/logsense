from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
import numpy as np
import pytest

from logsense_ml.evaluate import best_f1_threshold, chronological_split, load_labelled, train_and_evaluate
from logsense_ml.features import NUMERIC_FEATURES, ReferenceFrequencies, add_context_features, records_to_frame
from logsense_ml.model import IsolationForestScorer, LogAnomalyModel, ModelParams, within_file_percentiles
from logsense_ml.parsing import parse_lines
from logsense_ml.preprocessing import clean_records
from logsense_ml.synthetic import generate, write_dataset

FAST = ModelParams(n_estimators=60)


@pytest.fixture(scope="module")
def dataset(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    out = tmp_path_factory.mktemp("data")
    log, labels = out / "s.log", out / "s.csv"
    write_dataset(generate(seed=11, normal_events=5000), log, labels)
    return log, labels


@pytest.fixture(scope="module")
def trained(dataset: tuple[Path, Path]) -> tuple[LogAnomalyModel, dict]:
    return train_and_evaluate(*dataset, FAST, version="test-v1")


def _records(text: str):  # type: ignore[no-untyped-def]
    return clean_records(parse_lines(text).records).records


# ------------------------------------------------------------------ dataset
def test_generator_is_deterministic_and_labelled() -> None:
    a, b = generate(seed=3, normal_events=2000), generate(seed=3, normal_events=2000)
    assert [e.to_line() for e in a] == [e.to_line() for e in b]
    assert [e.to_line() for e in a] != [e.to_line() for e in generate(seed=4, normal_events=2000)]
    anomalies = [e for e in a if e.is_anomaly]
    assert anomalies and all(e.anomaly_type for e in anomalies)
    assert all(not e.anomaly_type for e in a if not e.is_anomaly)
    # benign errors exist, so severity alone cannot separate the classes
    assert any(e.level == "ERROR" and not e.is_anomaly for e in a)


def test_full_size_dataset_meets_requirements() -> None:
    events = generate()
    assert len(events) >= 10_000
    rate = sum(e.is_anomaly for e in events) / len(events)
    assert 0.02 < rate < 0.08


def test_labels_align_with_parsed_records(dataset: tuple[Path, Path]) -> None:
    data = load_labelled(*dataset)
    assert len(data.records) == len(data.labels) == len(dataset[0].read_text().splitlines())
    train, val, test = chronological_split(data)
    assert len(train.records) + len(val.records) + len(test.records) == len(data.records)
    assert train.records[-1].timestamp <= val.records[0].timestamp <= test.records[0].timestamp


# ----------------------------------------------------------------- features
def test_context_windows_count_bursts() -> None:
    t0 = datetime(2024, 1, 1, tzinfo=timezone.utc)
    lines = [f"{(t0 + timedelta(seconds=i)):%Y-%m-%d %H:%M:%S} WARN [auth] Login failed for user=admin" for i in range(10)]
    lines.append(f"{(t0 + timedelta(hours=1)):%Y-%m-%d %H:%M:%S} WARN [auth] Login failed for user=admin")
    frame = add_context_features(records_to_frame(_records("\n".join(lines))))
    assert frame["tpl_count_60s"].tolist() == [10.0] * 10 + [1.0]
    assert frame["svc_count_60s"].iloc[0] == 10.0


def test_reference_frequencies_handle_unseen_templates() -> None:
    train = records_to_frame(_records("2024-01-01 10:00:00 INFO [a] hello 1\n2024-01-01 10:00:05 INFO [a] hello 2\n"))
    ref = ReferenceFrequencies().fit(add_context_features(train))
    test = add_context_features(records_to_frame(_records("2024-01-01 10:00:00 INFO [a] brand new thing\n")))
    out = ref.transform(test)
    assert out["template_ref_count"].iloc[0] == 0
    assert np.isfinite(out["template_rarity"]).all()
    assert out["template_rarity"].iloc[0] == pytest.approx(np.log(3))


# -------------------------------------------------------------------- model
def test_model_beats_chance_and_reports_all_metrics(trained: tuple[LogAnomalyModel, dict]) -> None:
    _, metrics = trained
    test = metrics["test"]["baseline_model"]
    for key in ("precision", "recall", "f1", "false_positive_rate", "roc_auc", "pr_auc", "confusion_matrix"):
        assert key in test
    assert test["roc_auc"] > 0.9
    cm = test["confusion_matrix"]
    assert sum(cm.values()) == metrics["dataset"]["test"]["events"]
    assert "not probabilities" in metrics["score_note"]


def test_scores_are_bounded_and_higher_means_unusual(trained: tuple[LogAnomalyModel, dict], dataset) -> None:  # type: ignore[no-untyped-def]
    model, _ = trained
    data = load_labelled(*dataset)
    scores = model.score_frame(model.features(data.records))
    assert ((scores > 0) & (scores <= 1)).all()
    assert scores[data.labels == 1].mean() > scores[data.labels == 0].mean()


def test_best_f1_threshold() -> None:
    labels = np.array([0, 0, 0, 1, 1])
    scores = np.array([0.1, 0.2, 0.3, 0.8, 0.9])
    assert best_f1_threshold(labels, scores) == pytest.approx(0.8)


def test_save_load_roundtrip(trained: tuple[LogAnomalyModel, dict], dataset, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    model, _ = trained
    path = tmp_path / "m.joblib"
    model.save(path)
    loaded = LogAnomalyModel.load(path)
    records = load_labelled(*dataset).records[:500]
    np.testing.assert_allclose(model.score_frame(model.features(records)),
                               loaded.score_frame(loaded.features(records)))
    assert loaded.threshold == model.threshold and loaded.version == "test-v1"


def test_load_rejects_foreign_artifact(tmp_path: Path) -> None:
    path = tmp_path / "bad.joblib"
    joblib.dump({"something": "else"}, path)
    with pytest.raises(ValueError):
        LogAnomalyModel.load(path)


def test_reasons_explain_latency_spike(trained: tuple[LogAnomalyModel, dict]) -> None:
    model, _ = trained
    normal = [f"2024-05-08 1{h}:00:{s:02d} INFO [api-gateway] GET /api/v1/orders/{s} status=200 took 80ms"
              for h in range(3) for s in range(0, 60, 7)]
    spike = "2024-05-08 13:30:00 INFO [api-gateway] GET /api/v1/orders/77 status=200 took 11000ms"
    records = _records("\n".join(normal + [spike]))
    frame = model.features(records)
    reasons = model.reasons(frame.iloc[-1])
    assert reasons and reasons[0].feature == "latency_excess"
    assert "11000 ms" in reasons[0].description
    assert "of events in the training data are this extreme" in reasons[0].description
    ordinary = model.reasons(frame.iloc[0])
    assert all(r.feature != "latency_excess" for r in ordinary)
    assert set(NUMERIC_FEATURES) <= set(frame.columns)


# ------------------------------------------------------------------- scorer
def test_scorer_auto_mode_uses_coverage(trained: tuple[LogAnomalyModel, dict], dataset) -> None:  # type: ignore[no-untyped-def]
    model, _ = trained
    scorer = IsolationForestScorer(model, mode="auto", per_file_min_entries=50)
    in_domain = load_labelled(*dataset).records[:800]
    result = scorer.score(in_domain)
    assert result.model_version == "test-v1"
    assert len(result.scores) == len(in_domain)
    assert all(0 < p <= 100 for p in result.percentiles)
    assert set(result.reasons) == {i for i, f in enumerate(result.is_anomaly) if f}

    foreign = _records("\n".join(
        f"2024-01-01 10:{i // 60:02d}:{i % 60:02d} INFO [plc-{i % 3}] sensor {i % 7} voltage nominal" for i in range(200)))
    assert scorer.coverage(foreign) == 0.0
    file_result = scorer.score(foreign)
    assert file_result.model_version == "test-v1-file"
    assert sum(file_result.is_anomaly) <= 0.05 * len(foreign) + 1  # per-file flag cap

    small_foreign = foreign[:20]  # below per_file_min_entries: falls back to the trained model
    assert scorer.score(small_foreign).model_version == "test-v1"


def test_scorer_modes(trained: tuple[LogAnomalyModel, dict], dataset) -> None:  # type: ignore[no-untyped-def]
    model, _ = trained
    records = load_labelled(*dataset).records[:300]
    assert IsolationForestScorer(model, mode="baseline").score(records).model_version == "test-v1"
    assert IsolationForestScorer(model, mode="per_file").score(records).model_version == "test-v1-file"
    assert IsolationForestScorer(model).score([]).scores == []
    with pytest.raises(ValueError):
        IsolationForestScorer(model, mode="magic")


def test_within_file_percentiles() -> None:
    assert within_file_percentiles(np.array([0.1, 0.5, 0.3, 0.5])).tolist() == [25.0, 100.0, 50.0, 100.0]
