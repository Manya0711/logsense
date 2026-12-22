"""Train the Isolation Forest, tune its threshold, evaluate, and save artifacts.

Usage: python ml/scripts/train.py [--version if-v1]
Outputs: models/<version>.joblib, models/metrics_<version>.json, docs/model_evaluation.md
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from logsense_ml.evaluate import metrics_markdown, train_and_evaluate
from logsense_ml.model import ModelParams
from logsense_ml.synthetic import generate, write_dataset

ROOT = Path(__file__).resolve().parents[2]
DEFAULTS = ModelParams()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="if-v1")
    parser.add_argument("--log", type=Path, default=ROOT / "datasets" / "synthetic_logs.log")
    parser.add_argument("--labels", type=Path, default=ROOT / "datasets" / "synthetic_logs_labels.csv")
    parser.add_argument("--models-dir", type=Path, default=ROOT / "models")
    parser.add_argument("--svd-components", type=int, default=DEFAULTS.svd_components)
    parser.add_argument("--n-estimators", type=int, default=DEFAULTS.n_estimators)
    parser.add_argument("--report", type=Path, default=ROOT / "docs" / "model_evaluation.md",
                        help="where to write the evaluation report")
    parser.add_argument("--no-report", action="store_true", help="skip writing the report (e.g. in Docker builds)")
    parser.add_argument("--holdout-seed", type=int, default=2025,
                        help="also train+evaluate on a dataset from this unseen seed (0 to skip)")
    args = parser.parse_args()

    params = ModelParams(svd_components=args.svd_components, n_estimators=args.n_estimators)
    model, metrics = train_and_evaluate(args.log, args.labels, params, version=args.version)

    if args.holdout_seed:
        # Same protocol on an independently generated dataset that was never used for
        # design decisions; guards against overfitting choices to one dataset.
        with tempfile.TemporaryDirectory() as tmp:
            log, labels = Path(tmp) / "h.log", Path(tmp) / "h.csv"
            write_dataset(generate(seed=args.holdout_seed), log, labels)
            _, holdout = train_and_evaluate(log, labels, params, version=f"{args.version}-holdout")
        metrics["holdout"] = {"seed": args.holdout_seed, "threshold": holdout["threshold"],
                              "dataset": holdout["dataset"]["test"], "test": holdout["test"]}

    args.models_dir.mkdir(parents=True, exist_ok=True)
    model_path = args.models_dir / f"{args.version}.joblib"
    model.save(model_path)
    (args.models_dir / f"metrics_{args.version}.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    if not args.no_report:
        args.report.write_text(metrics_markdown(metrics), encoding="utf-8")

    test = metrics["test"]["baseline_model"]
    print(f"Saved {model_path}")
    print(f"threshold={metrics['threshold']}  test precision={test['precision']} recall={test['recall']} "
          f"f1={test['f1']} fpr={test['false_positive_rate']} roc_auc={test.get('roc_auc')}")


if __name__ == "__main__":
    main()
