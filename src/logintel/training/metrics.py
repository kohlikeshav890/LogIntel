"""Shared anomaly metrics with class 1 as the positive class."""

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

from logintel.training.thresholds import checked_scores, checked_targets, decisions

METRIC_POLICY = {
    "version": 1, "positive_class": 1, "ranking_metric": "average_precision",
    "average_precision": "recall-step weighted precision from raw scores",
    "no_skill_average_precision": "partition anomaly prevalence",
    "undefined_without_both_classes": ["average_precision", "roc_auc", "balanced_accuracy"],
    "undefined_without_anomalies": ["recall"],
    "undefined_without_normals": ["specificity", "false_positive_rate"],
    "zero_denominator_defaults": {"precision": 0, "f1": 0},
}


def ranking_metrics(targets, scores) -> dict:
    y = checked_targets(targets)
    score = checked_scores(scores, y.size)
    positives = int(np.count_nonzero(y))
    both = 0 < positives < y.size
    return {
        "rows": y.size, "anomalies": positives, "normals": y.size - positives,
        "prevalence": positives / y.size,
        "average_precision": float(average_precision_score(y, score)) if both else None,
        "roc_auc": float(roc_auc_score(y, score)) if both else None,
    }


def decision_metrics(targets, scores, threshold: float | None) -> dict:
    y = checked_targets(targets)
    predicted = decisions(checked_scores(scores, y.size), threshold)
    tp = int(np.count_nonzero(y & predicted))
    positives, positives_predicted = int(np.count_nonzero(y)), int(np.count_nonzero(predicted))
    fp, fn = positives_predicted - tp, positives - tp
    negatives = y.size - positives
    tn = negatives - fp
    recall = tp / positives if positives else None
    specificity = tn / negatives if negatives else None
    return {
        "tp": tp, "tn": tn, "fp": fp, "fn": fn, "accuracy": (tp + tn) / y.size,
        "precision": tp / positives_predicted if positives_predicted else 0.0,
        "recall": recall, "f1": 2 * tp / (positives + positives_predicted) if positives + positives_predicted else 0.0,
        "false_positive_rate": fp / negatives if negatives else None, "specificity": specificity,
        "balanced_accuracy": (recall + specificity) / 2 if positives and negatives else None,
    }


def evaluate(targets, scores, threshold: float | None) -> dict:
    """Return ranking and threshold-specific metrics on one aligned partition."""
    return {**ranking_metrics(targets, scores), **decision_metrics(targets, scores, threshold)}
