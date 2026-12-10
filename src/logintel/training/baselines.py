"""Always-normal and normal-only sparse pattern rarity baselines."""

from collections import Counter
from collections.abc import Iterator

import numpy as np
from scipy.sparse import csr_matrix

from logintel.training.estimators import AnomalyEstimator


class AlwaysNormal(AnomalyEstimator):
    score_kind = "decision_score"

    def parameters(self) -> tuple[dict, dict]:
        return {"constant_score": 0.0, "default_decision": "always_normal"}, {}

    def _fit(self, X: csr_matrix, y: np.ndarray) -> None:
        """This baseline has no learned parameters."""

    def _score(self, X: csr_matrix) -> np.ndarray:
        return np.zeros(X.shape[0])

    def predict(self, X: csr_matrix, threshold: float | None = None) -> np.ndarray:
        return super().predict(X, threshold)


def _pattern_keys(X: csr_matrix, rows) -> Iterator[bytes]:
    """Encode canonical count vectors as index bytes followed by count bytes."""
    X.check_format(full_check=True)
    if (not X.has_canonical_format or np.any(X.data <= 0) or np.any(X.data > 2**24)
            or np.any(X.data != np.floor(X.data))):
        raise ValueError("Rarity patterns require canonical CSR with positive, exact event counts")
    indices = X.indices.astype("<u8", copy=False)
    counts = X.data.astype("<u8")
    for row in rows:
        start, stop = X.indptr[row:row + 2]
        yield indices[start:stop].tobytes() + counts[start:stop].tobytes()


class StatisticalRarity(AnomalyEstimator):
    score_kind = "statistical_rarity"

    def parameters(self) -> tuple[dict, dict]:
        return {"training_class": 0, "smoothing": 1, "pattern_encoding": "canonical-csr-u64-le-v1"}, {}

    def _fit(self, X: csr_matrix, y: np.ndarray) -> None:
        normal_rows = np.flatnonzero(y == 0)
        if not normal_rows.size:
            raise ValueError("Rarity requires normal training sessions")
        counts = Counter(_pattern_keys(X, normal_rows))
        self.pattern_counts = dict(sorted(counts.items()))
        self.normal_count = normal_rows.size

    def _score(self, X: csr_matrix) -> np.ndarray:
        counts = np.fromiter((self.pattern_counts.get(key, 0) for key in _pattern_keys(X, range(X.shape[0]))),
                             dtype=np.float64, count=X.shape[0])
        return -np.log((counts + 1) / (self.normal_count + 1))
