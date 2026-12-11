"""Bundle identity, schema-bound prediction and signed contribution parity."""

import json

import pytest

from logintel.ingestion.dataset import DatasetError
from logintel.model_bundle import (
    BUNDLE_MANIFEST,
    MODEL_FILE,
    SCHEMA_FILE,
    load_model_bundle,
    verify_logit_reconstruction,
)
from logintel.training.final_evaluate import write_json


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
    (template_id,) = rows[0].template_counts
    rows[0].template_counts[template_id] = 2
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
