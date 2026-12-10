"""CPU tree fitting, zero semantics, and validation score reproducibility."""

import numpy as np
import pytest
from scipy.sparse import csr_matrix, isspmatrix_csr

from logintel.training import trees
from logintel.training.thresholds import select_threshold


def test_isolation_fit_receives_only_normal_rows_and_negates_scores(monkeypatch):
    model = trees.IsolationAnomaly()
    X = csr_matrix(np.arange(792, dtype=np.float32).reshape(264, 3))
    y = np.r_[np.zeros(260, dtype=np.uint8), np.ones(4, dtype=np.uint8)]
    fit = model.model.fit

    def fit_checked(selected):
        assert isspmatrix_csr(selected)
        assert (X[y == 0] != selected).nnz == 0
        return fit(selected)

    monkeypatch.setattr(model.model, "fit", fit_checked)
    assert model.fit(X, y).normal_count == 260
    assert model.model.max_samples_ == 256 and len(model.model.estimators_) == 100
    assert model.model.n_jobs == 2
    validation = X[::17]
    scores = model.score_anomaly(validation)
    assert np.isfinite(scores).all()
    assert np.array_equal(scores, -model.model.score_samples(validation))
    assert np.array_equal(model.predict(validation, model.default_threshold), model.model.predict(validation) == -1)
    vy = np.r_[np.zeros(validation.shape[0] - 1), 1]
    threshold = select_threshold(vy, scores)
    assert np.array_equal(model.predict(validation, threshold), scores >= threshold)


def test_random_forest_passes_sparse_training_data_and_returns_explicit_positive_column(monkeypatch):
    X = csr_matrix([[0, 1], [1, 0], [1, 1], [10, 1], [11, 0]], dtype=np.float32)
    y = np.array([0, 0, 0, 0, 1], dtype=np.uint8)
    model = trees.RandomForestAnomaly()
    fit = model.model.fit

    def fit_checked(matrix, labels):
        assert matrix is X and labels is y
        assert isspmatrix_csr(matrix)
        assert model.model.class_weight == "balanced_subsample"
        assert model.model.bootstrap and model.model.n_jobs == 2
        return fit(matrix, labels)

    monkeypatch.setattr(model.model, "fit", fit_checked)
    model.fit(X, y)
    assert len(model.model.estimators_) == 100
    assert np.isfinite(model.score_anomaly(X)).all()
    monkeypatch.setattr(model.model, "classes_", np.array([1, 0]))
    monkeypatch.setattr(model.model, "predict_proba", lambda matrix: np.tile([0.1, 0.9], (matrix.shape[0], 1)))
    assert np.allclose(model.score_anomaly(X), 0.1)
    assert model.model.n_jobs == 2
    with pytest.raises(ValueError, match="different feature dimension"):
        model.score_anomaly(X[:, :1])


def test_xgboost_uses_training_weight_and_identical_ordered_dense_zero_semantics(monkeypatch):
    pytest.importorskip("xgboost")
    X = csr_matrix(np.repeat([[0, 7, 1], [0, 2, 0], [1, 0, 3]], 40, axis=0), dtype=np.float32)
    y = np.repeat([0, 0, 1], 40).astype(np.uint8)
    validation = csr_matrix([[0, 7, 1], [1, 0, 3], [0, 2, 0]], dtype=np.float32)
    model = trees.XGBoostAnomaly()
    fit = model.model.fit

    def fit_checked(dense, target):
        assert dense.dtype == np.float32 and dense.flags.c_contiguous
        assert np.array_equal(dense, X.toarray())
        assert np.array_equal(target, y)
        assert model.model.scale_pos_weight == 2.0
        return fit(dense, target)

    monkeypatch.setattr(model.model, "fit", fit_checked)
    model.fit(X, y)
    params = model.model.get_params()
    assert params["device"] == "cpu" and params["tree_method"] == "hist"
    assert params["n_jobs"] == 2 and params["n_estimators"] == 150 and np.isnan(params["missing"])
    assert model.model.get_booster().num_boosted_rounds() == 150
    assert model.fit_dense_bytes == X.shape[0] * X.shape[1] * 4

    monkeypatch.setattr(trees, "XGB_BATCH_ROWS", 2)
    predict = model.model.predict_proba
    batches = []

    def score_checked(dense):
        assert dense.dtype == np.float32 and dense.flags.c_contiguous
        batches.extend(dense.tolist())
        return predict(dense)

    monkeypatch.setattr(model.model, "predict_proba", score_checked)
    scores = model.score_anomaly(validation)
    assert batches == [[0, 7, 1], [1, 0, 3], [0, 2, 0]]
    assert np.isfinite(scores).all() and scores[1] > scores[0]
    assert np.array_equal(scores, predict(validation.toarray())[:, 1])
    assert model.score_dense_bytes == 2 * validation.shape[1] * 4
    assert model.model.scale_pos_weight == 2.0
    with pytest.raises(ValueError, match="finite CSR"):
        model.score_anomaly(csr_matrix([[np.nan, 2, 0]], dtype=np.float32))
