"""Feature engineering for log anomaly detection.

Two kinds of features:

* Context features (computed from the file itself, no fitting): how busy the
  service is, how often the same message pattern repeats, and the error ratio
  in a time window centred on each event. Centred windows are appropriate
  because files are analysed after the fact, so the whole burst is visible.
* Reference features (fitted on training data and stored with the model):
  how rare the message template is and how rare activity is at that hour.

All numeric features are oriented so that *larger means more unusual*,
which lets detection reasons be read from the upper tail.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .preprocessing import LEVEL_RANK, CleanRecord

SERVICE_WINDOW_S = 60.0
TEMPLATE_WINDOW_S = 60.0
TEMPLATE_BURST_WINDOW_S = 600.0
ERROR_WINDOW_S = 300.0

NUMERIC_FEATURES = [
    "severity",
    "is_5xx",
    "latency_excess",
    "template_rarity",
    "hour_rarity",
    "log_svc_rate",
    "tpl_burst",
    "svc_error_ratio_5m",
]


def records_to_frame(records: list[CleanRecord]) -> pd.DataFrame:
    """Raw per-record frame (input order preserved; index = position in `records`)."""
    if not records:
        raise ValueError("Cannot build features from zero records.")
    first_ts = next((r.timestamp for r in records if r.timestamp is not None), None)
    rows = []
    for i, r in enumerate(records):
        if r.timestamp is not None:
            seconds = r.timestamp.timestamp()
            hour = r.timestamp.hour
        else:  # no timestamps in the whole file: treat each line as one second apart
            seconds = float(i) if first_ts is None else first_ts.timestamp()
            hour = -1
        rows.append(
            {
                "t": seconds,
                "hour": hour,
                "level": r.level,
                "service": r.service,
                "template": r.template,
                "template_hash": r.template_hash,
                "http_status": r.http_status if r.http_status is not None else 0,
                "latency_ms": r.latency_ms if r.latency_ms is not None else np.nan,
            }
        )
    return pd.DataFrame(rows)


def _centred_window_counts(times: np.ndarray, window: float, weights: np.ndarray | None = None) -> np.ndarray:
    """For each t, sum of weights of events with |t' - t| <= window/2 (times must be sorted)."""
    half = window / 2
    lo = np.searchsorted(times, times - half, side="left")
    hi = np.searchsorted(times, times + half, side="right")
    if weights is None:
        return (hi - lo).astype(float)
    csum = np.concatenate([[0.0], np.cumsum(weights)])
    return csum[hi] - csum[lo]


def add_context_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Add windowed per-service and per-template counts. Pure function of the frame."""
    df = frame.copy()
    is_error = df["level"].isin(["ERROR", "CRITICAL"]).to_numpy(dtype=float)
    svc_count = np.zeros(len(df))
    svc_errors = np.zeros(len(df))
    svc_count_5m = np.zeros(len(df))
    tpl_count = np.zeros(len(df))
    tpl_count_10m = np.zeros(len(df))

    for _, idx in df.groupby("service", sort=False).indices.items():
        order = idx[np.argsort(df["t"].to_numpy()[idx], kind="stable")]
        times = df["t"].to_numpy()[order]
        svc_count[order] = _centred_window_counts(times, SERVICE_WINDOW_S)
        svc_count_5m[order] = _centred_window_counts(times, ERROR_WINDOW_S)
        svc_errors[order] = _centred_window_counts(times, ERROR_WINDOW_S, is_error[order])

    for _, idx in df.groupby("template_hash", sort=False).indices.items():
        order = idx[np.argsort(df["t"].to_numpy()[idx], kind="stable")]
        times = df["t"].to_numpy()[order]
        tpl_count[order] = _centred_window_counts(times, TEMPLATE_WINDOW_S)
        tpl_count_10m[order] = _centred_window_counts(times, TEMPLATE_BURST_WINDOW_S)

    df["svc_count_60s"] = svc_count
    df["tpl_count_60s"] = tpl_count
    df["tpl_count_10m"] = tpl_count_10m
    df["svc_error_ratio_5m"] = np.where(svc_count_5m > 0, svc_errors / np.maximum(svc_count_5m, 1), 0.0)
    return df


@dataclass(slots=True)
class ReferenceFrequencies:
    """Template/hour frequencies and per-template latency learned from the training corpus."""

    template_counts: dict[str, int] = field(default_factory=dict)
    hour_counts: dict[int, int] = field(default_factory=dict)
    total: int = 0
    duration_s: float = 1.0
    template_log_latency: dict[str, float] = field(default_factory=dict)
    global_log_latency: float = 0.0

    def fit(self, frame: pd.DataFrame) -> ReferenceFrequencies:
        self.template_counts = dict(Counter(frame["template_hash"]))
        self.hour_counts = {int(h): int(c) for h, c in Counter(frame["hour"]).items()}
        self.total = len(frame)
        self.duration_s = max(float(frame["t"].max() - frame["t"].min()), 1.0)
        timed = frame.dropna(subset=["latency_ms"])
        if not timed.empty:
            log_lat = np.log1p(timed["latency_ms"])
            self.template_log_latency = log_lat.groupby(timed["template_hash"]).median().to_dict()
            self.global_log_latency = float(log_lat.median())
        return self

    def template_count(self, template_hash: str) -> int:
        return self.template_counts.get(template_hash, 0)

    def transform(self, frame: pd.DataFrame) -> pd.DataFrame:
        if self.total == 0:
            raise RuntimeError("ReferenceFrequencies must be fitted before transform.")
        df = frame.copy()
        # Laplace smoothing: unseen templates get the maximum rarity, not infinity.
        denom = self.total + 1
        tpl = df["template_hash"].map(lambda h: self.template_counts.get(h, 0)).to_numpy(dtype=float)
        df["template_ref_count"] = tpl
        df["template_rarity"] = -np.log((tpl + 1) / denom)
        hours = df["hour"].map(lambda h: self.hour_counts.get(int(h), 0)).to_numpy(dtype=float)
        df["hour_ref_share"] = hours / self.total
        # Rarity of the hour relative to a uniform day (0 = average hour).
        df["hour_rarity"] = np.maximum(0.0, -np.log((hours + 1) / (denom / 24)))

        # Burst relative to the template's own normal rate: how many times more
        # often it occurs in a 10-minute window than the reference rate predicts.
        expected = tpl * TEMPLATE_BURST_WINDOW_S / self.duration_s
        df["template_expected_10m"] = expected
        df["tpl_burst"] = np.maximum(0.0, np.log((df["tpl_count_10m"] + 1) / (expected + 1)))

        # Latency relative to the typical latency of the same message template.
        typical = df["template_hash"].map(self.template_log_latency).fillna(self.global_log_latency)
        df["template_typical_latency_ms"] = np.expm1(typical)
        excess = np.log1p(df["latency_ms"]) - typical
        df["latency_excess"] = np.maximum(0.0, excess.fillna(0.0))
        return df


def finalize_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Derive the numeric model inputs from context + reference columns."""
    df = frame.copy()
    df["severity"] = df["level"].map(LEVEL_RANK).fillna(1).astype(float)
    df["is_5xx"] = (df["http_status"] >= 500).astype(float)
    df["log_svc_rate"] = np.log1p(df["svc_count_60s"])
    return df


def build_feature_frame(records: list[CleanRecord], reference: ReferenceFrequencies) -> pd.DataFrame:
    frame = add_context_features(records_to_frame(records))
    return finalize_features(reference.transform(frame))


def describe_value(
    feature: str, row: pd.Series, baseline: float, reference_label: str = "the training data"
) -> tuple[str, float | str, float | str]:
    """Plain-language reason for one feature, with the observed value and its training baseline."""
    service = row["service"]
    if feature == "template_rarity":
        count = int(row["template_ref_count"])
        text = (f"message pattern never seen in {reference_label}" if count == 0
                else f"message pattern seen only {count} time(s) in {reference_label}")
        return text, count, "common"
    if feature == "hour_rarity":
        hour = int(row["hour"])
        return (f"occurred at {hour:02d}:00 UTC, when only {row['hour_ref_share'] * 100:.1f}% "
                f"of activity in {reference_label} happens", f"{hour:02d}:00", f"{100 / 24:.1f}% per hour on average")
    if feature == "tpl_burst":
        n = int(row["tpl_count_10m"])
        expected = float(row["template_expected_10m"])
        return (f"{n} occurrences of this message pattern within 10 minutes "
                f"(about {expected:.1f} expected from {reference_label})", n, round(expected, 2))
    if feature == "log_svc_rate":
        n = int(row["svc_count_60s"])
        typical = math.expm1(baseline)
        return f"'{service}' logged {n} events within 60 s (typical ≤ {typical:.0f})", n, round(typical, 1)
    if feature == "svc_error_ratio_5m":
        pct = row["svc_error_ratio_5m"] * 100
        return (f"{pct:.0f}% of '{service}' events in a 5-minute window were errors "
                f"(typical ≤ {baseline * 100:.0f}%)", round(pct, 1), round(baseline * 100, 1))
    if feature == "latency_excess":
        ms = float(row["latency_ms"])
        typical = float(row["template_typical_latency_ms"])
        return (f"latency {ms:.0f} ms vs a typical {typical:.0f} ms for this message pattern",
                round(ms, 1), round(typical, 1))
    if feature == "severity":
        return f"severity {row['level']}", str(row["level"]), "INFO/DEBUG"
    if feature == "is_5xx":
        return f"HTTP {int(row['http_status'])} server error", int(row["http_status"]), "2xx/4xx"
    return feature, float(row[feature]), baseline
