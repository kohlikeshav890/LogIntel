"""Sparse anomaly estimators and their common higher-is-more-anomalous interface."""

import warnings
from abc import ABC, abstractmethod

import numpy as np
from scipy.sparse import csr_matrix, isspmatrix_csr
from sklearn.exceptions import ConvergenceWarning, NotFittedError
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.utils.class_weight import compute_class_weight

from logintel.training.thresholds import checked_scores, checked_targets, decisions

RANDOM_SEED = 42


def anomaly_probability(classifier, X) -> np.ndarray:
    anomaly_index, = np.flatnonzero(classifier.classes_ == 1)
    return classifier.predict_proba(X)[:, anomaly_index]


class AnomalyEstimator(ABC):
    """Fit on aligned CSR features and targets, then emit a row-aligned anomaly score."""

    score_kind: str
    feature_dimension: int | None = None

    def fit(self, X_train: csr_matrix, y_train: np.ndarray) -> "AnomalyEstimator":
        self._check_matrix(X_train)
        y = checked_targets(y_train)
        if X_train.shape[0] != y.size:
            raise ValueError("Training features and labels must have the same number of rows")
        self.feature_dimension = None
        self._fit(X_train, y)
        self.feature_dimension = X_train.shape[1]
        return self

    def score_anomaly(self, X: csr_matrix) -> np.ndarray:
        if self.feature_dimension is None:
            raise NotFittedError("Fit the estimator before scoring")
        self._check_matrix(X)
        if X.shape[1] != self.feature_dimension:
            raise ValueError("Scoring matrix has a different feature dimension")
        return checked_scores(self._score(X), X.shape[0])

    def predict(self, X: csr_matrix, threshold: float | None) -> np.ndarray:
        return decisions(self.score_anomaly(X), threshold)

    @staticmethod
    def _check_matrix(X: csr_matrix) -> None:
        if not isspmatrix_csr(X) or not np.isfinite(X.data).all():
            raise ValueError("Expected a finite CSR feature matrix")

    @abstractmethod
    def _fit(self, X: csr_matrix, y: np.ndarray) -> None:
        ...

    @abstractmethod
    def _score(self, X: csr_matrix) -> np.ndarray:
        ...

    @abstractmethod
    def parameters(self) -> tuple[dict, dict]:
        """Return estimator and preprocessing parameters separately."""


class LogisticAnomaly(AnomalyEstimator):
    score_kind = "classifier_probability"
    default_threshold = 0.5

    def __init__(self, class_weight: str | None = None):
        self.pipeline = Pipeline([
            ("scale", StandardScaler(with_mean=False)),
            ("classifier", LogisticRegression(penalty="l2", solver="liblinear", C=1.0, max_iter=1000,
                                              random_state=RANDOM_SEED, class_weight=class_weight)),
        ])

    def parameters(self) -> tuple[dict, dict]:
        return self.pipeline["classifier"].get_params(), self.pipeline["scale"].get_params()

    def _fit(self, X: csr_matrix, y: np.ndarray) -> None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", ConvergenceWarning)
                self.pipeline.fit(X, y)
        except ConvergenceWarning as error:
            raise RuntimeError(f"Logistic Regression did not converge: {error}") from error
        classifier = self.pipeline["classifier"]
        self.iterations = classifier.n_iter_.tolist()
        self.class_weights = dict(zip(classifier.classes_.astype(str),
                                      compute_class_weight(classifier.class_weight, classes=classifier.classes_, y=y),
                                      strict=True))

    def _score(self, X: csr_matrix) -> np.ndarray:
        return anomaly_probability(self.pipeline, X)
