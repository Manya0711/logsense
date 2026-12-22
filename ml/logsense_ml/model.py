"""Isolation Forest anomaly model and the backend-facing scorer.

Score semantics: `score = -IsolationForest.score_samples(X)`, which lies in
(0, 1]; ~0.5 is ordinary and values towards 1 are isolated quickly (unusual).
It is an *uncalibrated* anomaly score, never a probability.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
from scipy.stats import rankdata
from sklearn.compose import ColumnTransformer
from sklearn.decomposition import TruncatedSVD
from sklearn.ensemble import IsolationForest
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline

from .features import (
    NUMERIC_FEATURES,
    ReferenceFrequencies,
    add_context_features,
    build_feature_frame,
    describe_value,
    finalize_features,
    records_to_frame,
)
from .preprocessing import CleanRecord
from .scoring import DetectionReason, ScoreResult

logger = logging.getLogger(__name__)

ARTIFACT_FORMAT = 1


@dataclass(slots=True)
class ModelParams:
    n_estimators: int = 300
    max_samples: int | str = 256
    svd_components: int = 3
    tfidf_max_features: int = 1000
    random_state: int = 42
    max_reasons: int = 3
    reason_tail: float = 0.05  # a feature is a reason if <= 5% of reference events are as extreme


def _build_pipeline(params: ModelParams, n_rows: int, n_templates: int) -> Pipeline:
    # TruncatedSVD needs n_components < n_features; small files have few templates.
    components = max(1, min(params.svd_components, n_templates - 1, n_rows - 1))
    text = Pipeline([
        ("tfidf", TfidfVectorizer(
            token_pattern=r"<[A-Z]+>|[A-Za-z_][A-Za-z_]+",  # keep placeholder tokens as words
            ngram_range=(1, 2), max_features=params.tfidf_max_features, sublinear_tf=True,
        )),
        ("svd", TruncatedSVD(n_components=components, random_state=params.random_state)),
    ])
    features = ColumnTransformer([
        ("text", text, "template"),
        ("num", "passthrough", NUMERIC_FEATURES),
    ])
    forest = IsolationForest(
        n_estimators=params.n_estimators,
        max_samples=params.max_samples if isinstance(params.max_samples, str) else min(params.max_samples, n_rows),
        contamination="auto",  # threshold is chosen explicitly, see LogAnomalyModel.threshold
        random_state=params.random_state,
        n_jobs=-1,
    )
    return Pipeline([("features", features), ("forest", forest)])


@dataclass
class LogAnomalyModel:
    """TF-IDF/SVD text features + numeric features -> Isolation Forest."""

    params: ModelParams = field(default_factory=ModelParams)
    threshold: float = 0.6
    version: str = "if-v1"
    reference_label: str = "the training data"
    reference: ReferenceFrequencies = field(default_factory=ReferenceFrequencies)
    pipeline: Pipeline | None = None
    # Quantile grid (0.0, 0.001, ..., 1.0) of each numeric feature on the reference data,
    # used to state how rare a value is when explaining a detection.
    feature_quantiles: dict[str, np.ndarray] = field(default_factory=dict)
    max_flag_rate: float | None = None  # optional cap on the share of a file that is flagged
    trained_at: str | None = None
    training_rows: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    # ----------------------------------------------------------------- fitting
    def fit(self, records: list[CleanRecord]) -> LogAnomalyModel:
        raw = add_context_features(records_to_frame(records))
        self.reference = ReferenceFrequencies().fit(raw)
        frame = finalize_features(self.reference.transform(raw))
        self.pipeline = _build_pipeline(self.params, len(frame), frame["template_hash"].nunique())
        self.pipeline.fit(frame)
        grid = np.linspace(0.0, 1.0, 1001)
        self.feature_quantiles = {f: np.quantile(frame[f].to_numpy(dtype=float), grid) for f in NUMERIC_FEATURES}
        self.trained_at = datetime.now(timezone.utc).isoformat()
        self.training_rows = len(frame)
        return self

    # ----------------------------------------------------------------- scoring
    def features(self, records: list[CleanRecord]) -> pd.DataFrame:
        return build_feature_frame(records, self.reference)

    def score_frame(self, frame: pd.DataFrame) -> np.ndarray:
        if self.pipeline is None:
            raise RuntimeError("Model is not fitted.")
        return -self.pipeline.score_samples(frame)

    def tail_share(self, feature: str, value: float) -> float:
        """Approximate share of reference events with a value >= `value` (0..1)."""
        grid = self.feature_quantiles[feature]
        return 1.0 - float(np.searchsorted(grid, value, side="left")) / (len(grid) - 1)

    def reasons(self, row: pd.Series) -> list[DetectionReason]:
        """Features whose value is rare in the reference data, rarest first."""
        candidates = []
        for f in NUMERIC_FEATURES:
            value = float(row[f])
            median = float(self.feature_quantiles[f][500])
            share = self.tail_share(f, value)
            if value > median and share <= self.params.reason_tail:
                candidates.append((share, f))
        reasons = []
        for share, f in sorted(candidates)[: self.params.max_reasons]:
            p95 = float(self.feature_quantiles[f][950])
            text, value, baseline = describe_value(f, row, p95, self.reference_label)
            text += f" — only {max(share, 0.001) * 100:.1f}% of events in {self.reference_label} are this extreme"
            reasons.append(DetectionReason(feature=f, description=text, value=value, baseline=baseline))
        if not reasons:
            reasons.append(DetectionReason(
                feature="combination",
                description=("no single feature is extreme; the combination of severity, timing, "
                             "message pattern and service activity is unusual"),
            ))
        return reasons

    # -------------------------------------------------------------- persistence
    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({
            "format": ARTIFACT_FORMAT,
            "sklearn_version": sklearn.__version__,
            "model": self,
        }, path, compress=3)

    @classmethod
    def load(cls, path: Path) -> LogAnomalyModel:
        bundle = joblib.load(path)
        if not isinstance(bundle, dict) or bundle.get("format") != ARTIFACT_FORMAT:
            raise ValueError(f"{path} is not a LogSense model artifact (format {ARTIFACT_FORMAT}).")
        if bundle["sklearn_version"] != sklearn.__version__:
            logger.warning(
                "Model trained with scikit-learn %s but running %s; retrain if scores look wrong.",
                bundle["sklearn_version"], sklearn.__version__,
            )
        model = bundle["model"]
        if not isinstance(model, cls):
            raise ValueError(f"{path} does not contain a {cls.__name__}.")
        return model


def within_file_percentiles(scores: np.ndarray) -> np.ndarray:
    """Percentile rank (0-100] of each score among the file's own scores."""
    return rankdata(scores, method="max") / len(scores) * 100.0


class IsolationForestScorer:
    """Scorer used by the backend ingestion pipeline.

    mode="baseline": always use the trained model.
    mode="per_file": fit a fresh model on each file (Isolation Forest is unsupervised).
    mode="auto" (default): use the trained model when the file looks like the data it
    was trained on (at least `min_coverage` of entries have known message templates);
    otherwise, if the file has at least `per_file_min_entries` entries, fit a model on
    the file itself, because template rarity against an unrelated vocabulary is
    meaningless. Evaluation showed the trained model is better on in-domain data.

    The validation-tuned threshold is used in every mode; score_samples is normalised
    to a comparable (0, 1] scale, but this transfer is an approximation.
    """

    def __init__(self, baseline: LogAnomalyModel, mode: str = "auto",
                 per_file_min_entries: int = 500, min_coverage: float = 0.5,
                 per_file_max_rate: float = 0.05) -> None:
        if mode not in {"auto", "baseline", "per_file"}:
            raise ValueError(f"Unknown scoring mode: {mode}")
        self.baseline = baseline
        self.mode = mode
        self.per_file_min_entries = per_file_min_entries
        self.min_coverage = min_coverage
        self.per_file_max_rate = per_file_max_rate

    def coverage(self, records: list[CleanRecord]) -> float:
        """Share of records whose message template appears in the training data."""
        known = self.baseline.reference.template_counts
        return sum(r.template_hash in known for r in records) / len(records)

    @property
    def model_version(self) -> str:
        return self.baseline.version

    def _model_for(self, records: list[CleanRecord]) -> tuple[LogAnomalyModel, str]:
        if self.mode == "baseline" or len(records) < 2:
            return self.baseline, self.baseline.version
        if self.mode == "auto":
            coverage = self.coverage(records)
            if coverage >= self.min_coverage or len(records) < self.per_file_min_entries:
                logger.info("Scoring with trained model (template coverage %.0f%%)", coverage * 100)
                return self.baseline, self.baseline.version
            logger.info("Template coverage %.0f%%: fitting a model on the file", coverage * 100)
        model = LogAnomalyModel(params=self.baseline.params, threshold=self.baseline.threshold,
                                version=f"{self.baseline.version}-file",
                                reference_label="this file", max_flag_rate=self.per_file_max_rate).fit(records)
        return model, model.version

    def score(self, records: list[CleanRecord]) -> ScoreResult:
        if not records:
            return ScoreResult([], [], [], self.baseline.threshold, self.model_version)
        model, version = self._model_for(records)
        frame = model.features(records)
        scores = model.score_frame(frame)
        threshold = model.threshold
        flags = scores >= threshold
        if model.max_flag_rate is not None:
            # The transferred threshold is approximate for a model fitted on the file, so
            # never flag more than `max_flag_rate` of the file (a contamination bound).
            # Rank-based so that tied scores cannot push the count past the cap.
            k = int(model.max_flag_rate * len(scores))
            allowed = np.zeros(len(scores), dtype=bool)
            allowed[np.argsort(-scores, kind="stable")[:k]] = True
            flags &= allowed
            if flags.any():
                threshold = max(threshold, float(scores[flags].min()))
        reasons = {int(i): model.reasons(frame.iloc[i]) for i in np.flatnonzero(flags)}
        return ScoreResult(
            scores=[float(s) for s in scores],
            is_anomaly=[bool(f) for f in flags],
            percentiles=[float(p) for p in within_file_percentiles(scores)],
            threshold=float(threshold),
            model_version=version,
            reasons=reasons,
        )
