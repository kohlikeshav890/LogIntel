"""Inclusive anomaly decisions and deterministic validation threshold selection."""

import math

import numpy as np

THRESHOLD_POLICY = {
    "version": 1, "partition": "validation", "decision": "score >= threshold",
    "objectives": ["maximum anomaly F1", "maximum anomaly precision", "highest threshold"],
    "all_normal_threshold": None,
}


def checked_scores(scores, size: int) -> np.ndarray:
    values = np.asarray(scores)
    if values.shape != (size,) or values.dtype.kind not in "fiu":
        raise ValueError("Expected one finite real anomaly score per row")
    with np.errstate(over="ignore", invalid="ignore"):
        values = values.astype(np.float64, copy=False)
    if not np.all(np.isfinite(values)):
        raise ValueError("Expected one finite real anomaly score per row")
    return values


def checked_targets(targets) -> np.ndarray:
    values = np.asarray(targets)
    if (values.ndim != 1 or not values.size or values.dtype.kind not in "biuf"
            or not np.all((values == 0) | (values == 1))):
        raise ValueError("Expected a nonempty one-dimensional binary target array")
    return values.astype(np.uint8, copy=False)


def decisions(scores, threshold: float | None) -> np.ndarray:
    values = checked_scores(scores, len(scores))
    if threshold is None:
        return np.zeros(values.size, dtype=np.uint8)
    if not math.isfinite(threshold):
        raise ValueError("Use a finite threshold or None for the all-normal decision")
    return (values >= threshold).astype(np.uint8)


def select_threshold(validation_targets, validation_scores) -> float | None:
    """Sweep equal-score groups in descending order in O(N log N).

    F1 and precision ties use integer cross-products. The all-normal decision
    precedes every finite threshold and wins if all objectives tie.
    """
    targets = checked_targets(validation_targets)
    scores = checked_scores(validation_scores, targets.size)
    order = np.argsort(scores)[::-1]
    ordered = scores[order]
    ends = np.r_[np.flatnonzero(ordered[:-1] != ordered[1:]), targets.size - 1]
    cumulative_tp = np.cumsum(targets[order], dtype=np.int64)
    positives = int(cumulative_tp[-1])
    best_threshold = None
    best_tp, best_predicted = 0, 0
    for end in ends:
        predicted, tp = int(end) + 1, int(cumulative_tp[end])
        # F1 = 2 * TP / (positives + predicted); precision = TP / predicted.
        f1_comparison = tp * (positives + best_predicted) - best_tp * (positives + predicted)
        precision_comparison = tp * best_predicted - best_tp * predicted
        if f1_comparison > 0 or (f1_comparison == 0 and precision_comparison > 0):
            best_threshold = float(ordered[end])
            best_tp, best_predicted = tp, predicted
    return best_threshold
