"""CPU tree candidates over ordered HDFS features."""

from pathlib import Path

import numpy as np
from joblib import parallel_config
from scipy.sparse import csr_matrix
from sklearn.ensemble import IsolationForest, RandomForestClassifier

from logintel.training.estimators import (
    RANDOM_SEED,
    AnomalyEstimator,
    anomaly_probability,
)

TREE_JOBS = 2
XGB_BATCH_ROWS = 32_768


class IsolationAnomaly(AnomalyEstimator):
    score_kind = "decision_score"

    def __init__(self):
        self.model = IsolationForest(n_estimators=100, max_samples=256, max_features=1.0, contamination="auto",
                                     bootstrap=False, random_state=RANDOM_SEED, n_jobs=TREE_JOBS)

    def parameters(self) -> tuple[dict, dict]:
        return self.model.get_params(), {"representation": "csr", "scaling": "none"}

    def _fit(self, X: csr_matrix, y: np.ndarray) -> None:
        normals = y == 0
        self.normal_count = int(np.count_nonzero(normals))
        if not self.normal_count:
            raise ValueError("Isolation Forest requires normal training sessions")
        self.model.fit(X[normals])

    def _score(self, X: csr_matrix) -> np.ndarray:
        with parallel_config(backend="sequential"):
            return -self.model.score_samples(X)

    @property
    def default_threshold(self) -> float:
        # sklearn marks decision_function < 0. Scores coincide at the offset;
        # advancing by one ULP translates strict > to the shared >= rule.
        return float(np.nextafter(-self.model.offset_, np.inf))


class RandomForestAnomaly(AnomalyEstimator):
    score_kind = "classifier_probability"
    default_threshold = 0.5

    def __init__(self):
        self.model = RandomForestClassifier(n_estimators=100, max_depth=16, min_samples_split=2,
                                            min_samples_leaf=1, max_features="sqrt", class_weight="balanced_subsample",
                                            bootstrap=True, random_state=RANDOM_SEED, n_jobs=TREE_JOBS)

    def parameters(self) -> tuple[dict, dict]:
        return self.model.get_params(), {"representation": "csr", "scaling": "none"}

    def _fit(self, X: csr_matrix, y: np.ndarray) -> None:
        if np.unique(y).size != 2:
            raise ValueError("Random Forest requires both training classes")
        self.model.fit(X, y)

    def _score(self, X: csr_matrix) -> np.ndarray:
        # Parallel tree construction uses n_jobs. Fixed tree summation order
        # during scoring keeps inclusive thresholds and reloads reproducible.
        with parallel_config(backend="sequential"):
            return anomaly_probability(self.model, X)


def dense_features(X: csr_matrix) -> np.ndarray:
    """Copy ordered CSR values into C-contiguous float32 with numerical zeros."""
    return X.astype(np.float32, copy=False).toarray(order="C")


class XGBoostAnomaly(AnomalyEstimator):
    score_kind = "classifier_probability"
    default_threshold = 0.5

    def __init__(self):
        # Keep the standard training extra independent of XGBoost.
        from xgboost import XGBClassifier

        self.model = XGBClassifier(
            objective="binary:logistic", tree_method="hist", device="cpu", n_estimators=150,
            max_depth=4, learning_rate=0.1, min_child_weight=1, subsample=0.8,
            colsample_bytree=0.8, reg_alpha=0, reg_lambda=1, random_state=RANDOM_SEED,
            n_jobs=TREE_JOBS, missing=np.nan,
        )

    def parameters(self) -> tuple[dict, dict]:
        params = {**self.model.get_params(), "missing": "NaN", "scale_pos_weight": "train_normal / train_anomaly"}
        return params, {"representation": "dense_float32", "implicit_csr_entries": "numeric_zero",
                        "scaling": "none", "scoring_batch_rows": XGB_BATCH_ROWS}

    def _fit(self, X: csr_matrix, y: np.ndarray) -> None:
        positives = int(np.count_nonzero(y))
        if not 0 < positives < y.size:
            raise ValueError("XGBoost requires both training classes")
        self.scale_pos_weight = (y.size - positives) / positives
        self.model.set_params(scale_pos_weight=self.scale_pos_weight)
        dense = dense_features(X)
        self.fit_dense_bytes = dense.nbytes
        self.model.fit(dense, y)

    def _score(self, X: csr_matrix) -> np.ndarray:
        scores = np.empty(X.shape[0], dtype=np.float32)
        self.score_dense_bytes = 0
        for start in range(0, X.shape[0], XGB_BATCH_ROWS):
            stop = min(start + XGB_BATCH_ROWS, X.shape[0])
            dense = dense_features(X[start:stop])
            self.score_dense_bytes = max(self.score_dense_bytes, dense.nbytes)
            scores[start:stop] = anomaly_probability(self.model, dense)
            del dense
        return scores

    @classmethod
    def restore(cls, path: Path) -> "XGBoostAnomaly":
        estimator = cls()
        estimator.model.load_model(path)
        estimator.feature_dimension = estimator.model.get_booster().num_features()
        return estimator
