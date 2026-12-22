"""Training/evaluation protocol on the labelled synthetic dataset.

Protocol (no label leakage into the reported test metrics):
1. Parse + clean the raw .log exactly as the backend does; join labels by line number.
2. Split chronologically 60 / 20 / 20 (train / validation / test).
3. Fit the model on TRAIN without labels (unsupervised).
4. Choose the score threshold that maximises F1 on VALIDATION.
5. Report metrics on TEST only. Two modes are reported:
   - baseline: the trained model scores the unseen test period;
   - per-file: a fresh model is fitted on the test period itself (how the backend
     scores large uploads), using the validation threshold.
6. Compare with a naive rule (flag every ERROR/CRITICAL line).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    precision_recall_curve,
    precision_score,
    recall_score,
    f1_score,
    roc_auc_score,
)

from .model import IsolationForestScorer, LogAnomalyModel, ModelParams
from .parsing import parse_lines
from .preprocessing import CleanRecord, clean_records


@dataclass(slots=True)
class LabelledData:
    records: list[CleanRecord]
    labels: np.ndarray       # 1 = anomaly
    types: np.ndarray        # anomaly type ("" for normal)


def load_labelled(log_path: Path, labels_path: Path) -> LabelledData:
    parsed = parse_lines(log_path.read_text(encoding="utf-8"))
    cleaned = clean_records(parsed.records)
    by_line: dict[int, tuple[int, str]] = {}
    with labels_path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            by_line[int(row["line_number"])] = (int(row["is_anomaly"]), row["anomaly_type"])
    missing = [r.line_number for r in cleaned.records if r.line_number not in by_line]
    if missing:
        raise ValueError(f"{len(missing)} parsed records have no label (first: line {missing[0]}).")
    labels = np.array([by_line[r.line_number][0] for r in cleaned.records], dtype=int)
    types = np.array([by_line[r.line_number][1] for r in cleaned.records], dtype=object)
    return LabelledData(cleaned.records, labels, types)


def chronological_split(data: LabelledData, train: float = 0.6, val: float = 0.2) -> tuple[LabelledData, ...]:
    order = np.argsort([r.timestamp.timestamp() if r.timestamp else 0.0 for r in data.records], kind="stable")
    n = len(order)
    cuts = [0, int(n * train), int(n * (train + val)), n]
    parts = []
    for lo, hi in zip(cuts[:-1], cuts[1:]):
        idx = order[lo:hi]
        parts.append(LabelledData([data.records[i] for i in idx], data.labels[idx], data.types[idx]))
    return tuple(parts)


def best_f1_threshold(labels: np.ndarray, scores: np.ndarray) -> float:
    precision, recall, thresholds = precision_recall_curve(labels, scores)
    f1 = np.where(precision + recall > 0, 2 * precision * recall / (precision + recall + 1e-12), 0)
    best = int(np.argmax(f1[:-1]))  # last PR point has no threshold
    return float(thresholds[best])


def classification_metrics(labels: np.ndarray, predicted: np.ndarray, scores: np.ndarray | None = None) -> dict[str, Any]:
    tn, fp, fn, tp = confusion_matrix(labels, predicted, labels=[0, 1]).ravel()
    out: dict[str, Any] = {
        "precision": round(float(precision_score(labels, predicted, zero_division=0)), 4),
        "recall": round(float(recall_score(labels, predicted, zero_division=0)), 4),
        "f1": round(float(f1_score(labels, predicted, zero_division=0)), 4),
        "false_positive_rate": round(float(fp / (fp + tn)) if (fp + tn) else 0.0, 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "flagged": int(predicted.sum()),
    }
    if scores is not None and 0 < labels.sum() < len(labels):
        out["roc_auc"] = round(float(roc_auc_score(labels, scores)), 4)
        out["pr_auc"] = round(float(average_precision_score(labels, scores)), 4)
    return out


def recall_by_type(types: np.ndarray, labels: np.ndarray, predicted: np.ndarray) -> dict[str, dict[str, Any]]:
    out = {}
    for kind in sorted({t for t, y in zip(types, labels) if y == 1}):
        mask = (types == kind) & (labels == 1)
        out[kind] = {"events": int(mask.sum()), "detected": int(predicted[mask].sum()),
                     "recall": round(float(predicted[mask].mean()), 4)}
    return out


def split_summary(part: LabelledData) -> dict[str, Any]:
    return {
        "events": len(part.records),
        "anomalies": int(part.labels.sum()),
        "anomaly_rate": round(float(part.labels.mean()), 4),
        "start": part.records[0].timestamp.isoformat() if part.records[0].timestamp else None,
        "end": part.records[-1].timestamp.isoformat() if part.records[-1].timestamp else None,
    }


def train_and_evaluate(log_path: Path, labels_path: Path, params: ModelParams,
                       version: str = "if-v1") -> tuple[LogAnomalyModel, dict[str, Any]]:
    data = load_labelled(log_path, labels_path)
    train, val, test = chronological_split(data)

    model = LogAnomalyModel(params=params, version=version).fit(train.records)
    val_scores = model.score_frame(model.features(val.records))
    model.threshold = best_f1_threshold(val.labels, val_scores)

    test_scores = model.score_frame(model.features(test.records))
    test_pred = (test_scores >= model.threshold).astype(int)

    # Exactly what the backend does for an unfamiliar large file (including the flag cap).
    file_result = IsolationForestScorer(model, mode="per_file").score(test.records)
    file_scores = np.array(file_result.scores)
    file_pred = np.array(file_result.is_anomaly, dtype=int)

    rule_pred = np.array([r.level in ("ERROR", "CRITICAL") for r in test.records], dtype=int)

    metrics: dict[str, Any] = {
        "model_version": version,
        "trained_at": model.trained_at,
        "params": {k: getattr(params, k) for k in params.__dataclass_fields__},
        "threshold": round(model.threshold, 6),
        "threshold_selection": "max F1 on the validation split",
        "score_note": "Scores are uncalibrated Isolation Forest scores (higher = more unusual), not probabilities.",
        "dataset": {"total": split_summary(data), "train": split_summary(train),
                    "validation": split_summary(val), "test": split_summary(test)},
        "validation": classification_metrics(val.labels, (val_scores >= model.threshold).astype(int), val_scores),
        "test": {
            "baseline_model": classification_metrics(test.labels, test_pred, test_scores)
            | {"recall_by_type": recall_by_type(test.types, test.labels, test_pred)},
            "per_file_model": classification_metrics(test.labels, file_pred, file_scores)
            | {"recall_by_type": recall_by_type(test.types, test.labels, file_pred)},
            "rule_error_level": classification_metrics(test.labels, rule_pred)
            | {"recall_by_type": recall_by_type(test.types, test.labels, rule_pred)},
        },
    }
    model.metadata = {"metrics_summary": metrics["test"]["baseline_model"] | {"recall_by_type": None}}
    return model, metrics


def metrics_markdown(metrics: dict[str, Any]) -> str:
    """Human-readable evaluation report."""
    t = metrics["test"]
    lines = [
        f"# LogSense anomaly model evaluation — `{metrics['model_version']}`",
        "",
        f"Trained {metrics['trained_at']}. Threshold **{metrics['threshold']}** "
        f"({metrics['threshold_selection']}).",
        "",
        f"> {metrics['score_note']}",
        "",
        "## Data (chronological split)",
        "",
        "| Split | Events | Anomalies | Rate | From | To |",
        "|---|---:|---:|---:|---|---|",
    ]
    for name in ("train", "validation", "test"):
        d = metrics["dataset"][name]
        lines.append(f"| {name} | {d['events']} | {d['anomalies']} | {d['anomaly_rate']:.2%} | {d['start'][:16]} | {d['end'][:16]} |")
    lines += [
        "",
        "## Test-set results",
        "",
        "| Method | Precision | Recall | F1 | FPR | ROC-AUC | PR-AUC | TP | FP | FN | TN |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    names = {"baseline_model": "Isolation Forest (trained model)",
             "per_file_model": "Isolation Forest (fitted on file, ≤5% flagged)",
             "rule_error_level": "Rule: flag ERROR/CRITICAL"}
    for key, label in names.items():
        m = t[key]
        cm = m["confusion_matrix"]
        lines.append(
            f"| {label} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | "
            f"{m['false_positive_rate']:.4f} | {m.get('roc_auc', '—')} | {m.get('pr_auc', '—')} | "
            f"{cm['tp']} | {cm['fp']} | {cm['fn']} | {cm['tn']} |"
        )
    lines += ["", "## Recall by anomaly type (test set)", "",
              "| Type | Events | Trained model | Fitted on file | ERROR rule |", "|---|---:|---:|---:|---:|"]
    for kind, v in t["baseline_model"]["recall_by_type"].items():
        lines.append(f"| {kind} | {v['events']} | {v['recall']:.2f} | "
                     f"{t['per_file_model']['recall_by_type'][kind]['recall']:.2f} | "
                     f"{t['rule_error_level']['recall_by_type'][kind]['recall']:.2f} |")
    if "holdout" in metrics:
        h = metrics["holdout"]
        lines += ["", f"## Held-out confirmation (dataset seed {h['seed']}, never used for design decisions)", "",
                  "| Method | Precision | Recall | F1 | FPR | ROC-AUC | PR-AUC |", "|---|---:|---:|---:|---:|---:|---:|"]
        for key, label in names.items():
            m = h["test"][key]
            lines.append(f"| {label} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | "
                         f"{m['false_positive_rate']:.4f} | {m.get('roc_auc', '—')} | {m.get('pr_auc', '—')} |")
    lines += [
        "",
        "## Caveats",
        "",
        "- The data is synthetic. Real logs are noisier, so expect lower precision in practice.",
        "- Anomaly types that do not occur in the test period are not represented above.",
        "- Single INFO-level events whose only signal is the hour (off-hours admin exports) are",
        "  largely missed: one weak feature rarely isolates a point in an Isolation Forest.",
        "- Fitting on the file itself is weaker on in-domain data, so `auto` mode only does that",
        "  when most of the file's message patterns are unknown to the trained model.",
        "- The threshold was tuned on labelled validation data; uploaded files have no labels,",
        "  so the same absolute threshold is reused for them.",
        "- Rate features (events per service per minute, errors per 5-minute window) depend on",
        "  traffic density. In the Phase 6 load test, a file with 7x the training traffic over the",
        "  same time span scored precision 0.51 / FPR 4.4%, against 0.70 / 2.0% at the training",
        "  density (recall about 0.91 in both). See `docs/testing.md`, section 4.",
        "",
    ]
    return "\n".join(lines)
