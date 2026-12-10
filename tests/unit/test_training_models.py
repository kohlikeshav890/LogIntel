"""Threshold, metric and sparse model regressions on small numerical inputs."""

import math
import warnings
from fractions import Fraction

import numpy as np
import pytest
from scipy.sparse import csr_matrix, isspmatrix_csr
from sklearn.exceptions import ConvergenceWarning

from logintel.training.baselines import AlwaysNormal, StatisticalRarity
from logintel.training.estimators import AnomalyEstimator, LogisticAnomaly
from logintel.training.metrics import evaluate
from logintel.training.thresholds import decisions, select_threshold


@pytest.mark.parametrize(("y", "scores", "expected"), [
    ([0, 0, 1, 1], [0, 0, 1, 1], 1),
    ([1, 1, 0, 0], [0, 0, 1, 1], 0),
    ([0, 0, 1, 1], [0, 0, 0, 0], 0),
    ([1, 0, 0, 1], [3, 2, 2, 2], 3),  # F1 ties at 2/3, precision breaks the tie.
    ([0, 1, 0, 1], [3, 2, 2, 2], 2),
    ([0, 0, 0], [1, 2, 3], None),  # All decision rules tie at zero F1 and precision.
    ([1, 1], [0, 1], 0),
])
def test_threshold_decision_cases(y, scores, expected):
    assert select_threshold(y, scores) == expected


def test_threshold_matches_brute_force_for_random_small_tied_arrays():
    rng = np.random.default_rng(42)
    for count in range(1, 65):
        for _ in range(8):
            scores = rng.integers(-5, 6, size=count)
            y = rng.integers(0, 2, size=count)

            def objective(threshold, scores=scores, y=y):
                predicted = decisions(scores, threshold)
                tp = int(np.count_nonzero(y & predicted))
                alerts = int(predicted.sum())
                return (Fraction(2 * tp, int(y.sum()) + alerts or 1),
                        Fraction(tp, alerts or 1), math.inf if threshold is None else threshold)

            assert select_threshold(y, scores) == max((None, *set(scores)), key=objective)


def test_inclusive_decisions_and_nonfinite_rejection():
    assert decisions([0.0, 0.5, 1.0], 0.5).tolist() == [0, 1, 1]
    assert decisions([0.0, 0.5, 1.0], None).tolist() == [0, 0, 0]
    with pytest.raises(ValueError, match="finite threshold"):
        decisions([0.0], float("inf"))
    for invalid in ([0.0, float("nan")], [0.0, float("inf")], [[0.0], [0.5]], [0j, 1j]):
        with pytest.raises(ValueError, match="finite real anomaly score"):
            select_threshold([0, 1], invalid)
    with pytest.raises(ValueError, match="binary"):
        evaluate([0, 2], [0, 1], 0.5)


def test_dummy_and_class_prevalence():
    y = np.array([0] * 8 + [1] * 2)
    X = csr_matrix((len(y), 2), dtype=np.float32)
    dummy = AlwaysNormal().fit(X, y)
    scores = dummy.score_anomaly(X)
    assert np.all(dummy.predict(X) == 0)
    metrics = evaluate(y, scores, None)
    assert (metrics["tp"], metrics["tn"], metrics["fp"], metrics["fn"]) == (0, 8, 0, 2)
    assert metrics["accuracy"] == metrics["specificity"] * 0.8 == 0.8
    assert metrics["f1"] == metrics["precision"] == metrics["recall"] == metrics["false_positive_rate"] == 0.0
    assert metrics["average_precision"] == metrics["prevalence"] == 0.2
    assert metrics["balanced_accuracy"] == metrics["roc_auc"] == 0.5


def test_confusion_and_single_class_metrics():
    metrics = evaluate([0, 0, 0, 1, 1], [0, 0, 0.6, 0.7, 0.3], 0.5)
    assert (metrics["tp"], metrics["tn"], metrics["fp"], metrics["fn"]) == (1, 2, 1, 1)
    assert metrics["accuracy"] == 0.6
    assert metrics["precision"] == metrics["recall"] == metrics["f1"] == 0.5
    assert metrics["false_positive_rate"] == pytest.approx(1 / 3)
    assert metrics["specificity"] == pytest.approx(2 / 3)
    assert metrics["balanced_accuracy"] == pytest.approx(7 / 12)
    normal = evaluate([0, 0], [1, 0], None)
    anomalous = evaluate([1, 1], [1, 0], 0)
    for single_class in (normal, anomalous):
        assert single_class["average_precision"] is single_class["roc_auc"] is single_class["balanced_accuracy"] is None
        assert single_class["accuracy"] == 1
    assert normal["recall"] is None and normal["precision"] == normal["f1"] == 0
    assert anomalous["specificity"] is anomalous["false_positive_rate"] is None
    assert anomalous["recall"] == anomalous["precision"] == anomalous["f1"] == 1


def test_rarity_uses_exact_normal_training_counts_and_unknown_column():
    X = csr_matrix([[1, 0, 0], [1, 0, 0], [0, 1, 0], [8, 0, 0], [1, 0, 0]], dtype=np.float32)
    y = np.array([0, 0, 0, 1, 1])
    validation = csr_matrix([[1, 0, 0], [0, 1, 0], [8, 0, 0], [1, 0, 1]], dtype=np.float32)
    model = StatisticalRarity().fit(X, y)
    reverse = StatisticalRarity().fit(X[::-1], y[::-1])
    assert tuple(model.pattern_counts.items()) == tuple(reverse.pattern_counts.items())
    assert model.normal_count == 3
    assert sorted(model.pattern_counts.values()) == [1, 2]
    assert model.score_anomaly(validation) == pytest.approx(-np.log([0.75, 0.5, 0.25, 0.25]))
    assert model.predict(validation, -math.log(0.5)).tolist() == [0, 1, 1, 1]
    with pytest.raises(ValueError, match="normal training sessions"):
        StatisticalRarity().fit(X, np.ones_like(y))
    with pytest.raises(ValueError, match="exact event counts"):
        model.score_anomaly(csr_matrix([[0.5, 0, 0]]))


@pytest.mark.parametrize("weight", [None, "balanced"])
def test_logistic_training_scaler_weight_and_scoring_use_sparse_inputs(weight, monkeypatch):
    def reject_dense(*args, **kwargs):
        pytest.fail("Training features must stay sparse")

    monkeypatch.setattr(csr_matrix, "toarray", reject_dense)
    monkeypatch.setattr(csr_matrix, "todense", reject_dense)
    X = csr_matrix([[1, 0], [1, 0], [2, 0], [2, 1], [30, 11]], dtype=np.float32)
    y = np.array([0, 0, 0, 0, 1])
    validation = csr_matrix([[1, 0], [70, 30], [80, 50]], dtype=np.float32)
    model = LogisticAnomaly(weight).fit(X, y)
    scaler = model.pipeline["scale"]
    assert scaler.with_mean is False
    assert scaler.mean_ == pytest.approx([7.2, 2.4])
    assert scaler.var_ == pytest.approx(np.var([[1, 0], [1, 0], [2, 0], [2, 1], [30, 11]], axis=0))
    assert scaler.n_samples_seen_ == len(y)
    expected_weights = {"0": 1.0, "1": 1.0} if weight is None else {"0": 5 / 8, "1": 5 / 2}
    assert model.class_weights == expected_weights and model.pipeline["classifier"].class_weight == weight
    assert isspmatrix_csr(scaler.transform(validation))
    scores = model.score_anomaly(validation)
    assert 0 <= scores[0] < scores[1] < scores[2] <= 1
    assert scaler.n_samples_seen_ == len(y) and model.class_weights == expected_weights

    # Explicit class lookup must also work when class 1 is the first probability column.
    monkeypatch.setattr(model.pipeline["classifier"], "classes_", np.array([1, 0]))
    monkeypatch.setattr(model.pipeline, "predict_proba", lambda X: np.array([[0.1, 0.9]] * X.shape[0]))
    assert model.score_anomaly(validation) == pytest.approx([0.1, 0.1, 0.1])


def test_nonfinite_estimator_scores_and_convergence_are_errors(monkeypatch):
    class BrokenScores(AlwaysNormal):
        def _score(self, X):
            return np.repeat(np.nan, X.shape[0])

    X = csr_matrix([[1], [2]], dtype=np.float32)
    y = np.array([0, 1])
    with pytest.raises(ValueError, match="finite real anomaly score"):
        BrokenScores().fit(X, y).score_anomaly(X)

    model = LogisticAnomaly()

    def fail(*args):
        warnings.warn("forced convergence failure", ConvergenceWarning, stacklevel=2)

    monkeypatch.setattr(model.pipeline, "fit", fail)
    with pytest.raises(RuntimeError, match="did not converge.*forced convergence failure"):
        model.fit(X, y)
    assert isinstance(model, AnomalyEstimator) and model.feature_dimension is None
