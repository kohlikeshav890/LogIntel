"""Shared synthetic HDFS artifact fixtures."""

import hashlib
import json
from collections import Counter
from datetime import datetime

import joblib
import numpy as np
import pytest

from logintel.features import split_cli, splitting
from logintel.features.extraction import FeatureInput, transform_sessions
from logintel.features.schema import (
    TARGET_LABELS,
    FeatureSchema,
    Template,
    Vocabulary,
    json_identity,
)
from logintel.ingestion import dataset, sessionize
from logintel.ingestion.sessions import SessionAggregate
from logintel.ingestion.templates import template_identifier
from logintel.model_bundle import (
    BUNDLE_MANIFEST,
    LINEAR_FILE,
    MODEL_FILE,
    SCHEMA_FILE,
    linear_parameters,
    runtime_versions,
)
from logintel.training.estimators import LogisticAnomaly
from logintel.training.final_evaluate import file_inventory, write_json
from logintel.training.metrics import evaluate


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "data"
    folder = root / dataset.DATASET_FOLDER
    folder.mkdir(parents=True)
    operations = {2: "Boundary", 12: "Validation", 17: "TestOnly"}
    log = b"".join(f"081110 0000{i:02} 1 INFO dfs.Test: {operations.get(i, 'Received')} blk_{i:02}\n".encode()
                   for i in range(1, 21))
    log += (b"081110 000001 23 WARN dfs.Test: Received blk_01\n"
            b"081110 000005 23 ERROR dfs.Test: Received blk_03\n"
            b"081110 000013 23 WARN dfs.Test: Boundary blk_02\n"
            b"081110 000012 23 WARN dfs.Test: ValidationSecond blk_12\n")
    labels = b"BlockId,Label\n" + b"".join(
        f"blk_{i:02},{'Normal' if i % 2 else 'Anomaly'}\n".encode() for i in range(1, 21))
    files = {}
    for name, content in zip(dataset.REQUIRED, (log, labels), strict=True):
        (folder / name).write_bytes(content)
        files[name] = {"path": name, "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
    (folder / dataset.MANIFEST).write_text(json.dumps({
        "schema_version": 1, "verification_status": "passed", "dataset": {"name": "LogHub HDFS", "version": "v1"},
        "files": files, "statistics": {"raw_log_lines": len(log.splitlines())},
    }), encoding="utf-8")
    database = root / "sessions.sqlite3"
    report = root / "sessions_report.json"
    splits = root / "splits"
    sessionize.build_database(root, database, report, batch_size=3)
    split_cli.build_splits(root, database, report, splits, splitting.PROTOCOLS, 42)
    return root, database, report, splits


def _session(block, counts):
    total = sum(counts.values())
    timestamp = datetime(2026, 12, 11)
    return SessionAggregate(block, timestamp, timestamp, 1, total, total, Counter(counts), Counter(INFO=total))


def _bundle_fixture(tmp_path, known):
    directory = tmp_path / "bundle"
    directory.mkdir()
    normal = Template(template_identifier("dfs.Test", "normal <BLOCK>"), "dfs.Test", "normal <BLOCK>")
    anomaly = Template(template_identifier("dfs.Test", "anomaly <BLOCK>"), "dfs.Test", "anomaly <BLOCK>")
    fillers = [Template(template_identifier("dfs.Test", f"filler-{index}"), "dfs.Test", f"filler-{index}")
               for index in range(known - 2)]
    vocabulary = Vocabulary(tuple(sorted((normal, anomaly, *fillers), key=lambda item: item.template_id)))
    schema = FeatureSchema(vocabulary, "chronological", "c" * 64, "A")
    second_row = {normal.template_id: 2, "d" * 64: 1} if known == 2 else {normal.template_id: 2}
    rows = [_session("blk_1", {normal.template_id: 3}), _session("blk_2", second_row),
            _session("blk_3", {anomaly.template_id: 5}), _session("blk_4", {anomaly.template_id: 4})]
    X = transform_sessions((FeatureInput.from_aggregate(row) for row in rows), schema)
    targets = np.array([0, 0, 1, 1], dtype=np.uint8)
    model = LogisticAnomaly("balanced").fit(X, targets)
    scores = model.score_anomaly(X)
    boundary = float(scores[3])
    joblib.dump(model, directory / MODEL_FILE)
    write_json(directory / SCHEMA_FILE, schema.document())
    write_json(directory / LINEAR_FILE, linear_parameters(model, schema))
    estimator, preprocessing = model.parameters()
    summary = evaluate(targets, scores, boundary)
    identity = {
        "schema_version": 1,
        "name": "synthetic_primary",
        "experiment_id": "e" * 64,
        "class_mapping": dict(TARGET_LABELS),
        "runtime": runtime_versions(),
        "provenance": {"split_id": schema.split_id, "feature_schema_id": schema.document()["schema_id"]},
        "decision_policy": {"kind": "score_gte", "threshold": boundary},
        "configuration": {
            "evaluation_protocol": "chronological_v1",
            "feature_configuration": "A",
            "model_id": "logistic_balanced",
            "estimator_parameters": estimator,
            "preprocessing_parameters": preprocessing,
        },
        "plan_id": "f" * 64,
        "evaluation_id": "1" * 64,
        "validation": summary,
        "test": summary,
        "score_kind": "uncalibrated_classifier_probability",
        "score_orientation": "higher_is_more_anomalous",
        "limitations": ["Synthetic evaluation only."],
        "files": file_inventory(directory),
    }
    manifest = {"identity": identity, "bundle_id": json_identity(identity), "verification_status": "verified"}
    write_json(directory / BUNDLE_MANIFEST, manifest)
    return directory, manifest, rows, X, model


@pytest.fixture
def bundle_fixture(tmp_path):
    return _bundle_fixture(tmp_path, 2)


@pytest.fixture
def evidencecore_bundle(tmp_path):
    return _bundle_fixture(tmp_path, 84)
