"""Bundle identity, schema-bound prediction and signed contribution parity."""

import json
from collections import Counter
from datetime import datetime

import joblib
import numpy as np
import pytest

from logintel.features.extraction import FeatureInput, transform_sessions
from logintel.features.schema import (
    TARGET_LABELS,
    FeatureSchema,
    Template,
    Vocabulary,
    json_identity,
)
from logintel.ingestion.dataset import DatasetError
from logintel.ingestion.sessions import SessionAggregate
from logintel.model_bundle import (
    BUNDLE_MANIFEST,
    LINEAR_FILE,
    MODEL_FILE,
    SCHEMA_FILE,
    linear_parameters,
    load_model_bundle,
    runtime_versions,
    verify_logit_reconstruction,
)
from logintel.training.estimators import LogisticAnomaly
from logintel.training.final_evaluate import file_inventory, write_json


def _session(block, counts):
    total = sum(counts.values())
    timestamp = datetime(2026, 12, 11)
    return SessionAggregate(block, timestamp, timestamp, 1, total, total, Counter(counts), Counter(INFO=total))


@pytest.fixture
def bundle_fixture(tmp_path):
    schema = FeatureSchema(Vocabulary((Template("a" * 64), Template("b" * 64))), "chronological", "c" * 64, "A")
    rows = [_session("blk_1", {"a" * 64: 3}), _session("blk_2", {"a" * 64: 2, "d" * 64: 1}),
            _session("blk_3", {"b" * 64: 5}), _session("blk_4", {"b" * 64: 4})]
    X = transform_sessions((FeatureInput.from_aggregate(row) for row in rows), schema)
    model = LogisticAnomaly("balanced").fit(X, np.array([0, 0, 1, 1], dtype=np.uint8))
    boundary = float(model.score_anomaly(X)[3])
    joblib.dump(model, tmp_path / MODEL_FILE)
    write_json(tmp_path / SCHEMA_FILE, schema.document())
    write_json(tmp_path / LINEAR_FILE, linear_parameters(model, schema))
    estimator, preprocessing = model.parameters()
    identity = {"schema_version": 1, "class_mapping": dict(TARGET_LABELS), "runtime": runtime_versions(),
                "provenance": {"split_id": schema.split_id, "feature_schema_id": schema.document()["schema_id"]},
                "decision_policy": {"kind": "score_gte", "threshold": boundary},
                "configuration": {"estimator_parameters": estimator, "preprocessing_parameters": preprocessing},
                "files": file_inventory(tmp_path)}
    manifest = {"identity": identity, "bundle_id": json_identity(identity), "verification_status": "verified"}
    write_json(tmp_path / BUNDLE_MANIFEST, manifest)
    return tmp_path, manifest, rows, X, model


def test_bundle_uses_shared_features_unknown_column_and_exact_boundary(bundle_fixture):
    directory, manifest, rows, X, original = bundle_fixture
    bundle = load_model_bundle(directory, expected_id=manifest["bundle_id"])
    scores = original.score_anomaly(X)
    assert X[1, bundle.schema.vocabulary.unknown_index] == 1
    batch = bundle.predict_batch(rows)
    assert [item.anomaly_score for item in batch] == scores.tolist()
    assert batch == [bundle.predict(row) for row in rows]
    assert batch[-1].anomaly_score == bundle.threshold and batch[-1].is_anomaly
    assert all(result.bundle_id == manifest["bundle_id"] for result in batch)
    assert all(result.feature_schema_id == bundle.schema.document()["schema_id"] for result in batch)
    assert verify_logit_reconstruction(bundle._model, X) <= 1e-12
    with pytest.raises(ValueError, match="version"):
        bundle.predict(rows[0], normalization_version="unsupported")
    rows[0].template_counts["a" * 64] = 2
    with pytest.raises(ValueError, match="sum"):
        bundle.predict(rows[0])


@pytest.mark.parametrize("filename", [MODEL_FILE, SCHEMA_FILE, BUNDLE_MANIFEST])
def test_bundle_rejects_corrupt_model_schema_or_changed_threshold(bundle_fixture, filename):
    directory, manifest, _, _, _ = bundle_fixture
    path = directory / filename
    if filename == BUNDLE_MANIFEST:
        changed = json.loads(path.read_bytes())
        changed["identity"]["decision_policy"]["threshold"] = 0.1
        write_json(path, changed)
    else:
        path.write_bytes(path.read_bytes() + b"changed")
    with pytest.raises(DatasetError, match="checksum|identity"):
        load_model_bundle(directory, expected_id=manifest["bundle_id"])
