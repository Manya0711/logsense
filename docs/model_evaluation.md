# LogSense anomaly model evaluation — `if-v1`

Trained 2026-12-21T14:56:39.090243+00:00. Threshold **0.552438** (max F1 on the validation split).

> Scores are uncalibrated Isolation Forest scores (higher = more unusual), not probabilities.

## Data (chronological split)

| Split | Events | Anomalies | Rate | From | To |
|---|---:|---:|---:|---|---|
| train | 8608 | 400 | 4.65% | 2024-05-06T00:03 | 2024-05-10T08:00 |
| validation | 2869 | 175 | 6.10% | 2024-05-10T08:01 | 2024-05-11T14:05 |
| test | 2870 | 71 | 2.47% | 2024-05-11T14:05 | 2024-05-12T23:59 |

## Test-set results

| Method | Precision | Recall | F1 | FPR | ROC-AUC | PR-AUC | TP | FP | FN | TN |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Isolation Forest (trained model) | 0.562 | 0.958 | 0.708 | 0.0189 | 0.9927 | 0.8859 | 68 | 53 | 3 | 2746 |
| Isolation Forest (fitted on file, ≤5% flagged) | 0.441 | 0.887 | 0.589 | 0.0286 | 0.9896 | 0.8008 | 63 | 80 | 8 | 2719 |
| Rule: flag ERROR/CRITICAL | 0.465 | 0.648 | 0.541 | 0.0189 | — | — | 46 | 53 | 25 | 2746 |

## Recall by anomaly type (test set)

| Type | Events | Trained model | Fitted on file | ERROR rule |
|---|---:|---:|---:|---:|
| http_500_spike | 25 | 1.00 | 1.00 | 1.00 |
| latency_spike | 22 | 1.00 | 0.82 | 0.00 |
| off_hours_admin | 3 | 0.00 | 0.00 | 0.00 |
| rare_message | 3 | 1.00 | 0.67 | 1.00 |
| timeout_cascade | 18 | 1.00 | 1.00 | 1.00 |

## Held-out confirmation (dataset seed 2025, never used for design decisions)

| Method | Precision | Recall | F1 | FPR | ROC-AUC | PR-AUC |
|---|---:|---:|---:|---:|---:|---:|
| Isolation Forest (trained model) | 0.909 | 0.941 | 0.925 | 0.0059 | 0.9937 | 0.9251 |
| Isolation Forest (fitted on file, ≤5% flagged) | 0.562 | 0.476 | 0.516 | 0.0232 | 0.9757 | 0.7218 |
| Rule: flag ERROR/CRITICAL | 0.718 | 0.882 | 0.792 | 0.0217 | — | — |

## Caveats

- The data is synthetic. Real logs are noisier, so expect lower precision in practice.
- Anomaly types that do not occur in the test period are not represented above.
- Single INFO-level events whose only signal is the hour (off-hours admin exports) are
  largely missed: one weak feature rarely isolates a point in an Isolation Forest.
- Fitting on the file itself is weaker on in-domain data, so `auto` mode only does that
  when most of the file's message patterns are unknown to the trained model.
- The threshold was tuned on labelled validation data; uploaded files have no labels,
  so the same absolute threshold is reused for them.
- Rate features (events per service per minute, errors per 5-minute window) depend on
  traffic density. In the Phase 6 load test, a file with 7x the training traffic over the
  same time span scored precision 0.51 / FPR 4.4%, against 0.70 / 2.0% at the training
  density (recall about 0.91 in both). See `docs/testing.md`, section 4.
