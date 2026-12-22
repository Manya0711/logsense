"""Generate the labelled synthetic dataset.

Usage: python ml/scripts/generate_dataset.py [--seed 42] [--normal 14000]
"""

from __future__ import annotations

import argparse
from pathlib import Path

from logsense_ml.synthetic import generate, write_dataset

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--normal", type=int, default=14_000, help="approximate number of normal events")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "datasets")
    args = parser.parse_args()

    events = generate(seed=args.seed, normal_events=args.normal)
    log_path = args.out_dir / "synthetic_logs.log"
    labels_path = args.out_dir / "synthetic_logs_labels.csv"
    write_dataset(events, log_path, labels_path)
    anomalies = sum(e.is_anomaly for e in events)
    print(f"Wrote {len(events)} events ({anomalies} anomalies, {anomalies / len(events):.2%}) to {log_path}")
    print(f"Labels: {labels_path}")


if __name__ == "__main__":
    main()
